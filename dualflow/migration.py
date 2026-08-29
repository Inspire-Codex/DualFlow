from __future__ import annotations

import json
import shutil
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from .types import DualFlowConfig
from .windows import WindowsAdapter


@dataclass(frozen=True, slots=True)
class LegacyInspection:
    settings_path: Path
    ownership_path: Path
    route_ledger_path: Path
    settings_exists: bool
    ownership_valid: bool
    route_ledger_exists: bool
    legacy_settings: dict


@dataclass(frozen=True, slots=True)
class MigrationBackup:
    root: Path
    copied_paths: tuple[Path, ...]


class LegacyMigrator:
    """Owns the one-time, evidence-preserving DualNetTray 0.5 migration."""

    def __init__(self, legacy_root: Path | None = None) -> None:
        local = Path.home() / "AppData" / "Local"
        self.legacy_root = legacy_root or local / "DualNetTray"

    def inspect(self) -> LegacyInspection:
        settings = self.legacy_root / "settings.json"
        ownership = self.legacy_root / "ownership.json"
        ledger = self.legacy_root / "managed-routes.json"
        raw: dict = {}
        if settings.exists():
            raw = json.loads(settings.read_text(encoding="utf-8-sig"))
        owned = False
        if ownership.exists():
            value = json.loads(ownership.read_text(encoding="utf-8-sig"))
            owned = value.get("product") == "DualNetTray" and bool(value.get("overrideId"))
        return LegacyInspection(settings, ownership, ledger, settings.exists(), owned, ledger.exists(), raw)

    def backup(self, inspection: LegacyInspection, destination_root: Path | None = None) -> MigrationBackup:
        stamp = datetime.now().astimezone().strftime("%Y%m%d-%H%M%S")
        root = destination_root or WindowsAdapter.backup_root() / f"legacy-0.5.0-{stamp}"
        root.mkdir(parents=True, exist_ok=False)
        copied: list[Path] = []
        for source in (inspection.settings_path, inspection.ownership_path, inspection.route_ledger_path):
            if source.exists():
                target = root / source.name
                shutil.copy2(source, target)
                copied.append(target)
        return MigrationBackup(root, tuple(copied))

    @staticmethod
    def seed_config(legacy: dict, defaults: DualFlowConfig | None = None) -> DualFlowConfig:
        config = defaults or DualFlowConfig()
        config.override_id = str(legacy.get("overrideId") or config.override_id)
        config.biuuu_executable = Path(legacy.get("biuuuExecutable") or config.biuuu_executable)
        config.direct_directories = sorted({str(value) for value in legacy.get("campusDirectories", []) if value})
        config.direct_executables = sorted({str(value) for value in legacy.get("campusExecutables", []) if value})
        config.direct_domains = sorted({str(value) for value in legacy.get("campusDomains", []) if value})
        return config

