import json
from pathlib import Path

import yaml

from dualflow.maintenance import unregister_managed_override
from dualflow.types import DualFlowConfig


def test_unregister_removes_only_owned_override(monkeypatch, tmp_path: Path) -> None:
    data = tmp_path / "biuuu"
    managed = data / "override" / "owned-id.yaml"
    managed.parent.mkdir(parents=True)
    managed.write_text("interface-name: WLAN\n", encoding="utf-8")
    registry = data / "override.yaml"
    registry.write_text(
        yaml.safe_dump(
            {
                "items": [
                    {"id": "owned-id", "name": "DualFlow"},
                    {"id": "external", "name": "Keep"},
                ]
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    config_path = tmp_path / "settings.json"
    config = DualFlowConfig(override_id="owned-id", biuuu_data_root=data)
    config_path.write_text(json.dumps(config.to_dict()), encoding="utf-8")
    monkeypatch.setattr("dualflow.maintenance.WindowsAdapter.data_root", staticmethod(lambda: tmp_path / "DualFlow"))

    copied = unregister_managed_override(config_path)

    assert not managed.exists()
    current = yaml.safe_load(registry.read_text(encoding="utf-8"))
    assert [item["id"] for item in current["items"]] == ["external"]
    assert copied
