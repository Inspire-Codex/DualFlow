from __future__ import annotations

import os
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

from PySide6.QtCore import QCoreApplication, QObject, Qt  # noqa: E402

from dualflow.app import create_application  # noqa: E402
from dualflow.bridge import DemoController, QmlBridge  # noqa: E402
from dualflow.models import DictListModel  # noqa: E402


def test_dict_list_model_has_stable_qml_roles() -> None:
    model = DictListModel(("key", "label", "active"), ({"key": "one", "label": "一", "active": True},))

    role_by_name = {bytes(name).decode("utf-8"): number for number, name in model.roleNames().items()}
    index = model.index(0, 0)
    assert model.rowCount() == 1
    assert model.data(index, role_by_name["label"]) == "一"

    assert model.update_where("key", "one", {"active": False})
    assert model.get(0)["active"] is False
    assert model.remove_where("key", "one")
    assert model.rowCount() == 0


def test_demo_bridge_is_explicit_and_never_hides_fixture_status(qapp) -> None:
    bridge = QmlBridge(DemoController("UI 合约测试"))

    bridge.refresh()
    assert bridge.demoMode is True
    assert "受控演示" in bridge.statusMessage
    assert bridge.alertCount == 2
    assert bridge.todayCampus != "0 B"


def test_demo_chart_contract_uses_raw_values_and_real_view_controls(qapp) -> None:
    bridge = QmlBridge(DemoController("图表数据合同测试"))

    assert bridge.trafficMetric == "rate"
    assert bridge.trafficTimeRange == "today"
    points = bridge.trendPoints
    assert points
    assert {
        "timestampMs",
        "bucketStartMs",
        "bucketEndMs",
        "campus",
        "campusUpload",
        "campusDownload",
        "hotspot",
        "fallback",
    } <= points[0].keys()
    assert max(point["campus"] for point in points) > 100

    bridge.setTrafficMetric("cumulative")
    assert bridge.trafficMetric == "cumulative"
    assert bridge.trendPoints[0]["campus"] == 0

    bridge.setTrafficTimeRange("7d")
    bridge.setTrafficRouteFilter("campus")
    assert bridge.trafficTimeRange == "7d"
    assert bridge.trafficRouteFilter == "campus"


def test_demo_rule_apply_and_candidate_review_are_in_memory(qapp) -> None:
    controller = DemoController("UI 合约测试")
    bridge = QmlBridge(controller)

    bridge.setPresetEnabled("bilibili", False)
    bridge.applyRules()
    assert bridge.pendingReload is True

    first = bridge.candidateModel.get(0)
    bridge.reviewCandidate(first["candidateId"], "ignore-permanent")
    assert bridge.alertCount == 1
    assert bridge.alertHistoryCount == 2

    bridge.restoreCandidate(first["candidateId"])
    assert bridge.alertCount == 2
    assert bridge.alertHistoryCount == 1


def test_candidate_lookup_tracks_latest_pending_evidence(qapp) -> None:
    bridge = QmlBridge(DemoController("提醒弹窗实时刷新测试"))
    candidate = bridge.candidateModel.get(0)
    assert bridge.candidateById(candidate["candidateId"])["updatedAt"] == candidate["updatedAt"]

    bridge._candidate_model.update_where(
        "candidateId",
        candidate["candidateId"],
        {"rate": "2.4 MB/s", "daily": "688 MB", "updatedAt": "2026-08-29 16:55"},
    )
    refreshed = bridge.candidateById(candidate["candidateId"])
    assert refreshed["rate"] == "2.4 MB/s"
    assert refreshed["daily"] == "688 MB"
    assert refreshed["updatedAt"] == "2026-08-29 16:55"


def test_manual_refresh_clears_stale_pending_reload(qapp) -> None:
    controller = DemoController("运行态状态刷新测试")
    controller.pending_reload = True
    bridge = QmlBridge(controller)
    bridge.refresh()
    assert bridge.pendingReload is True
    assert bridge.policyActive is False

    controller.pending_reload = False
    bridge.refresh()

    assert bridge.pendingReload is False
    assert bridge.policyActive is True
    assert "受控演示" in bridge.statusMessage


def test_main_qml_loads_all_five_pages_offscreen(qapp) -> None:
    app, engine, bridge, tray = create_application(
        DemoController("offscreen 加载测试"),
        ["dualflow-ui-test"],
        show_tray=False,
    )
    assert app is qapp
    assert tray is None
    assert len(engine.rootObjects()) == 1
    assert not app.windowIcon().isNull()

    window = engine.rootObjects()[0]
    assert window.objectName() == "dualFlowMainWindow"
    assert window.minimumWidth() == 1100
    assert window.minimumHeight() == 720

    expected_pages = ("overviewPage", "trafficPage", "rulesPage", "alertsPage", "settingsPage")
    for index, object_name in enumerate(expected_pages):
        bridge.navigate(index)
        for _ in range(4):
            QCoreApplication.processEvents()
        assert window.findChild(QObject, object_name) is not None

    window.close()
    engine.deleteLater()


def test_chart_rescales_to_visible_series_and_uses_real_units(qapp) -> None:
    app, engine, bridge, _tray = create_application(
        DemoController("图表缩放合约测试"),
        ["dualflow-chart-test"],
        show_tray=False,
    )
    bridge.navigate(1)
    for _ in range(6):
        QCoreApplication.processEvents()
    window = engine.rootObjects()[0]
    chart = window.findChild(QObject, "trafficPageTrendChart")
    assert chart is not None
    chart.setProperty(
        "points",
        [
            {
                "timestampMs": 1_000,
                "bucketStartMs": 1_000,
                "bucketEndMs": 2_000,
                "campus": 100 * 1024**2,
                "campusUpload": 20 * 1024**2,
                "campusDownload": 80 * 1024**2,
                "hotspot": 4 * 1024**2,
                "hotspotUpload": 1024**2,
                "hotspotDownload": 3 * 1024**2,
                "fallback": 640 * 1024,
                "fallbackUpload": 128 * 1024,
                "fallbackDownload": 512 * 1024,
            },
            {
                "timestampMs": 11_000,
                "bucketStartMs": 10_000,
                "bucketEndMs": 11_000,
                "campus": 80 * 1024**2,
                "campusUpload": 10 * 1024**2,
                "campusDownload": 70 * 1024**2,
                "hotspot": 3 * 1024**2,
                "hotspotUpload": 1024**2,
                "hotspotDownload": 2 * 1024**2,
                "fallback": 320 * 1024,
                "fallbackUpload": 64 * 1024,
                "fallbackDownload": 256 * 1024,
            },
        ],
    )
    for _ in range(4):
        QCoreApplication.processEvents()
    all_maximum = float(chart.property("axisMaximumRaw"))
    assert "MiB" in str(chart.property("unitText"))
    assert chart.nearestPointIndex(4_000) == 0
    assert chart.nearestPointIndex(7_000) == 1
    x_fraction = (
        float(chart.timeToX(2_000)) - float(chart.property("plotLeft"))
    ) / float(chart.property("plotWidth"))
    assert x_fraction == pytest.approx(0.1, abs=0.01)

    chart.setProperty("showCampus", False)
    chart.setProperty("showFallback", False)
    for _ in range(4):
        QCoreApplication.processEvents()
    hotspot_maximum = float(chart.property("axisMaximumRaw"))

    assert hotspot_maximum < all_maximum / 10
    assert chart.property("allSeriesHidden") is False
    chart.setProperty("showHotspot", False)
    QCoreApplication.processEvents()
    assert chart.property("allSeriesHidden") is True

    window.close()
    engine.deleteLater()


def test_qml_contract_contains_accessible_status_and_no_emoji_icons() -> None:
    qml_root = Path(__file__).parents[1] / "dualflow" / "qml"
    main = (qml_root / "Main.qml").read_text(encoding="utf-8")
    theme = (qml_root / "Theme.qml").read_text(encoding="utf-8")

    for component, page in (
        ("OverviewPage", "OverviewPage.qml"),
        ("TrafficPage", "TrafficPage.qml"),
        ("RulesPage", "RulesPage.qml"),
        ("AlertsPage", "AlertsPage.qml"),
        ("SettingsPage", "SettingsPage.qml"),
    ):
        assert component + " {" in main
        assert (qml_root / page).exists()
    assert "Accessible.name" in main
    assert "#0B1020" in theme
    assert "#F6F8FC" in theme
    assert "Qt.rgba" not in theme or "rainbow" not in theme.casefold()
    assert not any(symbol in main for symbol in ("🚀", "⚙️", "📊", "🔔", "✅", "❌"))


def test_desktop_pages_have_one_scroll_owner_and_dynamic_content_height() -> None:
    qml_root = Path(__file__).parents[1] / "dualflow" / "qml"
    main = (qml_root / "Main.qml").read_text(encoding="utf-8")
    overview = (qml_root / "OverviewPage.qml").read_text(encoding="utf-8")
    traffic = (qml_root / "TrafficPage.qml").read_text(encoding="utf-8")
    rules = (qml_root / "RulesPage.qml").read_text(encoding="utf-8")

    assert "minimumWidth: 1100" in main
    assert "minimumHeight: 720" in main
    assert "ScrollView {" not in overview
    assert "trafficTableContent.implicitHeight" in traffic
    assert "Layout.preferredWidth: 230" not in traffic
    assert "ListView {" not in rules
    assert "id: customRuleRepeater" in rules
    assert "id: presetRepeater" in rules
    assert "customContent.implicitHeight" in rules
    assert "presetContent.implicitHeight" in rules


def test_manual_runtime_detection_and_alert_history_are_visible_actions() -> None:
    qml_root = Path(__file__).parents[1] / "dualflow" / "qml"
    rules = (qml_root / "RulesPage.qml").read_text(encoding="utf-8")
    alerts = (qml_root / "AlertsPage.qml").read_text(encoding="utf-8")

    assert "检测运行态" in rules
    assert "onClicked: bridge.refresh()" in rules
    assert "处理历史" in alerts
    assert "bridge.alertHistoryModel" in alerts
    assert "bridge.restoreCandidate" in alerts
    main = (qml_root / "Main.qml").read_text(encoding="utf-8")
    assert "onAlertsChanged" in main
    assert "bridge.candidateById" in main


def test_traffic_chart_has_real_metrics_tooltip_and_interactive_legends() -> None:
    qml_root = Path(__file__).parents[1] / "dualflow" / "qml"
    traffic = (qml_root / "TrafficPage.qml").read_text(encoding="utf-8")
    chart = (qml_root / "components" / "TrendChart.qml").read_text(encoding="utf-8")

    for label in ("平均吞吐", "区间用量", "累计用量"):
        assert label in traffic
    assert "bridge.setTrafficMetric" in traffic
    assert "bridge.setTrafficTimeRange" in traffic
    assert "bridge.setTrafficRouteFilter" in traffic
    assert "SeriesToggle" in traffic
    assert "niceAxis" in chart
    assert "nearestPointIndex" in chart
    assert "bucketStartMs" in chart
    assert "seriesUpload" in chart
    assert "tooltipPinned" in chart
    assert "0–100" not in chart
