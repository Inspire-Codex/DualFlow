from __future__ import annotations

from dataclasses import asdict, is_dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from time import monotonic
from typing import Any, Protocol, runtime_checkable
from uuid import uuid4

from PySide6.QtCore import QObject, Property, Qt, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QFontDatabase, QGuiApplication, QPalette
from PySide6.QtWidgets import QFileDialog

from .config import ConfigError, normalize_directory, normalize_domain, normalize_executable
from .constants import DATA_FALLBACK_PRESETS_MIB, PRODUCT_NAME, TIME_FALLBACK_PRESETS_MINUTES
from .models import DictListModel
from .presets import PRESET_ALIASES, detect_presets
from .traffic_series import TrafficSeries, TrafficSeriesBuilder
from .types import DualFlowConfig, FallbackLimit, StatusSnapshot
from .version import get_version


@runtime_checkable
class ControllerProtocol(Protocol):
    def inspect(self) -> Any: ...

    def plan(self, config: DualFlowConfig) -> Any: ...

    def apply(self, plan_id: str) -> Any: ...

    def start_fallback(self, limit: FallbackLimit) -> Any: ...

    def stop_fallback(self, reason: str) -> Any: ...

    def review_candidate(self, candidate_id: str, decision: str) -> Any: ...

    def restore_candidate(self, candidate_id: str) -> Any: ...


class DemoController:
    """In-memory controller used only when no production controller is injected."""

    is_demo = True

    def __init__(self, reason: str = "未注入真实控制器") -> None:
        self.fallback_active = False
        self.pending_reload = False
        self.reason = reason

    def inspect(self) -> StatusSnapshot:
        return StatusSnapshot(
            state="demo",
            message=f"受控演示数据：{self.reason}",
            campus_alias="以太网 3",
            campus_up=True,
            mihomo_available=True,
            mode="rule",
            tun_enabled=True,
            rules_loaded=not self.pending_reload,
            pending_reload=self.pending_reload,
            fallback_active=self.fallback_active,
        )

    def plan(self, config: DualFlowConfig) -> dict[str, Any]:
        return {"plan_id": f"demo-{uuid4().hex[:8]}", "config": config.to_dict()}

    def apply(self, plan_id: str) -> dict[str, Any]:
        self.pending_reload = True
        return {
            "success": True,
            "state": "pending-reload",
            "message": f"演示计划 {plan_id} 已模拟应用，未写入任何文件",
        }

    def start_fallback(self, limit: FallbackLimit) -> dict[str, Any]:
        self.fallback_active = True
        return {
            "lease_id": f"demo-{uuid4().hex[:8]}",
            "limit": limit,
            "started_at": datetime.now(UTC),
        }

    def stop_fallback(self, reason: str) -> dict[str, Any]:
        self.fallback_active = False
        return {"success": True, "reason": reason, "closed_connection_ids": ()}

    def review_candidate(self, candidate_id: str, decision: str) -> dict[str, Any]:
        if decision == "add":
            self.pending_reload = True
        return {
            "success": True,
            "state": "pending-reload" if decision == "add" else "reviewed",
            "message": f"演示候选 {candidate_id} 已标记为 {decision}",
        }

    def restore_candidate(self, candidate_id: str) -> dict[str, Any]:
        return {
            "success": True,
            "state": "restored",
            "message": f"演示候选 {candidate_id} 已恢复",
        }


def _value(value: Any, name: str, default: Any = None) -> Any:
    if isinstance(value, dict):
        return value.get(name, default)
    return getattr(value, name, default)


def _human_bytes(value: int | float) -> str:
    number = float(max(0, value))
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if number < 1024 or unit == "TB":
            digits = 0 if unit in {"B", "KB"} else 1
            return f"{number:.{digits}f} {unit}"
        number /= 1024
    return "0 B"


class QmlBridge(QObject):
    pageIndexChanged = Signal()
    themeModeChanged = Signal()
    stateChanged = Signal()
    trafficChartChanged = Signal()
    alertsChanged = Signal()
    busyChanged = Signal()
    trayAvailableChanged = Signal()
    toastRequested = Signal(str, str)
    candidateReviewRequested = Signal("QVariantMap")
    fallbackDialogRequested = Signal()
    clearLedgerDialogRequested = Signal()
    systemDarkChanged = Signal()
    runtimeResultReady = Signal(object)
    runtimePollError = Signal(str)

    def __init__(
        self,
        controller: ControllerProtocol | None = None,
        *,
        asset_root: Path | None = None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._controller: ControllerProtocol = controller or DemoController()
        self._demo_mode = bool(getattr(self._controller, "is_demo", False))
        self._asset_root = asset_root or Path(__file__).with_name("assets")
        self._page_index = 0
        self._theme_mode = "system"
        self._busy = False
        self._tray_available = False
        self._last_error = ""
        self._status_message = "正在读取状态"
        self._campus_alias = "以太网 3"
        self._campus_online = False
        self._hotspot_online = False
        self._mihomo_available = False
        self._mode = "未知"
        self._tun_enabled = False
        self._rules_loaded = False
        self._pending_reload = False
        self._fallback_active = False
        self._fallback_text = "未启用"
        self._fallback_deadline: datetime | None = None
        self._fallback_bytes: int | None = None
        self._geosite_hash = "等待后端连接"
        self._geosite_modified = "—"
        controller_config = getattr(self._controller, "config", None)
        self._has_controller_config = isinstance(controller_config, DualFlowConfig)
        self._config = (
            DualFlowConfig.from_dict(controller_config.to_dict())
            if self._has_controller_config
            else DualFlowConfig()
        )

        presets = self._default_presets()
        if self._has_controller_config:
            try:
                detected = {
                    item.preset.preset_id: item
                    for item in detect_presets(
                        biuuu_executable=self._config.biuuu_executable,
                        tool_root=Path(__file__).resolve().parent,
                    )
                }
                for preset in presets:
                    canonical = PRESET_ALIASES.get(str(preset["key"]), str(preset["key"]))
                    item = detected.get(canonical)
                    if item is not None:
                        preset["detected"] = item.available
                        found = (*item.existing_directories, *item.existing_executables)
                        if found:
                            preset["scope"] = f"已检测 {len(found)} 项"
            except Exception:
                pass
            enabled_presets = set(self._config.enabled_presets)
            for preset in presets:
                canonical = PRESET_ALIASES.get(str(preset["key"]), str(preset["key"]))
                preset["active"] = canonical in enabled_presets

        self._preset_model = DictListModel(
            ("key", "name", "description", "category", "active", "detected", "scope"),
            presets,
            self,
        )
        self._custom_rule_model = DictListModel(
            ("kind", "value", "display"),
            self._custom_rule_rows(),
            self,
        )
        fixture_traffic = self._demo_traffic() if self._demo_mode else ()
        fixture_top_apps = self._demo_top_apps() if self._demo_mode else ()
        fixture_candidates = self._demo_candidates() if self._demo_mode else ()
        fixture_history = self._demo_history() if self._demo_mode else ()
        self._traffic_model = DictListModel(
            ("name", "kind", "route", "download", "upload", "total", "status"),
            fixture_traffic,
            self,
        )
        self._top_app_model = DictListModel(
            ("name", "subtitle", "amount", "route", "ratio"),
            fixture_top_apps,
            self,
        )
        self._candidate_model = DictListModel(
            (
                "candidateId",
                "name",
                "kind",
                "rate",
                "daily",
                "suggestion",
                "host",
                "processPath",
                "severity",
                "createdAt",
                "updatedAt",
            ),
            fixture_candidates,
            self,
        )
        self._alert_history_model = DictListModel(
            (
                "candidateId",
                "name",
                "kind",
                "rate",
                "daily",
                "suggestion",
                "host",
                "processPath",
                "severity",
                "status",
                "statusText",
                "createdAt",
                "updatedAt",
                "ignoredUntil",
                "canRestore",
                "permanent",
                "ignoreActive",
            ),
            fixture_history,
            self,
        )
        self._traffic_metric = "rate"
        self._traffic_time_range = "today"
        self._traffic_route_filter = "all"
        self._traffic_bucket_label = "5 分钟"
        self._traffic_series: TrafficSeries | None = None
        self._traffic_range_upload_bytes = 0
        self._traffic_range_download_bytes = 0
        self._last_dashboard_refresh = 0.0
        self._trend_points = self._demo_trend_points(self._traffic_metric, self._traffic_time_range) if self._demo_mode else []
        if self._demo_mode:
            self._update_demo_range_totals()
        self._today_campus_bytes = int(7.84 * 1024**3) if self._demo_mode else 0
        self._today_hotspot_bytes = int(684 * 1024**2) if self._demo_mode else 0
        self._ledger_size_bytes = int(3.7 * 1024**2) if self._demo_mode else 0

        self._clock = QTimer(self)
        self._clock.setInterval(1000)
        self._clock.timeout.connect(self._tick_fallback)
        self._clock.start()

        self._runtime_monitor = None
        self.runtimeResultReady.connect(self._on_runtime_result)
        self.runtimePollError.connect(self._on_runtime_error)
        if not self._demo_mode and callable(getattr(self._controller, "poll", None)):
            from .runtime import RuntimeMonitor

            self._runtime_monitor = RuntimeMonitor(
                self._controller,
                on_result=self.runtimeResultReady.emit,
                on_error=lambda error: self.runtimePollError.emit(str(error)),
            )
            self._runtime_monitor.start()
            self._load_runtime_data()

        app = QGuiApplication.instance()
        if app is not None:
            try:
                app.paletteChanged.connect(self.systemDarkChanged)
                app.styleHints().colorSchemeChanged.connect(self.systemDarkChanged)
            except (AttributeError, TypeError):
                pass

    @staticmethod
    def _default_presets() -> list[dict[str, Any]]:
        return [
            {"key": "bilibili", "name": "Bilibili", "description": "视频、漫画、游戏、猫耳与国际站分类", "category": "影音", "active": True, "detected": True, "scope": "GEOSITE,bilibili"},
            {"key": "gzu-library-journals", "name": "贵州大学图书馆期刊导航", "description": "导航页期刊数据库域名与定向 DNS", "category": "文献", "active": False, "detected": True, "scope": "86 个域名"},
            {"key": "steam", "name": "Steam", "description": "商店、下载与已检测到的游戏库", "category": "游戏", "active": True, "detected": True, "scope": "3 个游戏库"},
            {"key": "tencent-games", "name": "腾讯游戏", "description": "WeGame、英雄联盟、Delta Force 与反作弊组件", "category": "游戏", "active": True, "detected": True, "scope": "本机目录"},
            {"key": "douyin", "name": "抖音", "description": "桌面客户端及其下载目录", "category": "影音", "active": True, "detected": True, "scope": "F:\\douyin"},
            {"key": "wechat", "name": "微信", "description": "客户端、动态插件与文件传输", "category": "通信", "active": True, "detected": True, "scope": "进程与目录"},
            {"key": "qq", "name": "QQ", "description": "客户端与文件传输", "category": "通信", "active": True, "detected": True, "scope": "D:\\AppQQ"},
            {"key": "netease-gameviewer", "name": "网易 UU 远程", "description": "远程桌面的视频流量", "category": "远程", "active": True, "detected": True, "scope": "GameViewer"},
            {"key": "xunlei", "name": "迅雷", "description": "下载器与浏览器辅助程序", "category": "下载", "active": True, "detected": False, "scope": "待检测路径"},
            {"key": "baidu-netdisk", "name": "百度网盘", "description": "客户端、后台服务与下载任务", "category": "下载", "active": True, "detected": False, "scope": "待检测路径"},
            {"key": "windows-update", "name": "Windows 更新", "description": "仅使用 Microsoft 官方更新端点", "category": "系统", "active": True, "detected": True, "scope": "域名规则"},
            {"key": "iqiyi", "name": "爱奇艺", "description": "网页与桌面视频流量", "category": "可选影音", "active": False, "detected": False, "scope": "域名预设"},
            {"key": "youku", "name": "优酷", "description": "网页与桌面视频流量", "category": "可选影音", "active": False, "detected": False, "scope": "域名预设"},
            {"key": "kuaishou", "name": "快手", "description": "网页与桌面视频流量", "category": "可选影音", "active": False, "detected": False, "scope": "域名预设"},
            {"key": "douyu", "name": "斗鱼", "description": "直播与回放流量", "category": "可选影音", "active": False, "detected": False, "scope": "域名预设"},
            {"key": "huya", "name": "虎牙", "description": "直播与回放流量", "category": "可选影音", "active": False, "detected": False, "scope": "域名预设"},
            {"key": "mgtv", "name": "芒果 TV", "description": "网页与桌面视频流量", "category": "可选影音", "active": False, "detected": False, "scope": "域名预设"},
        ]

    def _custom_rule_rows(self) -> list[dict[str, str]]:
        rows: list[dict[str, str]] = []
        rows.extend({"kind": "directory", "value": value, "display": "目录"} for value in self._config.direct_directories)
        rows.extend({"kind": "executable", "value": value, "display": "程序"} for value in self._config.direct_executables)
        rows.extend({"kind": "domain", "value": value, "display": "网站"} for value in self._config.direct_domains)
        return rows

    def _sync_custom_rule_model(self) -> None:
        self._custom_rule_model.set_items(self._custom_rule_rows())
        self.stateChanged.emit()

    @staticmethod
    def _demo_traffic() -> list[dict[str, Any]]:
        return [
            {"name": "bilibili.com", "kind": "网站", "route": "校园网", "download": "4.8 GB", "upload": "32 MB", "total": "4.83 GB", "status": "白名单"},
            {"name": "steam.exe", "kind": "程序", "route": "校园网", "download": "2.1 GB", "upload": "18 MB", "total": "2.12 GB", "status": "白名单"},
            {"name": "Codex.exe", "kind": "程序", "route": "手机热点", "download": "284 MB", "upload": "46 MB", "total": "330 MB", "status": "代理"},
            {"name": "ChatGPT.exe", "kind": "程序", "route": "手机热点", "download": "164 MB", "upload": "21 MB", "total": "185 MB", "status": "代理"},
            {"name": "video.example.cn", "kind": "网站", "route": "手机热点", "download": "154 MB", "upload": "2 MB", "total": "156 MB", "status": "待确认"},
        ]

    @staticmethod
    def _demo_top_apps() -> list[dict[str, Any]]:
        return [
            {"name": "Bilibili", "subtitle": "校园白名单", "amount": "4.83 GB", "route": "campus", "ratio": 0.88},
            {"name": "Steam", "subtitle": "校园白名单", "amount": "2.12 GB", "route": "campus", "ratio": 0.56},
            {"name": "Codex", "subtitle": "手机热点代理", "amount": "330 MB", "route": "hotspot", "ratio": 0.34},
            {"name": "ChatGPT", "subtitle": "手机热点代理", "amount": "185 MB", "route": "hotspot", "ratio": 0.21},
        ]

    @staticmethod
    def _demo_candidates() -> list[dict[str, Any]]:
        return [
            {
                "candidateId": "demo-domain-video",
                "name": "video.example.cn",
                "kind": "域名",
                "rate": "1.4 MB/s · 74 秒",
                "daily": "156 MB",
                "suggestion": "DOMAIN-SUFFIX,video.example.cn",
                "host": "video.example.cn",
                "processPath": "C:\\Program Files\\Browser\\browser.exe",
                "severity": "持续高耗",
                "createdAt": "2026-08-29 09:00",
                "updatedAt": "2026-08-29 09:05",
            },
            {
                "candidateId": "demo-process-cloud",
                "name": "CloudDownload.exe",
                "kind": "程序",
                "rate": "620 KB/s",
                "daily": "228 MB",
                "suggestion": "PROCESS-PATH,C:\\Apps\\CloudDownload\\CloudDownload.exe",
                "host": "download.example.cn",
                "processPath": "C:\\Apps\\CloudDownload\\CloudDownload.exe",
                "severity": "日累计高耗",
                "createdAt": "2026-08-29 08:20",
                "updatedAt": "2026-08-29 09:04",
            },
        ]

    @staticmethod
    def _demo_history() -> list[dict[str, Any]]:
        return [
            {
                "candidateId": "demo-ignored-history",
                "name": "archive.example.cn",
                "kind": "域名",
                "rate": "1.8 MB/s",
                "daily": "482 MB",
                "suggestion": "DOMAIN-SUFFIX,archive.example.cn",
                "host": "archive.example.cn",
                "processPath": r"C:\Program Files\Browser\browser.exe",
                "severity": "持续或日累计高耗",
                "status": "ignored",
                "statusText": "已永久忽略",
                "createdAt": "2026-08-26 21:10",
                "updatedAt": "2026-08-26 21:18",
                "ignoredUntil": "永久",
                "canRestore": True,
                "permanent": True,
                "ignoreActive": True,
            }
        ]

    @staticmethod
    def _demo_trend_points(metric: str, range_key: str) -> list[dict[str, Any]]:
        bucket_seconds, count = {
            "today": (5 * 60, 12),
            "7d": (60 * 60, 24),
            "30d": (24 * 60 * 60, 30),
        }.get(range_key, (5 * 60, 12))
        end = datetime.now(UTC).replace(second=0, microsecond=0)
        start = end - timedelta(seconds=bucket_seconds * count)
        rows: list[dict[str, Any]] = []
        cumulative = {"campus": [0.0, 0.0], "hotspot": [0.0, 0.0], "fallback": [0.0, 0.0]}
        if metric == "cumulative":
            rows.append(QmlBridge._flat_demo_point(start, start, cumulative))
        for index in range(count):
            bucket_start = start + timedelta(seconds=index * bucket_seconds)
            bucket_end = bucket_start + timedelta(seconds=bucket_seconds)
            campus_download = (18 + (index * 17) % 72) * 1024**2
            campus_upload = (2 + (index * 3) % 9) * 1024**2
            hotspot_download = (7 + (index * 5) % 21) * 1024**2
            hotspot_upload = (2 + (index * 2) % 8) * 1024**2
            fallback_download = (6 * 1024**2) if index in {5, 6} else 0
            fallback_upload = (1 * 1024**2) if index in {5, 6} else 0
            raw = {
                "campus": [float(campus_upload), float(campus_download)],
                "hotspot": [float(hotspot_upload), float(hotspot_download)],
                "fallback": [float(fallback_upload), float(fallback_download)],
            }
            values: dict[str, list[float]] = {}
            for channel, pair in raw.items():
                cumulative[channel][0] += pair[0]
                cumulative[channel][1] += pair[1]
                if metric == "rate":
                    values[channel] = [pair[0] / bucket_seconds, pair[1] / bucket_seconds]
                elif metric == "cumulative":
                    values[channel] = list(cumulative[channel])
                else:
                    values[channel] = pair
            rows.append(
                QmlBridge._flat_demo_point(
                    bucket_end if metric == "cumulative" else bucket_start,
                    bucket_end,
                    values,
                    bucket_start=bucket_start,
                )
            )
        return rows

    @staticmethod
    def _flat_demo_point(
        timestamp: datetime,
        bucket_end: datetime,
        values: dict[str, list[float]],
        *,
        bucket_start: datetime | None = None,
    ) -> dict[str, Any]:
        start = bucket_start or timestamp
        return {
            "timestampMs": int(timestamp.timestamp() * 1000),
            "bucketStartMs": int(start.timestamp() * 1000),
            "bucketEndMs": int(bucket_end.timestamp() * 1000),
            "campusUpload": values["campus"][0],
            "campusDownload": values["campus"][1],
            "campus": sum(values["campus"]),
            "hotspotUpload": values["hotspot"][0],
            "hotspotDownload": values["hotspot"][1],
            "hotspot": sum(values["hotspot"]),
            "fallbackUpload": values["fallback"][0],
            "fallbackDownload": values["fallback"][1],
            "fallback": sum(values["fallback"]),
        }

    def _update_demo_range_totals(self) -> None:
        raw = self._demo_trend_points("bucket", self._traffic_time_range)
        channels = {
            "all": ("campus", "hotspot", "fallback"),
            "campus": ("campus",),
            "hotspot": ("hotspot",),
            "fallback": ("fallback",),
        }[self._traffic_route_filter]
        self._traffic_range_upload_bytes = int(
            sum(sum(point[f"{channel}Upload"] for channel in channels) for point in raw)
        )
        self._traffic_range_download_bytes = int(
            sum(sum(point[f"{channel}Download"] for channel in channels) for point in raw)
        )

    @Property(QObject, constant=True)
    def presetModel(self) -> QObject:  # noqa: N802
        return self._preset_model

    @Property(QObject, constant=True)
    def customRuleModel(self) -> QObject:  # noqa: N802
        return self._custom_rule_model

    @Property(QObject, constant=True)
    def trafficModel(self) -> QObject:  # noqa: N802
        return self._traffic_model

    @Property(QObject, constant=True)
    def topAppModel(self) -> QObject:  # noqa: N802
        return self._top_app_model

    @Property(QObject, constant=True)
    def candidateModel(self) -> QObject:  # noqa: N802
        return self._candidate_model

    @Property(QObject, constant=True)
    def alertHistoryModel(self) -> QObject:  # noqa: N802
        return self._alert_history_model

    @Property("QVariantList", notify=trafficChartChanged)
    def trendPoints(self) -> list[dict[str, Any]]:  # noqa: N802
        return list(self._trend_points)

    @Property(str, notify=trafficChartChanged)
    def trafficMetric(self) -> str:  # noqa: N802
        return self._traffic_metric

    @Property(str, notify=trafficChartChanged)
    def trafficTimeRange(self) -> str:  # noqa: N802
        return self._traffic_time_range

    @Property(str, notify=trafficChartChanged)
    def trafficRouteFilter(self) -> str:  # noqa: N802
        return self._traffic_route_filter

    @Property(str, notify=trafficChartChanged)
    def trafficBucketLabel(self) -> str:  # noqa: N802
        return self._traffic_bucket_label

    @Property(str, notify=trafficChartChanged)
    def trafficRangeUpload(self) -> str:  # noqa: N802
        return _human_bytes(self._traffic_range_upload_bytes)

    @Property(str, notify=trafficChartChanged)
    def trafficRangeDownload(self) -> str:  # noqa: N802
        return _human_bytes(self._traffic_range_download_bytes)

    @Property(str, notify=trafficChartChanged)
    def trafficRangeTotal(self) -> str:  # noqa: N802
        return _human_bytes(self._traffic_range_upload_bytes + self._traffic_range_download_bytes)

    @Property(int, notify=pageIndexChanged)
    def pageIndex(self) -> int:  # noqa: N802
        return self._page_index

    @Property(str, notify=themeModeChanged)
    def themeMode(self) -> str:  # noqa: N802
        return self._theme_mode

    @Property(bool, constant=True)
    def demoMode(self) -> bool:  # noqa: N802
        return self._demo_mode

    @Property(str, constant=True)
    def productName(self) -> str:  # noqa: N802
        return PRODUCT_NAME

    @Property(str, constant=True)
    def version(self) -> str:
        return get_version()

    @Property(bool, notify=systemDarkChanged)
    def systemDark(self) -> bool:  # noqa: N802
        app = QGuiApplication.instance()
        if app is None:
            return True
        try:
            scheme = app.styleHints().colorScheme()
            if scheme == Qt.ColorScheme.Dark:
                return True
            if scheme == Qt.ColorScheme.Light:
                return False
        except (AttributeError, TypeError):
            pass
        return app.palette().color(QPalette.Window).lightness() < 128

    @Property(str, constant=True)
    def uiFontFamily(self) -> str:  # noqa: N802
        installed = set(QFontDatabase.families())
        # A single Latin-only family prevents Qt Quick's Chinese fallback on
        # some Windows/offscreen renderers. Prefer a CJK-complete UI family.
        for family in ("Microsoft YaHei UI", "Microsoft YaHei", "Segoe UI Variable Text", "Segoe UI"):
            if family in installed:
                return family
        return QGuiApplication.font().family()

    @Property(bool, notify=busyChanged)
    def busy(self) -> bool:
        return self._busy

    @Property(bool, notify=trayAvailableChanged)
    def trayAvailable(self) -> bool:  # noqa: N802
        return self._tray_available

    @Property(str, notify=stateChanged)
    def lastError(self) -> str:  # noqa: N802
        return self._last_error

    @Property(str, notify=stateChanged)
    def statusMessage(self) -> str:  # noqa: N802
        return self._status_message

    @Property(str, notify=stateChanged)
    def campusAlias(self) -> str:  # noqa: N802
        return self._campus_alias

    @Property(bool, notify=stateChanged)
    def campusOnline(self) -> bool:  # noqa: N802
        return self._campus_online

    @Property(bool, notify=stateChanged)
    def hotspotOnline(self) -> bool:  # noqa: N802
        return self._hotspot_online

    @Property(bool, notify=stateChanged)
    def mihomoAvailable(self) -> bool:  # noqa: N802
        return self._mihomo_available

    @Property(str, notify=stateChanged)
    def modeText(self) -> str:  # noqa: N802
        return self._mode

    @Property(bool, notify=stateChanged)
    def tunEnabled(self) -> bool:  # noqa: N802
        return self._tun_enabled

    @Property(bool, notify=stateChanged)
    def policyActive(self) -> bool:  # noqa: N802
        return self._mode == "rule" and self._tun_enabled and self._rules_loaded and not self._pending_reload

    @Property(bool, notify=stateChanged)
    def pendingReload(self) -> bool:  # noqa: N802
        return self._pending_reload

    @Property(bool, notify=stateChanged)
    def fallbackActive(self) -> bool:  # noqa: N802
        return self._fallback_active

    @Property(str, notify=stateChanged)
    def fallbackText(self) -> str:  # noqa: N802
        return self._fallback_text

    @Property(str, notify=stateChanged)
    def todayCampus(self) -> str:  # noqa: N802
        return _human_bytes(self._today_campus_bytes)

    @Property(str, notify=stateChanged)
    def todayHotspot(self) -> str:  # noqa: N802
        return _human_bytes(self._today_hotspot_bytes)

    @Property(str, notify=stateChanged)
    def ledgerSize(self) -> str:  # noqa: N802
        return _human_bytes(self._ledger_size_bytes)

    @Property(int, notify=stateChanged)
    def alertCount(self) -> int:  # noqa: N802
        return self._candidate_model.rowCount()

    @Property(int, notify=stateChanged)
    def alertHistoryCount(self) -> int:  # noqa: N802
        return self._alert_history_model.rowCount()

    @Property(int, notify=stateChanged)
    def activeRuleCount(self) -> int:  # noqa: N802
        return sum(1 for item in self._preset_model.as_list() if item.get("active"))

    @Property(str, notify=stateChanged)
    def geositeHash(self) -> str:  # noqa: N802
        return self._geosite_hash

    @Property(str, notify=stateChanged)
    def geositeModified(self) -> str:  # noqa: N802
        return self._geosite_modified

    @Property(str, constant=True)
    def campusInterfaceGuid(self) -> str:  # noqa: N802
        return self._config.campus_interface_guid

    @Property(str, constant=True)
    def biuuuExecutable(self) -> str:  # noqa: N802
        return str(self._config.biuuu_executable)

    @Property(str, constant=True)
    def biuuuDataRoot(self) -> str:  # noqa: N802
        return str(self._config.biuuu_data_root)

    @Property(str, constant=True)
    def controllerPipe(self) -> str:  # noqa: N802
        return self._config.controller_pipe

    @Property(int, notify=stateChanged)
    def rateThresholdMib(self) -> int:  # noqa: N802
        return max(1, round(self._config.usage_rate_threshold_bps / 1024**2))

    @Property(int, notify=stateChanged)
    def rateDurationSeconds(self) -> int:  # noqa: N802
        return self._config.usage_rate_duration_seconds

    @Property(int, notify=stateChanged)
    def dailyThresholdMib(self) -> int:  # noqa: N802
        return max(1, round(self._config.usage_daily_threshold_bytes / 1024**2))

    @Property(bool, notify=stateChanged)
    def autostart(self) -> bool:
        return self._config.autostart

    @Property("QVariantList", constant=True)
    def timeFallbackPresets(self) -> list[int]:  # noqa: N802
        return list(TIME_FALLBACK_PRESETS_MINUTES)

    @Property("QVariantList", constant=True)
    def dataFallbackPresets(self) -> list[int]:  # noqa: N802
        return list(DATA_FALLBACK_PRESETS_MIB)

    def set_tray_available(self, available: bool) -> None:
        if self._tray_available == available:
            return
        self._tray_available = available
        self.trayAvailableChanged.emit()

    @Slot(str, result=QUrl)
    def assetUrl(self, name: str) -> QUrl:  # noqa: N802
        safe_name = Path(name).name
        return QUrl.fromLocalFile(str((self._asset_root / safe_name).resolve()))

    @Slot(int)
    def navigate(self, index: int) -> None:
        bounded = max(0, min(4, int(index)))
        if bounded == self._page_index:
            return
        self._page_index = bounded
        self.pageIndexChanged.emit()
        if not self._demo_mode and bounded in {0, 1} and monotonic() - self._last_dashboard_refresh >= 1.0:
            self._load_runtime_data()

    @Slot(str)
    def setTrafficMetric(self, metric: str) -> None:  # noqa: N802
        if metric not in {"rate", "bucket", "cumulative"} or metric == self._traffic_metric:
            return
        self._traffic_metric = metric
        if self._demo_mode:
            self._trend_points = self._demo_trend_points(metric, self._traffic_time_range)
            self.trafficChartChanged.emit()
        else:
            ledger = getattr(self._controller, "ledger", None)
            if ledger is not None:
                self._refresh_traffic_series(ledger)
        self.stateChanged.emit()

    @Slot(str)
    def setTrafficTimeRange(self, range_key: str) -> None:  # noqa: N802
        if range_key not in {"today", "7d", "30d"} or range_key == self._traffic_time_range:
            return
        self._traffic_time_range = range_key
        self._traffic_bucket_label = {"today": "5 分钟", "7d": "1 小时", "30d": "1 天"}[range_key]
        if self._demo_mode:
            self._trend_points = self._demo_trend_points(self._traffic_metric, range_key)
            self._update_demo_range_totals()
            self.trafficChartChanged.emit()
        else:
            ledger = getattr(self._controller, "ledger", None)
            if ledger is not None:
                self._refresh_traffic_series(ledger)
                self._load_traffic_rankings(ledger)
        self.stateChanged.emit()

    @Slot(str)
    def setTrafficRouteFilter(self, route_filter: str) -> None:  # noqa: N802
        if route_filter not in {"all", "campus", "hotspot", "fallback"} or route_filter == self._traffic_route_filter:
            return
        self._traffic_route_filter = route_filter
        if self._demo_mode:
            self._update_demo_range_totals()
        else:
            ledger = getattr(self._controller, "ledger", None)
            if ledger is not None:
                self._load_traffic_rankings(ledger)
                self._update_range_totals()
        self.trafficChartChanged.emit()
        self.stateChanged.emit()

    @Slot(str)
    def setThemeMode(self, mode: str) -> None:  # noqa: N802
        if mode not in {"system", "dark", "light"} or mode == self._theme_mode:
            return
        self._theme_mode = mode
        self.themeModeChanged.emit()

    @Slot()
    def refresh(self) -> None:
        if self._busy:
            return
        self._set_busy(True)
        self._last_error = ""
        try:
            snapshot = self._controller.inspect()
            self._apply_status_snapshot(snapshot)
            if not self._demo_mode:
                self._load_runtime_data()
        except Exception as exc:  # UI boundary: surface controller errors without crashing QML
            self._last_error = str(exc)
            self._status_message = "状态读取失败"
            self.toastRequested.emit("读取失败", str(exc))
        finally:
            self._set_busy(False)
            self.stateChanged.emit()

    def _apply_status_snapshot(self, snapshot: Any) -> None:
        self._campus_alias = str(_value(snapshot, "campus_alias", "以太网 3") or "以太网 3")
        self._campus_online = bool(_value(snapshot, "campus_up", False))
        self._mihomo_available = bool(_value(snapshot, "mihomo_available", False))
        self._hotspot_online = self._mihomo_available
        self._mode = str(_value(snapshot, "mode", "未知") or "未知")
        self._tun_enabled = bool(_value(snapshot, "tun_enabled", False))
        self._rules_loaded = bool(_value(snapshot, "rules_loaded", False))
        self._pending_reload = bool(_value(snapshot, "pending_reload", False))
        self._fallback_active = bool(_value(snapshot, "fallback_active", False))
        self._status_message = str(_value(snapshot, "message", "状态已刷新"))
        if not self._fallback_active:
            self._fallback_text = "未启用"

    @Slot(str, bool)
    def setPresetEnabled(self, key: str, active: bool) -> None:  # noqa: N802
        if self._preset_model.update_where("key", key, {"active": bool(active)}):
            enabled = [
                str(item["key"])
                for item in self._preset_model.as_list()
                if item.get("active")
            ]
            self._config.enabled_presets = enabled
            self.stateChanged.emit()

    @Slot(str)
    def addDomain(self, domain: str) -> None:  # noqa: N802
        try:
            normalized = normalize_domain(domain)
        except ConfigError as exc:
            self.toastRequested.emit("域名无效", str(exc))
            return
        if normalized not in self._config.direct_domains:
            self._config.direct_domains.append(normalized)
            self._sync_custom_rule_model()
        self.toastRequested.emit("已加入草稿", f"{normalized} 将在应用后进入校园白名单")

    @Slot()
    def chooseExecutable(self) -> None:  # noqa: N802
        selected, _filter = QFileDialog.getOpenFileName(None, "选择校园直连程序", "", "Windows 程序 (*.exe)")
        if not selected:
            return
        try:
            normalized = normalize_executable(
                selected,
                biuuu_executable=self._config.biuuu_executable,
                tool_root=Path(__file__).resolve().parent,
                allow_missing=False,
            )
        except ConfigError as exc:
            self.toastRequested.emit("程序不可加入", str(exc))
            return
        if normalized not in self._config.direct_executables:
            self._config.direct_executables.append(normalized)
            self._sync_custom_rule_model()

    @Slot()
    def chooseDirectory(self) -> None:  # noqa: N802
        selected = QFileDialog.getExistingDirectory(None, "选择校园直连目录")
        if not selected:
            return
        try:
            normalized = normalize_directory(
                selected,
                biuuu_executable=self._config.biuuu_executable,
                tool_root=Path(__file__).resolve().parent,
                allow_missing=False,
            )
        except ConfigError as exc:
            self.toastRequested.emit("目录不可加入", str(exc))
            return
        if normalized not in self._config.direct_directories:
            self._config.direct_directories.append(normalized)
            self._sync_custom_rule_model()

    @Slot(int)
    def removeCustomRule(self, row: int) -> None:  # noqa: N802
        item = self._custom_rule_model.get(row)
        kind, value = item.get("kind"), item.get("value")
        target = {
            "directory": self._config.direct_directories,
            "executable": self._config.direct_executables,
            "domain": self._config.direct_domains,
        }.get(str(kind))
        if target is not None and value in target:
            target.remove(value)
            self._sync_custom_rule_model()

    @Slot()
    def applyRules(self) -> None:  # noqa: N802
        if self._busy:
            return
        self._set_busy(True)
        try:
            plan = self._controller.plan(self._config)
            plan_id = str(_value(plan, "plan_id", ""))
            if not plan_id:
                raise RuntimeError("控制器未返回 plan_id")
            result = self._controller.apply(plan_id)
            if not bool(_value(result, "success", False)):
                raise RuntimeError(str(_value(result, "message", "应用失败")))
            self._pending_reload = True
            self._status_message = str(_value(result, "message", "覆写已写入，等待手动重载"))
            self.toastRequested.emit("等待手动重载", "规则已写入；DualFlow 不会自动重启 Biuuu")
        except Exception as exc:
            self._last_error = str(exc)
            self.toastRequested.emit("应用失败", str(exc))
        finally:
            self._set_busy(False)
            self.stateChanged.emit()

    @Slot()
    def openFallbackDialog(self) -> None:  # noqa: N802
        self.fallbackDialogRequested.emit()

    @Slot(int)
    def startTimeFallback(self, minutes: int) -> None:  # noqa: N802
        self._start_fallback(FallbackLimit("time", max(1, min(60, int(minutes)))))

    @Slot(int)
    def startDataFallback(self, mebibytes: int) -> None:  # noqa: N802
        self._start_fallback(FallbackLimit("data", max(1, min(2048, int(mebibytes)))))

    def _start_fallback(self, limit: FallbackLimit) -> None:
        try:
            self._controller.start_fallback(limit)
            self._fallback_active = True
            if limit.kind == "time":
                self._fallback_deadline = datetime.now(UTC) + timedelta(minutes=limit.value)
                self._fallback_bytes = None
            else:
                self._fallback_deadline = None
                self._fallback_bytes = limit.value * 1024**2
                self._fallback_text = f"剩余 {_human_bytes(self._fallback_bytes)}"
            self._tick_fallback()
            self.toastRequested.emit("临时回退已启用", "校园白名单暂时改走手机热点；到期自动恢复")
        except Exception as exc:
            self._last_error = str(exc)
            self.toastRequested.emit("无法启用回退", str(exc))
        self.stateChanged.emit()

    @Slot()
    def stopFallback(self) -> None:  # noqa: N802
        try:
            result = self._controller.stop_fallback("user")
            if not bool(_value(result, "success", True)):
                raise RuntimeError(str(_value(result, "reason", "停止回退失败")))
            self._fallback_active = False
            self._fallback_deadline = None
            self._fallback_bytes = None
            self._fallback_text = "未启用"
            self.toastRequested.emit("已恢复校园直连", "白名单流量不再使用手机热点")
        except Exception as exc:
            self._last_error = str(exc)
            self.toastRequested.emit("停止失败", str(exc))
        self.stateChanged.emit()

    def _tick_fallback(self) -> None:
        if not self._fallback_active:
            return
        if self._fallback_deadline is not None:
            remaining = int((self._fallback_deadline - datetime.now(UTC)).total_seconds())
            if remaining <= 0:
                self.stopFallback()
                return
            minutes, seconds = divmod(remaining, 60)
            self._fallback_text = f"剩余 {minutes:02d}:{seconds:02d}"
            self.stateChanged.emit()

    @Slot(str)
    def openCandidate(self, candidate_id: str) -> None:  # noqa: N802
        candidate = self._candidate_model.find("candidateId", candidate_id)
        if candidate:
            self.candidateReviewRequested.emit(candidate)

    @Slot(str, result="QVariantMap")
    def candidateById(self, candidate_id: str) -> dict[str, Any]:  # noqa: N802
        return self._candidate_model.find("candidateId", candidate_id) or {}

    @Slot(str, str)
    def reviewCandidate(self, candidate_id: str, decision: str) -> None:  # noqa: N802
        if decision not in {"add", "ignore24h", "ignore-permanent"}:
            return
        try:
            candidate = self._candidate_model.find("candidateId", candidate_id) or {}
            result = self._controller.review_candidate(candidate_id, decision)
            if not bool(_value(result, "success", True)):
                raise RuntimeError(str(_value(result, "message", "候选处理失败")))
            if self._demo_mode:
                self._candidate_model.remove_where("candidateId", candidate_id)
                history = dict(candidate)
                history.update(
                    {
                        "status": "accepted" if decision == "add" else "ignored",
                        "statusText": (
                            "已加入校园白名单"
                            if decision == "add"
                            else ("已永久忽略" if decision == "ignore-permanent" else "已忽略 24 小时")
                        ),
                        "createdAt": "刚刚",
                        "ignoredUntil": (
                            "永久" if decision == "ignore-permanent" else ("24 小时后" if decision == "ignore24h" else "—")
                        ),
                        "canRestore": decision != "add",
                        "permanent": decision == "ignore-permanent",
                        "ignoreActive": decision != "add",
                    }
                )
                self._alert_history_model.append_item(history)
            else:
                self._load_alert_data()
            if decision == "add":
                self._pending_reload = True
                self.toastRequested.emit("已加入校园白名单", "规则已写入，等待手动重载 Biuuu")
            else:
                self.toastRequested.emit("提醒已忽略", "该候选已从待处理列表移除")
        except Exception as exc:
            self._last_error = str(exc)
            self.toastRequested.emit("处理失败", str(exc))
        self.stateChanged.emit()

    @Slot(str)
    def restoreCandidate(self, candidate_id: str) -> None:  # noqa: N802
        try:
            history = self._alert_history_model.find("candidateId", candidate_id) or {}
            result = self._controller.restore_candidate(candidate_id)
            if not bool(_value(result, "success", False)):
                raise RuntimeError(str(_value(result, "message", "提醒无法恢复")))
            if self._demo_mode:
                self._alert_history_model.remove_where("candidateId", candidate_id)
                self._candidate_model.append_item(history)
            else:
                self._load_alert_data()
            self.toastRequested.emit("提醒已恢复", "该候选已回到待处理列表")
        except Exception as exc:
            self._last_error = str(exc)
            self.toastRequested.emit("恢复失败", str(exc))
        self.stateChanged.emit()

    @Slot(bool)
    def setAutostart(self, enabled: bool) -> None:  # noqa: N802
        self._config.autostart = bool(enabled)
        self.toastRequested.emit("设置已更新", "登录自启将在保存设置后生效")
        self.stateChanged.emit()

    @Slot()
    def saveSettings(self) -> None:  # noqa: N802
        if self._demo_mode:
            self.toastRequested.emit("设置草稿已保存", "受控演示桥接不会修改系统启动项")
            return
        self.applyRules()

    @Slot(int)
    def setRateThresholdMib(self, value: int) -> None:  # noqa: N802
        self._config.usage_rate_threshold_bps = max(1, min(100, int(value))) * 1024**2
        self.stateChanged.emit()

    @Slot(int)
    def setRateDurationSeconds(self, value: int) -> None:  # noqa: N802
        self._config.usage_rate_duration_seconds = max(10, min(600, int(value)))
        self.stateChanged.emit()

    @Slot(int)
    def setDailyThresholdMib(self, value: int) -> None:  # noqa: N802
        self._config.usage_daily_threshold_bytes = max(50, min(10240, int(value))) * 1024**2
        self.stateChanged.emit()

    @Slot()
    def exportCsv(self) -> None:  # noqa: N802
        ledger = getattr(self._controller, "ledger", None)
        if self._demo_mode or ledger is None or not callable(getattr(ledger, "export_csv", None)):
            self.toastRequested.emit("演示模式不导出", "受控演示数据不会生成容易误认的 CSV")
            return
        default_name = str(Path.home() / f"DualFlow-traffic-{datetime.now():%Y%m%d}.csv")
        destination, _selected = QFileDialog.getSaveFileName(
            None,
            "导出 DualFlow 每日流量账本",
            default_name,
            "CSV 文件 (*.csv)",
        )
        if not destination:
            return
        try:
            exported = ledger.export_csv(destination, dataset="day")
            self.toastRequested.emit("CSV 已导出", str(exported))
        except Exception as exc:
            self.toastRequested.emit("导出失败", str(exc))

    @Slot()
    def clearLedger(self) -> None:  # noqa: N802
        ledger = getattr(self._controller, "ledger", None)
        alerts = getattr(self._controller, "alerts", None)
        if self._demo_mode or ledger is None:
            self.toastRequested.emit("未清空", "受控演示模式没有真实账本")
            return
        try:
            ledger.clear()
            if alerts is not None and callable(getattr(alerts, "clear", None)):
                alerts.clear(include_ignores=True)
            self._load_runtime_data()
            self.toastRequested.emit("账本已清空", "会话、聚合、候选和忽略记录已删除")
        except Exception as exc:
            self.toastRequested.emit("清空失败", str(exc))

    @Slot()
    def openClearLedgerDialog(self) -> None:  # noqa: N802
        self.clearLedgerDialogRequested.emit()

    @Slot(str, str)
    def showMessage(self, title: str, message: str) -> None:  # noqa: N802
        self.toastRequested.emit(title, message)

    def _set_busy(self, busy: bool) -> None:
        if self._busy == busy:
            return
        self._busy = busy
        self.busyChanged.emit()

    @Slot(object)
    def _on_runtime_result(self, result: Any) -> None:
        was_online = self._campus_online
        self._campus_online = bool(_value(result, "campus_up", self._campus_online))
        fallback_result = _value(result, "fallback_result")
        changed = was_online != self._campus_online or fallback_result is not None
        if fallback_result is not None:
            self._fallback_active = False
            self._fallback_deadline = None
            self._fallback_bytes = None
            self._fallback_text = "未启用"
        dashboard_refreshed = monotonic() - self._last_dashboard_refresh >= 5.0
        if dashboard_refreshed:
            self._load_runtime_data()
        if was_online and not self._campus_online:
            self.toastRequested.emit("以太网 3 已断开", "白名单保持失败；可在 DualFlow 中显式开启临时回退")
        if changed or dashboard_refreshed:
            self.stateChanged.emit()

    @Slot(str)
    def _on_runtime_error(self, message: str) -> None:
        self._last_error = message

    @Slot()
    def shutdown(self) -> None:
        if self._runtime_monitor is not None:
            self._runtime_monitor.stop()
        close = getattr(self._controller, "close", None)
        if callable(close):
            close()

    def _load_runtime_data(self) -> None:
        ledger = getattr(self._controller, "ledger", None)
        alerts = getattr(self._controller, "alerts", None)
        if ledger is None:
            return
        try:
            self._today_campus_bytes = int(ledger.daily_bytes("total", channel="campus"))
            self._today_hotspot_bytes = int(ledger.daily_bytes("total", channel="proxy")) + int(
                ledger.daily_bytes("total", channel="fallback")
            )
            self._ledger_size_bytes = int(ledger.database_size_bytes())
            self._load_traffic_rankings(ledger)
            self._refresh_traffic_series(ledger)

            if alerts is not None:
                self._load_alert_data()
            self._last_dashboard_refresh = monotonic()
        except Exception:
            return

    def _load_alert_data(self) -> None:
        alerts = getattr(self._controller, "alerts", None)
        if alerts is None or not callable(getattr(alerts, "list_candidates", None)):
            return
        candidates = alerts.list_candidates(status="new")
        self._candidate_model.set_items(self._candidate_rows(candidates))
        if callable(getattr(alerts, "list_history", None)):
            self._alert_history_model.set_items(self._history_rows(alerts.list_history()))
        self.alertsChanged.emit()

    def _load_traffic_rankings(self, ledger: Any) -> None:
        now = datetime.now(ledger.local_timezone)
        if self._traffic_time_range == "today":
            since = now.replace(hour=0, minute=0, second=0, microsecond=0)
        elif self._traffic_time_range == "7d":
            since = (now - timedelta(days=6)).replace(hour=0, minute=0, second=0, microsecond=0)
        else:
            since = (now - timedelta(days=29)).replace(hour=0, minute=0, second=0, microsecond=0)
        channel_specs = {
            "all": (("campus", "校园网"), ("proxy", "手机热点"), ("fallback", "临时回退")),
            "campus": (("campus", "校园网"),),
            "hotspot": (("proxy", "手机热点"),),
            "fallback": (("fallback", "临时回退"),),
        }[self._traffic_route_filter]
        rankings: list[tuple[str, str, Any]] = []
        for channel, route in channel_specs:
            for entity_type in ("process", "domain"):
                for ranking in ledger.top_entities(
                    entity_type,
                    granularity="day",
                    since=since,
                    channel=channel,
                    limit=4,
                ):
                    rankings.append((channel, route, ranking))
        rankings.sort(key=lambda item: int(item[2].total_bytes), reverse=True)
        self._traffic_model.set_items(self._traffic_rows(rankings[:8]))

        today = now.replace(hour=0, minute=0, second=0, microsecond=0)
        overview: list[tuple[str, str, Any]] = []
        for channel, route in (("campus", "校园网"), ("proxy", "手机热点"), ("fallback", "临时回退")):
            for entity_type in ("process", "domain"):
                for ranking in ledger.top_entities(
                    entity_type,
                    granularity="day",
                    since=today,
                    channel=channel,
                    limit=4,
                ):
                    overview.append((channel, route, ranking))
        overview.sort(key=lambda item: int(item[2].total_bytes), reverse=True)
        max_total = max((int(item[2].total_bytes) for item in overview[:4]), default=1)
        self._top_app_model.set_items(
            {
                "name": Path(str(ranking.entity_value)).name or str(ranking.entity_value),
                "subtitle": "校园白名单" if channel == "campus" else ("临时手机回退" if channel == "fallback" else "手机热点代理"),
                "amount": _human_bytes(ranking.total_bytes),
                "route": "campus" if channel == "campus" else "hotspot",
                "ratio": int(ranking.total_bytes) / max_total,
            }
            for channel, _route, ranking in overview[:4]
        )

    @staticmethod
    def _traffic_rows(rankings: Any) -> list[dict[str, Any]]:
        return [
            {
                "name": str(ranking.entity_value),
                "kind": "程序" if ranking.entity_type == "process" else "网站",
                "route": route,
                "download": _human_bytes(ranking.download_bytes),
                "upload": _human_bytes(ranking.upload_bytes),
                "total": _human_bytes(ranking.total_bytes),
                "status": "临时回退" if channel == "fallback" else ("白名单" if channel == "campus" else "代理"),
            }
            for channel, route, ranking in rankings
        ]

    def _refresh_traffic_series(self, ledger: Any) -> None:
        series = TrafficSeriesBuilder(ledger).build(self._traffic_metric, self._traffic_time_range)
        self._traffic_series = series
        self._traffic_bucket_label = series.bucket_label
        self._trend_points = [self._flatten_traffic_point(point) for point in series.points]
        self._update_range_totals()
        self.trafficChartChanged.emit()

    @staticmethod
    def _flatten_traffic_point(point: Any) -> dict[str, Any]:
        return {
            "timestampMs": int(point.bucket.timestamp() * 1000),
            "bucketStartMs": int(point.bucket_start.timestamp() * 1000),
            "bucketEndMs": int(point.bucket_end.timestamp() * 1000),
            "campusUpload": point.campus.upload,
            "campusDownload": point.campus.download,
            "campus": point.campus.total,
            "hotspotUpload": point.hotspot.upload,
            "hotspotDownload": point.hotspot.download,
            "hotspot": point.hotspot.total,
            "fallbackUpload": point.fallback.upload,
            "fallbackDownload": point.fallback.download,
            "fallback": point.fallback.total,
        }

    def _update_range_totals(self) -> None:
        if self._traffic_series is None:
            return
        selected = {
            "all": (
                self._traffic_series.campus_total,
                self._traffic_series.hotspot_total,
                self._traffic_series.fallback_total,
            ),
            "campus": (self._traffic_series.campus_total,),
            "hotspot": (self._traffic_series.hotspot_total,),
            "fallback": (self._traffic_series.fallback_total,),
        }[self._traffic_route_filter]
        self._traffic_range_upload_bytes = int(sum(item.upload for item in selected))
        self._traffic_range_download_bytes = int(sum(item.download for item in selected))

    @staticmethod
    def _candidate_rows(candidates: Any) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for candidate in candidates:
            value = str(candidate.entity_value)
            display = Path(value).name if candidate.entity_type == "process" else value
            rate = f"{_human_bytes(candidate.rate_bps)}/s"
            rows.append(
                {
                    "candidateId": candidate.candidate_id,
                    "name": display or value,
                    "kind": {"process": "程序", "domain": "域名", "ip": "IP-only"}.get(candidate.entity_type, candidate.entity_type),
                    "rate": rate,
                    "daily": _human_bytes(candidate.daily_bytes),
                    "suggestion": candidate.recommended_rule or "",
                    "host": candidate.host,
                    "processPath": candidate.process_path,
                    "severity": "持续或日累计高耗",
                    "createdAt": candidate.created_at.astimezone().strftime("%Y-%m-%d %H:%M"),
                    "updatedAt": (candidate.updated_at or candidate.created_at).astimezone().strftime("%Y-%m-%d %H:%M"),
                }
            )
        return rows

    @staticmethod
    def _history_rows(history_items: Any) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for item in history_items:
            candidate = item.candidate
            value = str(candidate.entity_value)
            display = Path(value).name if candidate.entity_type == "process" else value
            if item.status == "accepted":
                status_text = "已加入校园白名单"
                ignored_until = "—"
            elif item.permanent:
                status_text = "已永久忽略"
                ignored_until = "永久"
            elif item.ignored_until is not None and item.ignore_active:
                local_until = item.ignored_until.astimezone()
                status_text = "忽略 24 小时"
                ignored_until = local_until.strftime("%m-%d %H:%M")
            elif item.status == "ignored":
                status_text = "24 小时忽略已到期"
                ignored_until = "已到期"
            else:
                status_text = "已关闭"
                ignored_until = "—"
            rows.append(
                {
                    "candidateId": candidate.candidate_id,
                    "name": display or value,
                    "kind": {"process": "程序", "domain": "域名", "ip": "IP-only"}.get(
                        candidate.entity_type, candidate.entity_type
                    ),
                    "rate": f"{_human_bytes(candidate.rate_bps)}/s",
                    "daily": _human_bytes(candidate.daily_bytes),
                    "suggestion": candidate.recommended_rule or "",
                    "host": candidate.host,
                    "processPath": candidate.process_path,
                    "severity": "持续或日累计高耗",
                    "status": item.status,
                    "statusText": status_text,
                    "createdAt": candidate.created_at.astimezone().strftime("%Y-%m-%d %H:%M"),
                    "updatedAt": (candidate.updated_at or candidate.created_at).astimezone().strftime("%Y-%m-%d %H:%M"),
                    "ignoredUntil": ignored_until,
                    "canRestore": bool(item.can_restore),
                    "permanent": bool(item.permanent),
                    "ignoreActive": bool(item.ignore_active),
                }
            )
        return rows


__all__ = ["ControllerProtocol", "DemoController", "QmlBridge"]
