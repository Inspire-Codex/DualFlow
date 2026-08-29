from __future__ import annotations

import shutil
from datetime import datetime
from pathlib import Path

import yaml

from .config import atomic_write_text, load_config, sha256_path
from .constants import LEGACY_OVERRIDE_ID
from .types import DualFlowConfig
from .windows import WindowsAdapter


def unregister_managed_override(settings_path: Path | None = None) -> tuple[Path, ...]:
    """Remove only DualFlow's registered override and keep a recoverable backup."""

    settings = settings_path or WindowsAdapter.settings_path()
    config = load_config(settings) if settings.exists() else DualFlowConfig()
    override_id = config.override_id or LEGACY_OVERRIDE_ID
    managed = config.biuuu_data_root / "override" / f"{override_id}.yaml"
    registry = config.biuuu_data_root / "override.yaml"
    backup = (
        WindowsAdapter.data_root().parent
        / "DualFlow-Uninstall-Backups"
        / f"uninstall-{datetime.now():%Y%m%d-%H%M%S}"
    )
    backup.mkdir(parents=True, exist_ok=False)
    copied: list[Path] = []
    for source in (managed, registry, settings):
        if source.exists():
            target = backup / source.name
            shutil.copy2(source, target)
            copied.append(target)

    if registry.exists():
        expected = sha256_path(registry)
        model = yaml.safe_load(registry.read_text(encoding="utf-8-sig")) or {"items": []}
        if not isinstance(model, dict) or not isinstance(model.get("items", []), list):
            raise ValueError("Biuuu override registry has an unsupported shape")
        model["items"] = [
            item
            for item in model["items"]
            if not (isinstance(item, dict) and str(item.get("id", "")) == override_id)
        ]
        atomic_write_text(
            registry,
            yaml.safe_dump(model, allow_unicode=True, sort_keys=False, width=4096),
            expected_hash=expected,
        )
    if managed.exists():
        managed.unlink()
    return tuple(copied)
