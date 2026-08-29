from __future__ import annotations

import hashlib
import ipaddress
import json
import ntpath
import os
import re
import tempfile
import uuid
from pathlib import Path
from typing import Any, Mapping, Sequence
from urllib.parse import urlsplit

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
from .types import DualFlowConfig


MISSING_FILE_HASH = "<missing>"

_SCHEMA3_FIELDS = frozenset(
    {
        "schemaVersion",
        "campusInterfaceGuid",
        "biuuuExecutable",
        "biuuuDataRoot",
        "controllerPipe",
        "overrideId",
        "enabledPresets",
        "directDirectories",
        "directExecutables",
        "directDomains",
        "usageRateThresholdBytesPerSecond",
        "usageRateDurationSeconds",
        "usageDailyThresholdBytes",
        "autostart",
    }
)
_OVERRIDE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{7,63}$")
_PRESET_ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,63}$")
_DOMAIN_LABEL_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")
_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")
_BROAD_DOMAIN_SUFFIXES = frozenset(
    {
        "cn",
        "com",
        "net",
        "org",
        "edu",
        "gov",
        "mil",
        "io",
        "co",
        "com.cn",
        "net.cn",
        "org.cn",
        "gov.cn",
        "edu.cn",
        "ac.cn",
    }
)


class ConfigError(ValueError):
    """A settings file or an allowlist value is invalid."""


class ConcurrentModificationError(RuntimeError):
    """A file changed after a plan was produced."""


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def sha256_path(path: str | os.PathLike[str]) -> str:
    candidate = Path(path)
    try:
        with candidate.open("rb") as stream:
            digest = hashlib.sha256()
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(block)
            return digest.hexdigest()
    except FileNotFoundError:
        return MISSING_FILE_HASH


def _require_plain_string(value: object, field: str, *, max_length: int = 32767) -> str:
    if not isinstance(value, str):
        raise ConfigError(f"{field} must be a string")
    result = value.strip()
    if not result or len(result) > max_length or _CONTROL_RE.search(result):
        raise ConfigError(f"{field} must be a non-empty string without control characters")
    return result


def _windows_full_path(value: object, field: str) -> str:
    raw = _require_plain_string(value, field, max_length=2048)
    if "," in raw:
        raise ConfigError(f"{field} must not contain a comma")
    expanded = ntpath.expanduser(ntpath.expandvars(raw))
    normalized = ntpath.normpath(expanded)
    drive, tail = ntpath.splitdrive(normalized)
    if not drive or not tail.startswith(("\\", "/")):
        raise ConfigError(f"{field} must be an absolute Windows path")
    if drive.startswith("\\"):
        raise ConfigError(f"{field} must be on a local drive")
    if len(drive) != 2 or drive[1] != ":" or not drive[0].isalpha():
        raise ConfigError(f"{field} has an invalid drive")
    return drive[0].upper() + drive[1:] + tail.replace("/", "\\")


def _path_key(value: str) -> str:
    return ntpath.normcase(ntpath.normpath(value))


def _is_equal_or_child(candidate: str, parent: str) -> bool:
    candidate_key = _path_key(candidate)
    parent_key = _path_key(parent)
    try:
        return ntpath.commonpath((candidate_key, parent_key)) == parent_key
    except ValueError:
        return False


def _is_path_root(value: str) -> bool:
    return _path_key(value) == _path_key(ntpath.splitdrive(value)[0] + "\\")


def _environment_path(name: str) -> str | None:
    value = os.environ.get(name)
    if not value:
        return None
    try:
        return _windows_full_path(value, name)
    except ConfigError:
        return None


def _is_reparse_path(path: Path) -> bool:
    if path.is_symlink():
        return True
    is_junction = getattr(path, "is_junction", None)
    return bool(is_junction()) if callable(is_junction) else False


def _reject_unsafe_target(
    value: str,
    *,
    biuuu_executable: str | os.PathLike[str] = DEFAULT_BIUUU_EXECUTABLE,
    tool_root: str | os.PathLike[str] | None = None,
    directory: bool,
) -> None:
    if _is_path_root(value):
        raise ConfigError(f"unsafe allowlist target: drive root {value}")

    windows_root = _environment_path("SystemRoot") or _environment_path("WINDIR")
    if windows_root and _is_equal_or_child(value, windows_root):
        raise ConfigError(f"unsafe allowlist target: Windows directory {value}")

    # An application below Program Files is valid; selecting the whole root is not.
    for variable in ("ProgramFiles", "ProgramFiles(x86)", "USERPROFILE", "LOCALAPPDATA", "APPDATA"):
        protected = _environment_path(variable)
        if protected and _path_key(value) == _path_key(protected):
            raise ConfigError(f"unsafe allowlist target: protected root {value}")

    protected_applications: list[str] = []
    try:
        protected_applications.append(ntpath.dirname(_windows_full_path(str(biuuu_executable), "biuuuExecutable")))
    except ConfigError:
        pass
    if tool_root is not None:
        try:
            protected_applications.append(_windows_full_path(str(tool_root), "toolRoot"))
        except ConfigError:
            pass

    for protected in protected_applications:
        if _is_equal_or_child(value, protected) or (directory and _is_equal_or_child(protected, value)):
            raise ConfigError(f"unsafe allowlist target overlaps DualFlow or Biuuu: {value}")


def normalize_directory(
    value: object,
    *,
    biuuu_executable: str | os.PathLike[str] = DEFAULT_BIUUU_EXECUTABLE,
    tool_root: str | os.PathLike[str] | None = None,
    allow_missing: bool = True,
) -> str:
    result = _windows_full_path(value, "directDirectory")
    _reject_unsafe_target(
        result,
        biuuu_executable=biuuu_executable,
        tool_root=tool_root,
        directory=True,
    )
    path = Path(result)
    if path.exists():
        if not path.is_dir():
            raise ConfigError(f"directDirectory is not a directory: {result}")
        if _is_reparse_path(path):
            raise ConfigError(f"directDirectory must not be a symbolic link or junction: {result}")
    elif not allow_missing:
        raise ConfigError(f"directDirectory does not exist: {result}")
    return result.rstrip("\\")


def normalize_directories(
    values: Sequence[object],
    *,
    biuuu_executable: str | os.PathLike[str] = DEFAULT_BIUUU_EXECUTABLE,
    tool_root: str | os.PathLike[str] | None = None,
    allow_missing: bool = True,
) -> list[str]:
    if isinstance(values, (str, bytes)) or not isinstance(values, Sequence):
        raise ConfigError("directDirectories must be an array")
    unique: dict[str, str] = {}
    for value in values:
        normalized = normalize_directory(
            value,
            biuuu_executable=biuuu_executable,
            tool_root=tool_root,
            allow_missing=allow_missing,
        )
        unique.setdefault(_path_key(normalized), normalized)

    # A parent directory already covers its children. Keep the narrowest explicit set
    # deterministic without silently widening any target.
    selected: list[str] = []
    for candidate in sorted(unique.values(), key=lambda item: (len(item), item.casefold())):
        if not any(_is_equal_or_child(candidate, parent) for parent in selected):
            selected.append(candidate)
    return sorted(selected, key=str.casefold)


def normalize_executable(
    value: object,
    *,
    biuuu_executable: str | os.PathLike[str] = DEFAULT_BIUUU_EXECUTABLE,
    tool_root: str | os.PathLike[str] | None = None,
    allow_missing: bool = True,
) -> str:
    result = _windows_full_path(value, "directExecutable")
    if ntpath.splitext(result)[1].casefold() != ".exe":
        raise ConfigError(f"directExecutable must end in .exe: {result}")
    _reject_unsafe_target(
        result,
        biuuu_executable=biuuu_executable,
        tool_root=tool_root,
        directory=False,
    )
    path = Path(result)
    if path.exists():
        if not path.is_file():
            raise ConfigError(f"directExecutable is not a file: {result}")
        if _is_reparse_path(path):
            raise ConfigError(f"directExecutable must not be a symbolic link or junction: {result}")
    elif not allow_missing:
        raise ConfigError(f"directExecutable does not exist: {result}")
    return result


def normalize_executables(
    values: Sequence[object],
    *,
    biuuu_executable: str | os.PathLike[str] = DEFAULT_BIUUU_EXECUTABLE,
    tool_root: str | os.PathLike[str] | None = None,
    allow_missing: bool = True,
) -> list[str]:
    if isinstance(values, (str, bytes)) or not isinstance(values, Sequence):
        raise ConfigError("directExecutables must be an array")
    unique: dict[str, str] = {}
    for value in values:
        normalized = normalize_executable(
            value,
            biuuu_executable=biuuu_executable,
            tool_root=tool_root,
            allow_missing=allow_missing,
        )
        unique.setdefault(_path_key(normalized), normalized)
    return sorted(unique.values(), key=str.casefold)


def normalize_domain(value: object) -> str:
    candidate = _require_plain_string(value, "directDomain", max_length=2048)
    if "," in candidate:
        raise ConfigError("directDomain must not contain a comma")
    if candidate.startswith("*."):
        candidate = candidate[2:]
    elif candidate.startswith("."):
        candidate = candidate[1:]
    parsed = urlsplit(candidate if "://" in candidate else f"https://{candidate}")
    if parsed.username is not None or parsed.password is not None:
        raise ConfigError("directDomain must not contain user information")
    try:
        host = (parsed.hostname or "").rstrip(".")
        if parsed.port is not None:
            # Ports are not part of a DOMAIN-SUFFIX rule. Accepting one would hide
            # intent, so require the user to enter just the host.
            raise ConfigError("directDomain must not contain a port")
    except ValueError as exc:
        raise ConfigError(f"invalid directDomain: {value}") from exc
    if not host:
        raise ConfigError(f"invalid directDomain: {value}")
    try:
        ipaddress.ip_address(host.strip("[]"))
    except ValueError:
        pass
    else:
        raise ConfigError("directDomain must not be an IP address")
    try:
        ascii_host = host.encode("idna").decode("ascii").casefold()
    except UnicodeError as exc:
        raise ConfigError(f"invalid directDomain: {value}") from exc
    labels = ascii_host.split(".")
    if len(labels) < 2 or len(ascii_host) > 253 or any(not _DOMAIN_LABEL_RE.fullmatch(label) for label in labels):
        raise ConfigError(f"invalid directDomain: {value}")
    if ascii_host in _BROAD_DOMAIN_SUFFIXES:
        raise ConfigError(f"directDomain is too broad for a fail-closed allowlist: {ascii_host}")
    return ascii_host


def normalize_domains(values: Sequence[object]) -> list[str]:
    if isinstance(values, (str, bytes)) or not isinstance(values, Sequence):
        raise ConfigError("directDomains must be an array")
    return sorted({normalize_domain(value) for value in values})


def _normalize_guid(value: object, field: str) -> str:
    raw = _require_plain_string(value, field, max_length=64)
    try:
        parsed = uuid.UUID(raw.strip("{}"))
    except (ValueError, AttributeError) as exc:
        raise ConfigError(f"{field} must be a non-empty GUID") from exc
    if parsed.int == 0:
        raise ConfigError(f"{field} must not be the empty GUID")
    return "{" + str(parsed).upper() + "}"


def _require_integer(value: object, field: str, minimum: int, maximum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ConfigError(f"{field} must be an integer")
    if not minimum <= value <= maximum:
        raise ConfigError(f"{field} must be between {minimum} and {maximum}")
    return value


def normalize_config(
    config: DualFlowConfig | Mapping[str, Any],
    *,
    tool_root: str | os.PathLike[str] | None = None,
    allow_missing_targets: bool = True,
) -> DualFlowConfig:
    if isinstance(config, DualFlowConfig):
        raw = config.to_dict()
    elif isinstance(config, Mapping):
        raw = dict(config)
    else:
        raise ConfigError("configuration root must be an object")

    unknown = set(raw) - _SCHEMA3_FIELDS
    missing = _SCHEMA3_FIELDS - set(raw)
    if unknown:
        raise ConfigError(f"unsupported configuration field: {sorted(unknown)[0]}")
    if missing:
        raise ConfigError(f"missing configuration field: {sorted(missing)[0]}")
    schema = _require_integer(raw["schemaVersion"], "schemaVersion", SCHEMA_VERSION, SCHEMA_VERSION)
    # These are application locations, not campus allowlist targets. Validate
    # their shape without applying the rule that (correctly) forbids routing
    # Biuuu itself through the campus direct outbound.
    biuuu_executable = _windows_full_path(raw["biuuuExecutable"], "biuuuExecutable")
    if ntpath.splitext(biuuu_executable)[1].casefold() != ".exe":
        raise ConfigError("biuuuExecutable must end in .exe")
    biuuu_data_root = _windows_full_path(raw["biuuuDataRoot"], "biuuuDataRoot").rstrip("\\")
    if _is_path_root(biuuu_data_root):
        raise ConfigError("biuuuDataRoot must not be a drive root")
    controller_pipe = _require_plain_string(raw["controllerPipe"], "controllerPipe", max_length=260)
    if not re.fullmatch(r"[A-Za-z0-9_.-]+(?:\\[A-Za-z0-9_.-]+)+", controller_pipe):
        raise ConfigError("controllerPipe must be a safe relative named-pipe path")
    override_id = _require_plain_string(raw["overrideId"], "overrideId", max_length=64)
    if not _OVERRIDE_ID_RE.fullmatch(override_id):
        raise ConfigError("overrideId must be an 8-64 character safe identifier")
    enabled = raw["enabledPresets"]
    if isinstance(enabled, (str, bytes)) or not isinstance(enabled, Sequence):
        raise ConfigError("enabledPresets must be an array")
    enabled_presets: list[str] = []
    for item in enabled:
        preset_id = _require_plain_string(item, "enabledPresets entry", max_length=64).casefold()
        if not _PRESET_ID_RE.fullmatch(preset_id):
            raise ConfigError(f"invalid preset id: {item}")
        if preset_id not in enabled_presets:
            enabled_presets.append(preset_id)

    directories = normalize_directories(
        raw["directDirectories"],
        biuuu_executable=biuuu_executable,
        tool_root=tool_root,
        allow_missing=allow_missing_targets,
    )
    executables = normalize_executables(
        raw["directExecutables"],
        biuuu_executable=biuuu_executable,
        tool_root=tool_root,
        allow_missing=allow_missing_targets,
    )
    domains = normalize_domains(raw["directDomains"])
    autostart = raw["autostart"]
    if not isinstance(autostart, bool):
        raise ConfigError("autostart must be a Boolean")

    return DualFlowConfig(
        schema_version=schema,
        campus_interface_guid=_normalize_guid(raw["campusInterfaceGuid"], "campusInterfaceGuid"),
        biuuu_executable=Path(biuuu_executable),
        biuuu_data_root=Path(biuuu_data_root),
        controller_pipe=controller_pipe,
        override_id=override_id,
        enabled_presets=enabled_presets,
        direct_directories=directories,
        direct_executables=executables,
        direct_domains=domains,
        usage_rate_threshold_bps=_require_integer(
            raw["usageRateThresholdBytesPerSecond"],
            "usageRateThresholdBytesPerSecond",
            1,
            1024**4,
        ),
        usage_rate_duration_seconds=_require_integer(
            raw["usageRateDurationSeconds"], "usageRateDurationSeconds", 1, 24 * 60 * 60
        ),
        usage_daily_threshold_bytes=_require_integer(
            raw["usageDailyThresholdBytes"], "usageDailyThresholdBytes", 1, 1024**5
        ),
        autostart=autostart,
    )


def migrate_legacy_config(
    value: Mapping[str, Any],
    *,
    campus_interface_guid: str | None = None,
    biuuu_data_root: str | os.PathLike[str] = DEFAULT_BIUUU_DATA_ROOT,
    tool_root: str | os.PathLike[str] | None = None,
) -> DualFlowConfig:
    """Convert a DualNetTray 0.5 schema 1/2 object without carrying side effects.

    PPPoE, hotspot, keepalive, node-route and reconnect fields deliberately have
    no schema-3 destination. The old WLAN GUID is also not a campus Ethernet GUID.
    """

    if not isinstance(value, Mapping):
        raise ConfigError("legacy configuration root must be an object")
    version = value.get("schemaVersion")
    if isinstance(version, bool) or not isinstance(version, int) or version not in (1, 2):
        raise ConfigError(f"unsupported legacy configuration schema version: {version}")
    default_config = DualFlowConfig()
    raw = {
        "schemaVersion": SCHEMA_VERSION,
        "campusInterfaceGuid": campus_interface_guid or default_config.campus_interface_guid,
        "biuuuExecutable": value.get("biuuuExecutable", str(DEFAULT_BIUUU_EXECUTABLE)),
        "biuuuDataRoot": str(biuuu_data_root),
        "controllerPipe": DEFAULT_CONTROLLER_PIPE,
        "overrideId": value.get("overrideId", LEGACY_OVERRIDE_ID),
        "enabledPresets": [],
        "directDirectories": value.get("campusDirectories", []),
        "directExecutables": value.get("campusExecutables", []),
        "directDomains": value.get("campusDomains", []),
        "usageRateThresholdBytesPerSecond": DEFAULT_RATE_THRESHOLD,
        "usageRateDurationSeconds": DEFAULT_RATE_DURATION_SECONDS,
        "usageDailyThresholdBytes": DEFAULT_DAILY_THRESHOLD,
        "autostart": True,
    }
    return normalize_config(raw, tool_root=tool_root, allow_missing_targets=True)


def loads_config(
    text: str,
    *,
    campus_interface_guid: str | None = None,
    biuuu_data_root: str | os.PathLike[str] = DEFAULT_BIUUU_DATA_ROOT,
    tool_root: str | os.PathLike[str] | None = None,
) -> DualFlowConfig:
    try:
        value = json.loads(text)
    except (json.JSONDecodeError, TypeError) as exc:
        raise ConfigError("configuration is not valid JSON") from exc
    if not isinstance(value, dict):
        raise ConfigError("configuration root must be an object")
    version = value.get("schemaVersion")
    if version in (1, 2) and not isinstance(version, bool):
        return migrate_legacy_config(
            value,
            campus_interface_guid=campus_interface_guid,
            biuuu_data_root=biuuu_data_root,
            tool_root=tool_root,
        )
    return normalize_config(value, tool_root=tool_root, allow_missing_targets=True)


def load_config(
    path: str | os.PathLike[str],
    *,
    campus_interface_guid: str | None = None,
    biuuu_data_root: str | os.PathLike[str] = DEFAULT_BIUUU_DATA_ROOT,
    tool_root: str | os.PathLike[str] | None = None,
) -> DualFlowConfig:
    try:
        text = Path(path).read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        raise
    except OSError as exc:
        raise ConfigError(f"unable to read configuration: {path}") from exc
    return loads_config(
        text,
        campus_interface_guid=campus_interface_guid,
        biuuu_data_root=biuuu_data_root,
        tool_root=tool_root,
    )


def dumps_config(config: DualFlowConfig, *, tool_root: str | os.PathLike[str] | None = None) -> str:
    normalized = normalize_config(config, tool_root=tool_root, allow_missing_targets=True)
    return json.dumps(normalized.to_dict(), ensure_ascii=False, indent=2) + "\n"


def atomic_write_text(
    path: str | os.PathLike[str],
    text: str,
    *,
    expected_hash: str | None = None,
) -> str:
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    if expected_hash is not None:
        actual = sha256_path(destination)
        if actual != expected_hash:
            raise ConcurrentModificationError(
                f"file changed concurrently: {destination} (expected {expected_hash}, found {actual})"
            )
    encoded = text.encode("utf-8")
    handle, temporary_name = tempfile.mkstemp(prefix=f".{destination.name}.", suffix=".tmp", dir=destination.parent)
    temporary = Path(temporary_name)
    try:
        with os.fdopen(handle, "wb") as stream:
            stream.write(encoded)
            stream.flush()
            os.fsync(stream.fileno())
        # Recheck immediately before replace. This is the optimistic concurrency
        # gate used by ChangePlan; os.replace then makes the visible write atomic.
        if expected_hash is not None:
            actual = sha256_path(destination)
            if actual != expected_hash:
                raise ConcurrentModificationError(
                    f"file changed concurrently: {destination} (expected {expected_hash}, found {actual})"
                )
        os.replace(temporary, destination)
        try:
            directory_fd = os.open(destination.parent, os.O_RDONLY)
        except OSError:
            directory_fd = None
        if directory_fd is not None:
            try:
                os.fsync(directory_fd)
            except OSError:
                pass
            finally:
                os.close(directory_fd)
    finally:
        try:
            temporary.unlink()
        except FileNotFoundError:
            pass
    return sha256_bytes(encoded)


def save_config_atomic(
    path: str | os.PathLike[str],
    config: DualFlowConfig,
    *,
    expected_hash: str | None = None,
    tool_root: str | os.PathLike[str] | None = None,
) -> str:
    return atomic_write_text(path, dumps_config(config, tool_root=tool_root), expected_hash=expected_hash)


# Straightforward names for callers that prefer read/write terminology.
read_config = load_config
write_config = save_config_atomic


__all__ = [
    "MISSING_FILE_HASH",
    "ConcurrentModificationError",
    "ConfigError",
    "atomic_write_text",
    "dumps_config",
    "load_config",
    "loads_config",
    "migrate_legacy_config",
    "normalize_config",
    "normalize_directories",
    "normalize_directory",
    "normalize_domain",
    "normalize_domains",
    "normalize_executable",
    "normalize_executables",
    "read_config",
    "save_config_atomic",
    "sha256_bytes",
    "sha256_path",
    "write_config",
]
