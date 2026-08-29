from __future__ import annotations

import json
from pathlib import Path

import pytest

from dualflow.config import (
    ConcurrentModificationError,
    ConfigError,
    MISSING_FILE_HASH,
    load_config,
    loads_config,
    normalize_directories,
    normalize_domain,
    normalize_executable,
    save_config_atomic,
    sha256_path,
)
from dualflow.types import DualFlowConfig


def test_schema3_atomic_round_trip_and_stable_json(tmp_path: Path) -> None:
    path = tmp_path / "settings.json"
    config = DualFlowConfig(
        enabled_presets=["steam", "bilibili"],
        direct_directories=[r"D:\Games"],
        direct_executables=[r"D:\Tools\download.exe"],
        direct_domains=["HTTPS://Video.Example.COM/watch"],
    )

    assert sha256_path(path) == MISSING_FILE_HASH
    first_hash = save_config_atomic(path, config, expected_hash=MISSING_FILE_HASH)
    loaded = load_config(path)
    second_text = path.read_text(encoding="utf-8")

    assert first_hash == sha256_path(path)
    assert loaded.schema_version == 3
    assert loaded.enabled_presets == ["steam", "bilibili"]
    assert loaded.direct_domains == ["video.example.com"]
    assert second_text.endswith("\n")
    assert list(json.loads(second_text)) == list(loaded.to_dict())


def test_atomic_write_refuses_stale_hash(tmp_path: Path) -> None:
    path = tmp_path / "settings.json"
    save_config_atomic(path, DualFlowConfig(), expected_hash=MISSING_FILE_HASH)
    stale = sha256_path(path)
    path.write_text("{}\n", encoding="utf-8")

    with pytest.raises(ConcurrentModificationError):
        save_config_atomic(path, DualFlowConfig(), expected_hash=stale)
    assert path.read_text(encoding="utf-8") == "{}\n"


def test_migrates_real_05_schema_without_old_network_side_effects() -> None:
    legacy = {
        "schemaVersion": 2,
        "enabled": True,
        "biuuuExecutable": r"D:\biuuu\Biuuu.exe",
        "pppoeEntry": "int",
        "wlanInterfaceGuid": "{01C5754E-8F87-4CB7-AAA4-27D48EF6F0F9}",
        "wlanProfile": "OPPO R11s Plust",
        "campusDirectories": [r"D:\Delta Force", r"D:\Program Files\WeGame"],
        "campusExecutables": [r"D:\Tools\legacy.exe"],
        "campusDomains": ["*.BILIBILI.COM"],
        "proxyPolicy": "Biuuu",
        "keepAliveSeconds": 45,
        "overrideId": "4c12c9dbae26423dad78c1ef6aef596b",
    }

    migrated = loads_config(json.dumps(legacy), campus_interface_guid="{CBB7CCD9-9E76-4F4F-8B33-D95667A4C5AF}")
    value = migrated.to_dict()

    assert value["schemaVersion"] == 3
    assert value["campusInterfaceGuid"] == "{CBB7CCD9-9E76-4F4F-8B33-D95667A4C5AF}"
    assert value["directDirectories"] == [r"D:\Delta Force", r"D:\Program Files\WeGame"]
    assert value["directExecutables"] == [r"D:\Tools\legacy.exe"]
    assert value["directDomains"] == ["bilibili.com"]
    for deleted in ("pppoeEntry", "wlanProfile", "keepAliveSeconds", "proxyPolicy"):
        assert deleted not in value


@pytest.mark.parametrize(
    "value, expected",
    [
        ("https://WWW.Bilibili.COM/video/BV1", "www.bilibili.com"),
        ("*.例子.中国", "xn--fsqu00a.xn--fiqs8s"),
        (".pan.baidu.com", "pan.baidu.com"),
    ],
)
def test_normalize_domain(value: str, expected: str) -> None:
    assert normalize_domain(value) == expected


@pytest.mark.parametrize(
    "value",
    ["cn", "com.cn", "127.0.0.1", "GEOSITE,cn", "https://user:pw@example.com"],
)
def test_rejects_broad_or_unsafe_domains(value: str) -> None:
    with pytest.raises(ConfigError):
        normalize_domain(value)


def test_directory_normalization_deduplicates_children() -> None:
    assert normalize_directories([r"d:\Games\Steam", r"D:\Games", r"D:\Games"]) == [r"D:\Games"]


@pytest.mark.parametrize("value", ["C:\\\\", r"C:\Windows", r"D:\biuuu", r"D:\biuuu\child"])
def test_rejects_high_risk_directories(value: str) -> None:
    with pytest.raises(ConfigError):
        normalize_directories([value], tool_root=r"C:\DualFlow")


def test_executable_requires_exe_and_never_allows_biuuu() -> None:
    with pytest.raises(ConfigError):
        normalize_executable(r"D:\Tools\readme.txt")
    with pytest.raises(ConfigError):
        normalize_executable(r"D:\biuuu\mihomo.exe")


def test_schema3_is_strict_about_unknown_fields() -> None:
    raw = DualFlowConfig().to_dict()
    raw["pppoeEntry"] = "int"
    with pytest.raises(ConfigError, match="unsupported configuration field"):
        loads_config(json.dumps(raw))
