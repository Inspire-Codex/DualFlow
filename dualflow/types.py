from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

from .constants import (
    DEFAULT_BIUUU_DATA_ROOT,
    DEFAULT_BIUUU_EXECUTABLE,
    DEFAULT_CONTROLLER_PIPE,
    DEFAULT_DAILY_THRESHOLD,
    DEFAULT_RATE_DURATION_SECONDS,
    DEFAULT_RATE_THRESHOLD,
    LEGACY_OVERRIDE_ID,
    SCHEMA_VERSION,
)


@dataclass(slots=True)
class DualFlowConfig:
    schema_version: int = SCHEMA_VERSION
    campus_interface_guid: str = "{CBB7CCD9-9E76-4F4F-8B33-D95667A4C5AF}"
    biuuu_executable: Path = DEFAULT_BIUUU_EXECUTABLE
    biuuu_data_root: Path = DEFAULT_BIUUU_DATA_ROOT
    controller_pipe: str = DEFAULT_CONTROLLER_PIPE
    override_id: str = LEGACY_OVERRIDE_ID
    enabled_presets: list[str] = field(default_factory=list)
    direct_directories: list[str] = field(default_factory=list)
    direct_executables: list[str] = field(default_factory=list)
    direct_domains: list[str] = field(default_factory=list)
    usage_rate_threshold_bps: int = DEFAULT_RATE_THRESHOLD
    usage_rate_duration_seconds: int = DEFAULT_RATE_DURATION_SECONDS
    usage_daily_threshold_bytes: int = DEFAULT_DAILY_THRESHOLD
    autostart: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "schemaVersion": self.schema_version,
            "campusInterfaceGuid": self.campus_interface_guid,
            "biuuuExecutable": str(self.biuuu_executable),
            "biuuuDataRoot": str(self.biuuu_data_root),
            "controllerPipe": self.controller_pipe,
            "overrideId": self.override_id,
            "enabledPresets": list(self.enabled_presets),
            "directDirectories": list(self.direct_directories),
            "directExecutables": list(self.direct_executables),
            "directDomains": list(self.direct_domains),
            "usageRateThresholdBytesPerSecond": self.usage_rate_threshold_bps,
            "usageRateDurationSeconds": self.usage_rate_duration_seconds,
            "usageDailyThresholdBytes": self.usage_daily_threshold_bytes,
            "autostart": self.autostart,
        }

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> "DualFlowConfig":
        return cls(
            schema_version=int(value.get("schemaVersion", SCHEMA_VERSION)),
            campus_interface_guid=str(value.get("campusInterfaceGuid", "")),
            biuuu_executable=Path(value.get("biuuuExecutable", DEFAULT_BIUUU_EXECUTABLE)),
            biuuu_data_root=Path(value.get("biuuuDataRoot", DEFAULT_BIUUU_DATA_ROOT)),
            controller_pipe=str(value.get("controllerPipe", DEFAULT_CONTROLLER_PIPE)),
            override_id=str(value.get("overrideId", LEGACY_OVERRIDE_ID)),
            enabled_presets=list(value.get("enabledPresets", [])),
            direct_directories=list(value.get("directDirectories", [])),
            direct_executables=list(value.get("directExecutables", [])),
            direct_domains=list(value.get("directDomains", [])),
            usage_rate_threshold_bps=int(value.get("usageRateThresholdBytesPerSecond", DEFAULT_RATE_THRESHOLD)),
            usage_rate_duration_seconds=int(value.get("usageRateDurationSeconds", DEFAULT_RATE_DURATION_SECONDS)),
            usage_daily_threshold_bytes=int(value.get("usageDailyThresholdBytes", DEFAULT_DAILY_THRESHOLD)),
            autostart=bool(value.get("autostart", True)),
        )


@dataclass(frozen=True, slots=True)
class ChangePlan:
    plan_id: str
    generated_yaml: str
    expected_hashes: dict[str, str]
    warnings: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ApplyResult:
    success: bool
    state: str
    message: str
    generation_id: str | None = None
    changed_paths: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class StatusSnapshot:
    state: str
    message: str
    campus_alias: str | None
    campus_up: bool
    mihomo_available: bool
    mode: str | None
    tun_enabled: bool | None
    rules_loaded: bool
    pending_reload: bool
    fallback_active: bool


@dataclass(frozen=True, slots=True)
class FallbackLimit:
    kind: Literal["time", "data"]
    value: int


@dataclass(frozen=True, slots=True)
class FallbackLease:
    lease_id: str
    limit: FallbackLimit
    started_at: datetime
    expires_at: datetime | None
    byte_limit: int | None
    consumed_bytes: int = 0


@dataclass(frozen=True, slots=True)
class FallbackResult:
    success: bool
    reason: str
    closed_connection_ids: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ConnectionSnapshot:
    connection_id: str
    observed_at: datetime
    started_at: datetime
    process_name: str
    process_path: str
    host: str
    destination_ip: str
    destination_port: int
    network: str
    rule: str
    rule_payload: str
    chains: tuple[str, ...]
    upload_bytes: int
    download_bytes: int


@dataclass(frozen=True, slots=True)
class TrafficCandidate:
    candidate_id: str
    entity_type: Literal["process", "domain", "ip"]
    entity_value: str
    process_path: str
    host: str
    rate_bps: int
    daily_bytes: int
    recommended_rule: str | None
    created_at: datetime
    updated_at: datetime | None = None
