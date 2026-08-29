import json
from pathlib import Path

from dualflow.migration import LegacyMigrator


def test_inspect_and_seed_legacy_settings(tmp_path: Path) -> None:
    tmp_path.mkdir(exist_ok=True)
    (tmp_path / "settings.json").write_text(
        json.dumps(
            {
                "biuuuExecutable": r"D:\\biuuu\\Biuuu.exe",
                "overrideId": "legacy-id",
                "campusDirectories": [r"D:\\Game"],
                "campusExecutables": [r"D:\\Tool.exe"],
                "campusDomains": ["example.com"],
            }
        ),
        encoding="utf-8",
    )
    (tmp_path / "ownership.json").write_text(
        json.dumps({"product": "DualNetTray", "overrideId": "legacy-id"}), encoding="utf-8"
    )
    migrator = LegacyMigrator(tmp_path)
    inspection = migrator.inspect()
    assert inspection.settings_exists
    assert inspection.ownership_valid
    config = migrator.seed_config(inspection.legacy_settings)
    assert config.override_id == "legacy-id"
    assert config.direct_domains == ["example.com"]
