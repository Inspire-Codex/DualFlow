from __future__ import annotations

import threading
from collections.abc import Callable

from .controller import DualFlowController, PollResult


class RuntimeMonitor:
    """One-second collector loop; all policy decisions stay in the controller."""

    def __init__(
        self,
        controller: DualFlowController,
        *,
        interval_seconds: float = 1.0,
        on_result: Callable[[PollResult], None] | None = None,
        on_error: Callable[[Exception], None] | None = None,
    ) -> None:
        self.controller = controller
        self.interval_seconds = interval_seconds
        self.on_result = on_result
        self.on_error = on_error
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="DualFlowTrafficMonitor", daemon=True)
        self._thread.start()

    def stop(self, timeout: float = 5.0) -> None:
        self._stop.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout)

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                result = self.controller.poll()
                if self.on_result:
                    self.on_result(result)
            except Exception as exc:
                if self.on_error:
                    self.on_error(exc)
            self._stop.wait(self.interval_seconds)
