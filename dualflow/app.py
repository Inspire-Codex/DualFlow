from __future__ import annotations

import importlib
import os
import sys
from pathlib import Path
from typing import Any

from PySide6.QtCore import QCoreApplication, QTimer, QUrl
from PySide6.QtGui import QAction, QIcon
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtWidgets import QApplication, QMenu, QStyle, QSystemTrayIcon

from .bridge import ControllerProtocol, DemoController, QmlBridge
from .constants import PRODUCT_NAME
from .version import get_version


def _load_default_controller() -> ControllerProtocol:
    """Load the production controller lazily without making UI startup brittle."""

    try:
        module = importlib.import_module("dualflow.controller")
    except (ImportError, ModuleNotFoundError) as exc:
        return DemoController(f"真实控制器模块不可用：{exc}")

    factory = getattr(module, "create_default_controller", None)
    if callable(factory):
        try:
            return factory()
        except Exception as exc:
            return DemoController(f"真实控制器启动失败：{exc}")

    controller_type = getattr(module, "DualFlowController", None)
    if controller_type is not None:
        try:
            return controller_type()
        except Exception as exc:
            return DemoController(f"真实控制器启动失败：{exc}")
    return DemoController("真实控制器未提供受支持的创建接口")


def _controller_for_launch(*, demo: bool, smoke_test: bool) -> ControllerProtocol | None:
    """Choose a controller without letting build smoke tests touch Mihomo state."""

    if demo:
        return DemoController("显式 --demo 受控演示模式")
    if smoke_test:
        return DemoController("零副作用 --smoke-test 受控演示模式")
    return None


def _show_window(engine: QQmlApplicationEngine) -> None:
    roots = engine.rootObjects()
    if not roots:
        return
    window = roots[0]
    window.show()
    window.raise_()
    window.requestActivate()


def _create_tray(
    app: QApplication,
    engine: QQmlApplicationEngine,
    bridge: QmlBridge,
    asset_root: Path,
) -> QSystemTrayIcon | None:
    if not QSystemTrayIcon.isSystemTrayAvailable():
        bridge.set_tray_available(False)
        return None

    icon = QIcon(str(asset_root / "app.svg"))
    if icon.isNull():
        icon = app.style().standardIcon(QStyle.SP_ComputerIcon)
    tray = QSystemTrayIcon(icon, app)
    tray.setToolTip("DualFlow · 双网白名单分流")

    menu = QMenu()
    open_action = QAction("打开 DualFlow", menu)
    open_action.triggered.connect(lambda: _show_window(engine))
    menu.addAction(open_action)
    menu.addSeparator()

    campus_status = QAction("校园网：读取中", menu)
    campus_status.setEnabled(False)
    menu.addAction(campus_status)
    hotspot_status = QAction("手机热点代理：读取中", menu)
    hotspot_status.setEnabled(False)
    menu.addAction(hotspot_status)
    fallback_status = QAction("临时回退：未启用", menu)
    fallback_status.setEnabled(False)
    menu.addAction(fallback_status)

    menu.addSeparator()
    start_fallback = QAction("临时回退 15 分钟…", menu)
    start_fallback.triggered.connect(lambda: bridge.startTimeFallback(15))
    menu.addAction(start_fallback)
    stop_fallback = QAction("结束临时回退", menu)
    stop_fallback.triggered.connect(bridge.stopFallback)
    menu.addAction(stop_fallback)
    latest_alert = QAction("查看高耗提醒", menu)
    latest_alert.triggered.connect(lambda: (bridge.navigate(3), _show_window(engine)))
    menu.addAction(latest_alert)

    menu.addSeparator()
    quit_action = QAction("退出", menu)
    quit_action.triggered.connect(app.quit)
    menu.addAction(quit_action)
    tray.setContextMenu(menu)
    bridge.toastRequested.connect(
        lambda title, message: tray.showMessage(title, message, QSystemTrayIcon.Information, 6000)
    )

    def update_menu() -> None:
        campus_status.setText(
            f"校园网：{'已连接' if bridge.campusOnline else '未连接'}"
        )
        hotspot_status.setText(
            f"手机热点代理：{'可用' if bridge.hotspotOnline else '不可用'}"
        )
        fallback_status.setText(f"临时回退：{bridge.fallbackText}")
        stop_fallback.setEnabled(bridge.fallbackActive)
        latest_alert.setText(f"查看高耗提醒（{bridge.alertCount}）")

    bridge.stateChanged.connect(update_menu)
    tray.activated.connect(
        lambda reason: _show_window(engine)
        if reason in {QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick}
        else None
    )
    bridge.set_tray_available(True)
    update_menu()
    tray.show()
    return tray


def create_application(
    controller: ControllerProtocol | None = None,
    argv: list[str] | None = None,
    *,
    show_tray: bool = True,
) -> tuple[QApplication, QQmlApplicationEngine, QmlBridge, QSystemTrayIcon | None]:
    os.environ.setdefault("QT_ENABLE_HIGHDPI_SCALING", "1")
    app = QApplication.instance() or QApplication(argv or sys.argv)
    app.setApplicationName(PRODUCT_NAME)
    app.setApplicationDisplayName(PRODUCT_NAME)
    app.setApplicationVersion(get_version())
    app.setOrganizationName("DualFlow")
    app.setQuitOnLastWindowClosed(False if show_tray else True)

    package_root = Path(__file__).resolve().parent
    asset_root = package_root / "assets"
    qml_path = package_root / "qml" / "Main.qml"
    app.setWindowIcon(QIcon(str(asset_root / "app.ico")))

    active_controller = controller or _load_default_controller()
    bridge = QmlBridge(active_controller, asset_root=asset_root)
    QQuickStyle.setStyle("Basic")
    engine = QQmlApplicationEngine()
    engine.rootContext().setContextProperty("bridge", bridge)
    engine.load(QUrl.fromLocalFile(str(qml_path)))
    if not engine.rootObjects():
        raise RuntimeError(f"无法加载 DualFlow QML：{qml_path}")

    tray = _create_tray(app, engine, bridge, asset_root) if show_tray else None
    app.aboutToQuit.connect(bridge.shutdown)
    bridge.refresh()
    return app, engine, bridge, tray


def main(argv: list[str] | None = None) -> int:
    raw = list(argv or sys.argv)
    if "--unregister-override" in raw:
        from .maintenance import unregister_managed_override

        unregister_managed_override()
        return 0
    smoke_test = "--smoke-test" in raw
    demo = "--demo" in raw
    qt_argv = [value for value in raw if value not in {"--smoke-test", "--demo", "--tray"}]
    controller = _controller_for_launch(demo=demo, smoke_test=smoke_test)
    app, _engine, _bridge, _tray = create_application(
        controller=controller,
        argv=qt_argv,
        show_tray=not smoke_test,
    )
    if smoke_test:
        QTimer.singleShot(1800, app.quit)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
