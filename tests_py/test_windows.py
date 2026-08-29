from pathlib import Path

from dualflow.windows import WindowsAdapter


def test_data_paths_are_scoped_to_product(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert WindowsAdapter.data_root() == tmp_path / "DualFlow"
    assert WindowsAdapter.database_path().parent == tmp_path / "DualFlow"


def test_interface_query_is_cached(monkeypatch) -> None:
    adapter = WindowsAdapter(interface_cache_seconds=30)
    calls = 0

    def fake(_script: str):
        nonlocal calls
        calls += 1
        return {
            "alias": "以太网 3",
            "guid": "{GUID}",
            "index": 20,
            "status": "Up",
            "adminStatus": "Up",
            "ipv4": ["192.168.1.102"],
            "gateway": "192.168.1.1",
            "profile": "FAST_76A2",
        }

    monkeypatch.setattr(adapter, "_run_powershell_json", fake)
    assert adapter.list_interfaces()[0].alias == "以太网 3"
    assert adapter.list_interfaces()[0].alias == "以太网 3"
    assert calls == 1
