from __future__ import annotations

import threading
from datetime import datetime

from dualflow.controller import PollResult
from dualflow.runtime import RuntimeMonitor
from dualflow.types import StatusSnapshot


class _RuntimeController:
    def __init__(self) -> None:
        self.poll_count = 0
        self.inspect_count = 0
        self.polled = threading.Event()

    def poll(self) -> PollResult:
        self.poll_count += 1
        if self.poll_count >= 3:
            self.polled.set()
        return PollResult(
            observed_at=datetime.now().astimezone(),
            connection_count=0,
            delta_count=0,
            campus_up=True,
            candidates=(),
            fallback_result=None,
        )

    def inspect(self) -> StatusSnapshot:
        self.inspect_count += 1
        return StatusSnapshot(
            state="active",
            message="双网白名单规则已加载。",
            campus_alias="以太网 3",
            campus_up=True,
            mihomo_available=True,
            mode="rule",
            tun_enabled=True,
            rules_loaded=True,
            pending_reload=False,
            fallback_active=False,
        )


def test_runtime_monitor_collects_traffic_without_polling_rule_status() -> None:
    controller = _RuntimeController()
    monitor = RuntimeMonitor(
        controller,
        interval_seconds=0.01,
    )
    monitor.start()
    try:
        assert controller.polled.wait(0.5), "runtime monitor never collected traffic"
    finally:
        monitor.stop()

    assert controller.inspect_count == 0
