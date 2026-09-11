from __future__ import annotations

from pathlib import Path

import yaml

from dualflow.config import MISSING_FILE_HASH
from dualflow.constants import CAMPUS_DIRECT, CAMPUS_POLICY, PROXY_POLICY
from dualflow.policy import PolicyCompiler, compile_override, process_path_regex
from dualflow.types import DualFlowConfig


def _config(**changes: object) -> DualFlowConfig:
    config = DualFlowConfig(
        enabled_presets=["bilibili"],
        direct_directories=[r"D:\VideoApps"],
        direct_executables=[r"D:\Downloaders\xunlei.exe"],
        direct_domains=["video.example.com"],
    )
    for name, value in changes.items():
        setattr(config, name, value)
    return config


def test_compiler_preserves_proxy_binding_and_builds_exact_fail_closed_shape() -> None:
    existing = "interface-name: WLAN\ntun:\n  auto-detect-interface: false\n"
    first = compile_override(_config(), existing_override=existing)
    second = compile_override(_config(), existing_override=existing)
    model = yaml.safe_load(first)

    assert first == second
    assert model["interface-name"] == "WLAN"
    assert model["tun"]["auto-detect-interface"] is False
    assert model["proxies+"] == [
        {
            "name": CAMPUS_DIRECT,
            "type": "direct",
            "udp": True,
            "ip-version": "ipv4",
            "interface-name": "以太网 3",
        }
    ]
    assert model["proxy-groups+"][0]["proxies"] == [CAMPUS_DIRECT, PROXY_POLICY]
    assert model["proxy-groups+"][0]["default-selected"] == CAMPUS_DIRECT
    assert model["+rules"][-1] == f"MATCH,{PROXY_POLICY}"
    assert f"GEOSITE,bilibili,{CAMPUS_POLICY}" in model["+rules"]
    assert f"DOMAIN-SUFFIX,video.example.com,{CAMPUS_POLICY}" in model["+rules"]
    assert all("GEOIP,CN" not in rule.upper() and "GEOSITE,CN" not in rule.upper() for rule in model["+rules"])


def test_process_directory_regex_is_recursive_case_insensitive_go_regex() -> None:
    assert process_path_regex(r"D:\Apps.Test") == r"(?i)^D:\\Apps\.Test\\.*$"


def test_plan_apply_writes_only_managed_override_and_marks_manual_reload(tmp_path: Path) -> None:
    managed = tmp_path / "override" / "managed.yaml"
    registry = tmp_path / "override.yaml"
    registry.write_text("items: []\n", encoding="utf-8")
    compiler = PolicyCompiler()

    plan = compiler.plan(_config(), {"managedOverride": managed, "overrideRegistry": registry})
    assert plan.expected_hashes[str(managed.resolve())] == MISSING_FILE_HASH
    registry_before = registry.read_bytes()
    result = compiler.apply(plan)

    assert result.success
    assert result.state == "pending-reload"
    assert result.changed_paths == (str(managed.resolve()),)
    assert managed.read_text(encoding="utf-8") == plan.generated_yaml
    assert registry.read_bytes() == registry_before


def test_plan_refuses_concurrent_change_to_any_observed_override_file(tmp_path: Path) -> None:
    managed = tmp_path / "managed.yaml"
    managed.write_text("interface-name: WLAN\ntun: {auto-detect-interface: false}\n", encoding="utf-8")
    registry = tmp_path / "override.yaml"
    registry.write_text("items: []\n", encoding="utf-8")
    compiler = PolicyCompiler()
    plan = compiler.plan(_config(), {"managedOverride": managed, "overrideRegistry": registry})
    registry.write_text("items: [changed]\n", encoding="utf-8")

    result = compiler.apply(plan)

    assert not result.success
    assert result.state == "concurrent-change"
    assert "changed" not in managed.read_text(encoding="utf-8")


def test_plan_warns_but_preserves_nonstandard_inherited_proxy_fields(tmp_path: Path) -> None:
    managed = tmp_path / "managed.yaml"
    managed.write_text("interface-name: Wi-Fi 2\ntun:\n  auto-detect-interface: true\n", encoding="utf-8")
    compiler = PolicyCompiler()
    plan = compiler.plan(_config(), managed)
    model = yaml.safe_load(plan.generated_yaml)

    assert model["interface-name"] == "Wi-Fi 2"
    assert model["tun"]["auto-detect-interface"] is True
    assert len(plan.warnings) == 2


def test_apply_rejects_tampered_change_plan(tmp_path: Path) -> None:
    managed = tmp_path / "managed.yaml"
    compiler = PolicyCompiler()
    plan = compiler.plan(_config(), managed)
    tampered = type(plan)(
        plan_id=plan.plan_id,
        generated_yaml=plan.generated_yaml + "# injected\n",
        expected_hashes=plan.expected_hashes,
        warnings=plan.warnings,
    )

    result = compiler.apply(tampered)

    assert not result.success
    assert result.state == "invalid-plan"
    assert not managed.exists()


def test_preset_compilation_keeps_only_detected_program_paths() -> None:
    config = DualFlowConfig(enabled_presets=["steam"])
    present = {r"D:\APPSteam".casefold()}
    text = compile_override(config, path_exists=lambda value: value.casefold() in present)
    assert r"D:\\APPSteam\\.*$" in text
    assert r"F:\\SteamLibrary\\.*$" not in text


def test_gzu_library_journals_emit_campus_rules_and_proxy_dns_policy() -> None:
    model = yaml.safe_load(compile_override(DualFlowConfig(enabled_presets=["gzu-library-journals"])))
    assert len(model["+rules"]) == 86
    assert f"DOMAIN-SUFFIX,sciencedirect.com,{CAMPUS_POLICY}" in model["+rules"]
    assert f"DOMAIN-SUFFIX,www.sciencedirect.com,{CAMPUS_POLICY}" in model["+rules"]
    assert model["dns"]["nameserver-policy"]["www.sciencedirect.com"] == [
        "https://223.5.5.5/dns-query#Biuuu"
    ]
    assert len(model["dns"]["nameserver-policy"]) == 85
    assert model["+rules"][-1] == f"MATCH,{PROXY_POLICY}"
