from __future__ import annotations

from dualflow.app import _controller_for_launch
from dualflow.bridge import DemoController


def test_normal_launch_uses_production_controller_factory() -> None:
    assert _controller_for_launch(demo=False, smoke_test=False) is None


def test_smoke_test_is_forced_to_side_effect_free_demo_controller() -> None:
    controller = _controller_for_launch(demo=False, smoke_test=True)

    assert isinstance(controller, DemoController)
    assert controller.is_demo is True


def test_explicit_demo_uses_demo_controller() -> None:
    assert isinstance(_controller_for_launch(demo=True, smoke_test=False), DemoController)
