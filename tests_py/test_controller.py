from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from dualflow.alerts import HighUsageAlertEngine
from dualflow.constants import CAMPUS_DIRECT, CAMPUS_POLICY, PROXY_POLICY
from dualflow.controller import ControllerPaths, DualFlowController
from dualflow.fallback import FallbackManager
from dualflow.ledger import TrafficDelta, TrafficLedger
from dualflow.mihomo import MihomoAdapter, MihomoResponse
from dualflow.policy import PolicyCompiler
from dualflow.types import DualFlowConfig
from dualflow.windows import NetworkInterface


class FakeWindows:
    def __init__(self, up: bool = True) -> None:
        self.interface = NetworkInterface(
            "以太网 3",
            "{CBB7CCD9-9E76-4F4F-8B33-D95667A4C5AF}",
            20,
            "Up" if up else "Disconnected",
            "Up",
            ("192.168.1.102",) if up else (),
            "192.168.1.1" if up else "",
            "FAST_76A2",
        )

    def find_interface(self, _guid: str):
        return self.interface

    def default_start_command(self):
        return Path("python.exe"), ("-m", "dualflow")

    def set_autostart(self, *_args, **_kwargs):
        return None


def make_controller(tmp_path: Path) -> DualFlowController:
    rules = [{"type": "DomainSuffix", "proxy": CAMPUS_POLICY}, {"type": "Match", "proxy": PROXY_POLICY}]

    def transport(method: str, path: str, body: bytes | None) -> MihomoResponse:
        import json

        if path == "/configs":
            value = {"mode": "rule", "tun": {"enable": True}}
        elif path == "/rules":
            value = {"rules": rules}
        elif path == "/connections":
            value = {"connections": []}
        elif path == f"/proxies/{CAMPUS_POLICY}":
            value = {"name": CAMPUS_POLICY, "type": "Selector", "now": CAMPUS_DIRECT}
        elif method == "PUT" and path == f"/proxies/{CAMPUS_POLICY}":
            return MihomoResponse(204, {"content-length": "0"}, b"")
        else:
            value = {}
        encoded = json.dumps(value).encode()
        return MihomoResponse(200, {"content-length": str(len(encoded))}, encoded)

    database = tmp_path / "traffic.db"
    ledger = TrafficLedger(database)
    return DualFlowController(
        config=DualFlowConfig(enabled_presets=["bilibili"]),
        paths=ControllerPaths(
            tmp_path,
            tmp_path / "settings.json",
            database,
            tmp_path / "backups",
            tmp_path / "override" / "managed.yaml",
            tmp_path / "override.yaml",
        ),
        windows=FakeWindows(),
        mihomo=MihomoAdapter(transport=transport),
        policy=PolicyCompiler(tool_root=tmp_path),
        ledger=ledger,
        alerts=HighUsageAlertEngine(database, daily_bytes_provider=ledger.daily_bytes),
        fallback=FallbackManager(database),
    )


def test_inspect_reports_active_runtime(tmp_path: Path) -> None:
    controller = make_controller(tmp_path)
    controller.paths.managed_override.parent.mkdir(parents=True)
    controller.paths.managed_override.write_text("interface-name: WLAN\n", encoding="utf-8")
    snapshot = controller.inspect()
    assert snapshot.state == "active"
    assert snapshot.campus_up


def test_poll_accepts_empty_frame(tmp_path: Path) -> None:
    controller = make_controller(tmp_path)
    result = controller.poll(now=datetime.now(timezone.utc))
    assert result.connection_count == 0
    assert result.delta_count == 0
    assert result.campus_up is True


def test_accepted_alert_uses_supported_history_status(tmp_path: Path) -> None:
    controller = make_controller(tmp_path)
    now = datetime.now(timezone.utc)
    try:
        candidate = controller.alerts.evaluate(
            [
                TrafficDelta(
                    connection_id="candidate",
                    observed_at=now,
                    elapsed_seconds=60,
                    process_name="download.exe",
                    process_path=r"C:\Apps\download.exe",
                    host="downloads.example.com",
                    destination_ip="203.0.113.8",
                    chains=("Biuuu",),
                    channel="proxy",
                    upload_bytes=0,
                    download_bytes=60 * 1024 * 1024,
                )
            ],
            now=now,
        )[0]

        result = controller.review_candidate(candidate.candidate_id, "add")

        assert result.success
        history = controller.alerts.list_history(now=now)
        assert len(history) == 1
        assert history[0].status == "accepted"
        assert history[0].can_restore is False
    finally:
        controller.close()
