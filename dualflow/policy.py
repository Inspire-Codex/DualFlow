from __future__ import annotations

import hashlib
import json
import ntpath
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

import yaml

from .config import (
    ConcurrentModificationError,
    atomic_write_text,
    normalize_config,
    normalize_directories,
    normalize_domains,
    normalize_executables,
    sha256_bytes,
    sha256_path,
)
from .constants import CAMPUS_DIRECT, CAMPUS_POLICY, PROXY_POLICY
from .presets import resolve_preset
from .types import ApplyResult, ChangePlan, DualFlowConfig


class PolicyError(ValueError):
    """A policy cannot be represented by the safe DualFlow rule contract."""


_GO_REGEX_SPECIALS = frozenset(r"\.+*?()|[]{}^$")
_FORBIDDEN_RULE_RE = re.compile(
    r"^(?:GEOIP\s*,\s*CN|GEOSITE\s*,\s*(?:CN|GELOCATION-CN)|DOMAIN-SUFFIX\s*,\s*(?:CN|COM\.CN))\s*,",
    re.IGNORECASE,
)
_GZU_LIBRARY_DNS = "https://223.5.5.5/dns-query#Biuuu"


def process_path_regex(directory: str) -> str:
    escaped = "".join(("\\" + character) if character in _GO_REGEX_SPECIALS else character for character in directory)
    return f"(?i)^{escaped}\\\\.*$"


def _path_is_covered(executable: str, directories: Sequence[str]) -> bool:
    executable_key = ntpath.normcase(ntpath.normpath(executable))
    for directory in directories:
        directory_key = ntpath.normcase(ntpath.normpath(directory))
        try:
            if ntpath.commonpath((executable_key, directory_key)) == directory_key:
                return True
        except ValueError:
            continue
    return False


def _read_existing_override(value: str | bytes | Mapping[str, Any] | None) -> dict[str, Any]:
    if value is None or value == b"" or value == "":
        return {}
    if isinstance(value, Mapping):
        return dict(value)
    try:
        parsed = yaml.safe_load(value.decode("utf-8-sig") if isinstance(value, bytes) else value)
    except (UnicodeDecodeError, yaml.YAMLError) as exc:
        raise PolicyError("existing managed override is not valid UTF-8 YAML") from exc
    if parsed is None:
        return {}
    if not isinstance(parsed, dict):
        raise PolicyError("existing managed override root must be a mapping")
    return parsed


def _preserved_proxy_binding(existing: Mapping[str, Any]) -> tuple[str, bool]:
    interface_name = existing.get("interface-name", "WLAN")
    if not isinstance(interface_name, str) or not interface_name.strip() or "," in interface_name:
        raise PolicyError("existing interface-name must be a safe non-empty string")
    if any(ord(character) < 32 or ord(character) == 127 for character in interface_name):
        raise PolicyError("existing interface-name contains a control character")
    tun = existing.get("tun", {})
    if tun is None:
        tun = {}
    if not isinstance(tun, Mapping):
        raise PolicyError("existing tun field must be a mapping")
    auto_detect = tun.get("auto-detect-interface", False)
    if not isinstance(auto_detect, bool):
        raise PolicyError("existing tun.auto-detect-interface must be a Boolean")
    return interface_name.strip(), auto_detect


def _validate_campus_alias(value: str) -> str:
    if not isinstance(value, str):
        raise PolicyError("campus interface alias must be a string")
    alias = value.strip()
    if not alias or len(alias) > 256 or "," in alias or any(ord(character) < 32 for character in alias):
        raise PolicyError("campus interface alias is invalid")
    return alias


def build_override_model(
    config: DualFlowConfig,
    *,
    existing_override: str | bytes | Mapping[str, Any] | None = None,
    campus_interface_alias: str = "以太网 3",
    tool_root: str | os.PathLike[str] | None = None,
    path_exists: Callable[[str], bool] = os.path.exists,
) -> dict[str, Any]:
    normalized = normalize_config(config, tool_root=tool_root, allow_missing_targets=True)
    existing = _read_existing_override(existing_override)
    proxy_interface, auto_detect = _preserved_proxy_binding(existing)
    campus_alias = _validate_campus_alias(campus_interface_alias)

    directories = list(normalized.direct_directories)
    executables = list(normalized.direct_executables)
    domains = list(normalized.direct_domains)
    geosites: list[str] = []
    dns_policy: dict[str, list[str]] = {}
    for preset_id in sorted(normalized.enabled_presets):
        resolved = resolve_preset(
            preset_id,
            biuuu_executable=normalized.biuuu_executable,
            tool_root=tool_root,
        )
        directories.extend(path for path in resolved.directories if path_exists(os.path.expandvars(path)))
        executables.extend(path for path in resolved.executables if path_exists(os.path.expandvars(path)))
        domains.extend(resolved.domains)
        geosites.extend(resolved.geosites)
        if resolved.preset_id == "gzu-library-journals":
            dns_policy.update({domain: [_GZU_LIBRARY_DNS] for domain in resolved.domains})

    directories = normalize_directories(
        directories,
        biuuu_executable=normalized.biuuu_executable,
        tool_root=tool_root,
        allow_missing=True,
    )
    executables = normalize_executables(
        executables,
        biuuu_executable=normalized.biuuu_executable,
        tool_root=tool_root,
        allow_missing=True,
    )
    executables = [path for path in executables if not _path_is_covered(path, directories)]
    domains = normalize_domains(domains)
    geosites = sorted(set(geosites))

    rules: list[str] = []
    rules.extend(f"PROCESS-PATH-REGEX,{process_path_regex(path)},{CAMPUS_POLICY}" for path in directories)
    rules.extend(f"PROCESS-PATH,{path},{CAMPUS_POLICY}" for path in executables)
    rules.extend(f"GEOSITE,{tag},{CAMPUS_POLICY}" for tag in geosites)
    rules.extend(f"DOMAIN-SUFFIX,{domain},{CAMPUS_POLICY}" for domain in domains)
    rules.append(f"MATCH,{PROXY_POLICY}")

    model: dict[str, Any] = {
        # These two values are inherited, not managed. In the current deployment
        # they are WLAN/false and keep proxy-node connections off Ethernet 3.
        "interface-name": proxy_interface,
        "find-process-mode": "always",
        "ipv6": False,
        "tun": {"auto-detect-interface": auto_detect},
        "proxies+": [
            {
                "name": CAMPUS_DIRECT,
                "type": "direct",
                "udp": True,
                "ip-version": "ipv4",
                "interface-name": campus_alias,
            }
        ],
        "proxy-groups+": [
            {
                "name": CAMPUS_POLICY,
                "type": "select",
                "proxies": [CAMPUS_DIRECT, PROXY_POLICY],
                "default-selected": CAMPUS_DIRECT,
            }
        ],
        "+rules": rules,
    }
    if dns_policy:
        model["dns"] = {"nameserver-policy": dns_policy}
    validate_override_model(model)
    return model


def validate_override_model(model: Mapping[str, Any]) -> None:
    rules = model.get("+rules")
    if not isinstance(rules, list) or not rules or any(not isinstance(rule, str) for rule in rules):
        raise PolicyError("generated +rules must be a non-empty string list")
    if rules[-1] != f"MATCH,{PROXY_POLICY}":
        raise PolicyError(f"the final rule must be MATCH,{PROXY_POLICY}")
    if sum(rule == f"MATCH,{PROXY_POLICY}" for rule in rules) != 1:
        raise PolicyError("the proxy catch-all must appear exactly once")
    for rule in rules:
        if _FORBIDDEN_RULE_RE.search(rule):
            raise PolicyError(f"broad campus rule is forbidden: {rule}")
        if rule != f"MATCH,{PROXY_POLICY}" and not rule.endswith(f",{CAMPUS_POLICY}"):
            raise PolicyError(f"allowlist rule does not target {CAMPUS_POLICY}: {rule}")

    proxies = model.get("proxies+")
    if not isinstance(proxies, list) or len(proxies) != 1:
        raise PolicyError("exactly one managed direct outbound is required")
    direct = proxies[0]
    if not isinstance(direct, Mapping) or direct.get("name") != CAMPUS_DIRECT or direct.get("type") != "direct":
        raise PolicyError("managed campus direct outbound is missing")
    if not direct.get("interface-name") or direct.get("ip-version") != "ipv4" or direct.get("udp") is not True:
        raise PolicyError("managed campus direct outbound is not fail-closed IPv4")

    groups = model.get("proxy-groups+")
    if not isinstance(groups, list) or len(groups) != 1:
        raise PolicyError("exactly one managed campus policy group is required")
    group = groups[0]
    if not isinstance(group, Mapping) or group.get("name") != CAMPUS_POLICY:
        raise PolicyError("managed campus policy group is missing")
    if group.get("proxies") != [CAMPUS_DIRECT, PROXY_POLICY] or group.get("default-selected") != CAMPUS_DIRECT:
        raise PolicyError("campus policy must default to Ethernet direct with explicit Biuuu fallback")

    dns = model.get("dns")
    if dns is not None:
        if not isinstance(dns, Mapping) or set(dns) != {"nameserver-policy"}:
            raise PolicyError("managed DNS policy must contain only nameserver-policy")
        policy = dns["nameserver-policy"]
        if not isinstance(policy, Mapping) or not policy:
            raise PolicyError("managed DNS policy must be a non-empty mapping")
        for domain, servers in policy.items():
            if not isinstance(domain, str) or not domain or servers != [_GZU_LIBRARY_DNS]:
                raise PolicyError("managed DNS policy contains an unexpected resolver")


def dump_override_model(model: Mapping[str, Any]) -> str:
    validate_override_model(model)
    return yaml.safe_dump(
        dict(model),
        allow_unicode=True,
        default_flow_style=False,
        sort_keys=False,
        width=4096,
    )


def compile_override(
    config: DualFlowConfig,
    *,
    existing_override: str | bytes | Mapping[str, Any] | None = None,
    campus_interface_alias: str = "以太网 3",
    tool_root: str | os.PathLike[str] | None = None,
    path_exists: Callable[[str], bool] = os.path.exists,
) -> str:
    return dump_override_model(
        build_override_model(
            config,
            existing_override=existing_override,
            campus_interface_alias=campus_interface_alias,
            tool_root=tool_root,
            path_exists=path_exists,
        )
    )


@dataclass(frozen=True, slots=True)
class _PlanRecord:
    target_path: Path
    expected_hashes: dict[str, str]
    generated_yaml: str
    fingerprint: str


def _absolute(path: str | os.PathLike[str]) -> Path:
    return Path(path).expanduser().resolve(strict=False)


def _coerce_override_paths(
    value: str | os.PathLike[str] | Sequence[str | os.PathLike[str]] | Mapping[str, str | os.PathLike[str]] | None,
    config: DualFlowConfig,
) -> tuple[dict[str, Path], Path]:
    if value is None:
        root = _absolute(config.biuuu_data_root)
        named = {
            "managedOverride": root / "override" / f"{config.override_id}.yaml",
            "overrideRegistry": root / "override.yaml",
        }
    elif isinstance(value, (str, os.PathLike)):
        candidate = _absolute(value)
        if candidate.exists() and candidate.is_dir():
            named = {
                "managedOverride": candidate / "override" / f"{config.override_id}.yaml",
                "overrideRegistry": candidate / "override.yaml",
            }
        else:
            named = {"managedOverride": candidate}
    elif isinstance(value, Mapping):
        named = {str(name): _absolute(path) for name, path in value.items()}
    else:
        named = {f"path{index}": _absolute(path) for index, path in enumerate(value)}
    if not named:
        raise PolicyError("at least one current override path is required")

    preferred_keys = ("managedOverride", "managed_override", "overrideFile", "override_file", "override")
    target = next((named[key] for key in preferred_keys if key in named), None)
    if target is None:
        expected_name = f"{config.override_id}.yaml".casefold()
        target = next((path for path in named.values() if path.name.casefold() == expected_name), None)
    if target is None:
        candidates = [path for path in named.values() if path.name.casefold() != "override.yaml"]
        if len(candidates) == 1:
            target = candidates[0]
    if target is None:
        raise PolicyError("unable to identify the managed override target path")
    return named, target


def _plan_fingerprint(generated_yaml: str, expected_hashes: Mapping[str, str], target: Path) -> str:
    payload = {
        "generatedYamlSha256": sha256_bytes(generated_yaml.encode("utf-8")),
        "expectedHashes": dict(sorted(expected_hashes.items())),
        "targetPath": str(target),
    }
    return hashlib.sha256(
        json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


class PolicyCompiler:
    """Compile and atomically apply one optimistic-concurrency-gated override."""

    def __init__(
        self,
        *,
        campus_interface_alias: str = "以太网 3",
        tool_root: str | os.PathLike[str] | None = None,
        path_exists: Callable[[str], bool] = os.path.exists,
    ) -> None:
        self.campus_interface_alias = _validate_campus_alias(campus_interface_alias)
        self.tool_root = tool_root
        self.path_exists = path_exists
        self._plans: dict[str, _PlanRecord] = {}

    def compile(
        self,
        config: DualFlowConfig,
        *,
        existing_override: str | bytes | Mapping[str, Any] | None = None,
    ) -> str:
        return compile_override(
            config,
            existing_override=existing_override,
            campus_interface_alias=self.campus_interface_alias,
            tool_root=self.tool_root,
            path_exists=self.path_exists,
        )

    def plan(
        self,
        config: DualFlowConfig,
        current_override_paths: (
            str
            | os.PathLike[str]
            | Sequence[str | os.PathLike[str]]
            | Mapping[str, str | os.PathLike[str]]
            | None
        ) = None,
    ) -> ChangePlan:
        normalized = normalize_config(config, tool_root=self.tool_root, allow_missing_targets=True)
        named_paths, target = _coerce_override_paths(current_override_paths, normalized)
        expected_hashes = {str(path): sha256_path(path) for path in named_paths.values()}
        try:
            existing = target.read_bytes()
        except FileNotFoundError:
            existing = None
        except OSError as exc:
            raise PolicyError(f"unable to read managed override: {target}") from exc
        generated_yaml = self.compile(normalized, existing_override=existing)
        fingerprint = _plan_fingerprint(generated_yaml, expected_hashes, target)
        warnings: list[str] = []
        existing_model = _read_existing_override(existing)
        inherited_interface, inherited_auto_detect = _preserved_proxy_binding(existing_model)
        if inherited_interface.casefold() != "wlan":
            warnings.append(f"保留的代理物理接口不是 WLAN：{inherited_interface}")
        if inherited_auto_detect:
            warnings.append("保留的 tun.auto-detect-interface 为 true")
        plan = ChangePlan(
            plan_id=fingerprint,
            generated_yaml=generated_yaml,
            expected_hashes=expected_hashes,
            warnings=tuple(warnings),
        )
        self._plans[plan.plan_id] = _PlanRecord(
            target_path=target,
            expected_hashes=dict(expected_hashes),
            generated_yaml=generated_yaml,
            fingerprint=fingerprint,
        )
        return plan

    def apply(self, plan: ChangePlan) -> ApplyResult:
        record = self._plans.get(plan.plan_id)
        if record is None:
            return ApplyResult(False, "unknown-plan", "计划不存在或已失效。")
        supplied_fingerprint = _plan_fingerprint(plan.generated_yaml, plan.expected_hashes, record.target_path)
        if (
            supplied_fingerprint != record.fingerprint
            or plan.plan_id != record.fingerprint
            or plan.generated_yaml != record.generated_yaml
            or plan.expected_hashes != record.expected_hashes
        ):
            return ApplyResult(False, "invalid-plan", "计划内容与已审核内容不一致。")

        for path_text, expected in record.expected_hashes.items():
            actual = sha256_path(path_text)
            if actual != expected:
                self._plans.pop(plan.plan_id, None)
                return ApplyResult(
                    False,
                    "concurrent-change",
                    f"文件在计划后发生变化，已拒绝覆盖：{path_text}",
                )
        target = record.target_path
        generation_id = sha256_bytes(record.generated_yaml.encode("utf-8"))
        if target.exists() and sha256_path(target) == generation_id:
            self._plans.pop(plan.plan_id, None)
            return ApplyResult(True, "unchanged", "托管覆写内容未变化。", generation_id=generation_id)

        expected_target = record.expected_hashes.get(str(target))
        if expected_target is None:
            self._plans.pop(plan.plan_id, None)
            return ApplyResult(False, "invalid-plan", "计划未包含目标文件哈希。")
        try:
            atomic_write_text(target, record.generated_yaml, expected_hash=expected_target)
        except ConcurrentModificationError:
            self._plans.pop(plan.plan_id, None)
            return ApplyResult(False, "concurrent-change", f"目标文件发生并发变化，已拒绝覆盖：{target}")
        except OSError as exc:
            self._plans.pop(plan.plan_id, None)
            return ApplyResult(False, "write-failed", f"无法原子写入托管覆写：{exc}")
        self._plans.pop(plan.plan_id, None)
        return ApplyResult(
            True,
            "pending-reload",
            "托管覆写已更新，等待用户在 Biuuu 中手动重载。",
            generation_id=generation_id,
            changed_paths=(str(target),),
        )


__all__ = [
    "PolicyCompiler",
    "PolicyError",
    "build_override_model",
    "compile_override",
    "dump_override_model",
    "process_path_regex",
    "validate_override_model",
]
