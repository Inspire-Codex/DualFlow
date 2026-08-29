from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable

from .config import (
    ConfigError,
    normalize_directories,
    normalize_domains,
    normalize_executables,
)


@dataclass(frozen=True, slots=True)
class Preset:
    preset_id: str
    display_name: str
    default_enabled: bool
    directories: tuple[str, ...] = ()
    executables: tuple[str, ...] = ()
    domains: tuple[str, ...] = ()
    geosites: tuple[str, ...] = ()
    website_only: bool = False
    note: str = ""


@dataclass(frozen=True, slots=True)
class DetectedPreset:
    preset: Preset
    existing_directories: tuple[str, ...]
    existing_executables: tuple[str, ...]
    available: bool
    default_selected: bool


@dataclass(frozen=True, slots=True)
class ResolvedPreset:
    preset_id: str
    directories: tuple[str, ...]
    executables: tuple[str, ...]
    domains: tuple[str, ...]
    geosites: tuple[str, ...]


# The Windows Update entries are the explicit host suffixes Microsoft documents
# for Windows Update and Delivery Optimization. They intentionally do not match
# svchost.exe because that process hosts many unrelated services.
WINDOWS_UPDATE_DOMAINS = (
    "definitionupdates.microsoft.com",
    "prod.do.dsp.mp.microsoft.com",
    "do.dsp.mp.microsoft.com",
    "dl.delivery.mp.microsoft.com",
    "delivery.mp.microsoft.com",
    "windowsupdate.com",
    "update.microsoft.com",
    "adl.windows.com",
    "tsfe.trafficshaping.dsp.mp.microsoft.com",
    "api.cdp.microsoft.com",
)


_PRESET_LIST = (
    Preset(
        "bilibili",
        "哔哩哔哩",
        True,
        geosites=("bilibili",),
        website_only=True,
        note="使用本机 geosite.dat 的 bilibili 分类（含其维护的相关站点）。",
    ),
    Preset(
        "steam",
        "Steam",
        True,
        directories=(r"D:\APPSteam", r"F:\SteamLibrary", r"G:\SteamLibrary"),
        executables=(
            r"C:\Program Files (x86)\Common Files\Steam\steamservice.exe",
            r"D:\APPSteam\bin\steamservice.exe",
        ),
        domains=("steampowered.com", "steamcontent.com", "steamstatic.com", "steamserver.net"),
    ),
    Preset(
        "tencent-games",
        "腾讯游戏 / WeGame",
        True,
        directories=(
            r"D:\Delta Force",
            r"D:\Program Files\WeGame",
            r"C:\Program Files\AntiCheatExpert",
            r"C:\Program Files (x86)\AntiCheatExpert",
            r"C:\Program Files\Riot Games",
            r"D:\Riot Games",
            r"D:\League of Legends",
            r"D:\英雄联盟",
            r"D:\Program Files\WeGameApps",
            r"D:\Program Files\腾讯游戏\英雄联盟",
            r"D:\WeGameApps\LOL",
        ),
    ),
    Preset(
        "douyin",
        "抖音",
        True,
        directories=(r"F:\douyin", r"%LOCALAPPDATA%\Douyin"),
        domains=("douyin.com", "douyinvod.com", "douyinpic.com"),
    ),
    Preset(
        "wechat",
        "微信",
        True,
        directories=(
            r"%APPDATA%\Tencent\xwechat",
            r"%LOCALAPPDATA%\Tencent\WeChat",
            r"C:\Program Files\Tencent\WeChat",
            r"C:\Program Files (x86)\Tencent\WeChat",
            r"D:\AppWeiXin\Weixin",
        ),
    ),
    Preset(
        "qq",
        "QQ",
        True,
        directories=(
            r"D:\AppQQ",
            r"%LOCALAPPDATA%\Programs\Tencent\QQ",
            r"C:\Program Files\Tencent\QQNT",
            r"C:\Program Files (x86)\Tencent\QQ",
        ),
    ),
    Preset(
        "netease-gameviewer",
        "网易 UU 远程",
        True,
        directories=(r"C:\Program Files\Netease\GameViewer", r"C:\Program Files (x86)\Netease\GameViewer"),
    ),
    Preset(
        "xunlei",
        "迅雷",
        True,
        directories=(
            r"C:\Program Files\Thunder Network",
            r"C:\Program Files (x86)\Thunder Network",
            r"%LOCALAPPDATA%\Thunder Network",
            r"%APPDATA%\Thunder Network",
            r"D:\Thunder",
            r"D:\Program Files\Thunder Network",
            r"D:\AppXunLei\Thunder",
        ),
        executables=(r"C:\Program Files (x86)\Common Files\Thunder Network\bho\xl_ext_chrome\xl_ext_chrome.exe",),
    ),
    Preset(
        "baidu-netdisk",
        "百度网盘",
        True,
        directories=(
            r"C:\Program Files\BaiduNetdisk",
            r"C:\Program Files\Baidu\BaiduNetdisk",
            r"C:\Program Files (x86)\Baidu\BaiduNetdisk",
            r"%LOCALAPPDATA%\Baidu\BaiduNetdisk",
            r"%APPDATA%\Baidu\BaiduNetdisk",
            r"D:\BaiduNetdisk",
            r"D:\Program Files\BaiduNetdisk",
            r"D:\AppBaiDuWangPan\BaiduNetdisk",
        ),
        domains=("pan.baidu.com", "baidupcs.com"),
    ),
    Preset(
        "windows-update",
        "Windows Update / 传递优化",
        True,
        domains=WINDOWS_UPDATE_DOMAINS,
        website_only=True,
        note="只按 Microsoft 官方更新端点匹配，不按 svchost.exe 匹配。",
    ),
    Preset("iqiyi", "爱奇艺", False, domains=("iqiyi.com", "qiyi.com"), website_only=True),
    Preset("youku", "优酷", False, domains=("youku.com",), website_only=True),
    Preset("kuaishou", "快手", False, domains=("kuaishou.com", "kwaicdn.com"), website_only=True),
    Preset("douyu", "斗鱼", False, domains=("douyu.com", "douyucdn.cn"), website_only=True),
    Preset("huya", "虎牙", False, domains=("huya.com", "huyacdn.com"), website_only=True),
    Preset("mgtv", "芒果 TV", False, domains=("mgtv.com",), website_only=True),
)

PRESETS: dict[str, Preset] = {preset.preset_id: preset for preset in _PRESET_LIST}
DEFAULT_ENABLED_PRESETS = tuple(preset.preset_id for preset in _PRESET_LIST if preset.default_enabled)
PRESET_ALIASES = {
    # QML/display-era keys retained so a draft created before the Python core was
    # wired cannot turn into an unknown or, worse, a silently ignored rule.
    "uu-remote": "netease-gameviewer",
    "thunder": "xunlei",
    "mango-tv": "mgtv",
}


def get_preset(preset_id: str) -> Preset:
    try:
        key = preset_id.casefold()
        return PRESETS[PRESET_ALIASES.get(key, key)]
    except (KeyError, AttributeError) as exc:
        raise ConfigError(f"unknown preset: {preset_id}") from exc


def _path_exists(path: str) -> bool:
    return Path(os.path.expandvars(path)).exists()


def detect_presets(
    preset_ids: Iterable[str] | None = None,
    *,
    path_exists: Callable[[str], bool] | None = None,
    biuuu_executable: str | os.PathLike[str] | None = None,
    tool_root: str | os.PathLike[str] | None = None,
) -> tuple[DetectedPreset, ...]:
    """Report which declared installation candidates exist on this machine.

    Website presets remain available even when no local application directory is
    installed. `path_exists` is injectable so detection is deterministic in tests.
    """

    exists = path_exists or _path_exists
    ids = tuple(PRESETS) if preset_ids is None else tuple(preset_ids)
    detected: list[DetectedPreset] = []
    for preset_id in ids:
        preset = get_preset(preset_id)
        resolved = resolve_preset(
            preset.preset_id,
            biuuu_executable=biuuu_executable,
            tool_root=tool_root,
        )
        directories = tuple(path for path in resolved.directories if exists(path))
        executables = tuple(path for path in resolved.executables if exists(path))
        available = preset.website_only or bool(directories or executables)
        detected.append(
            DetectedPreset(
                preset=preset,
                existing_directories=directories,
                existing_executables=executables,
                available=available,
                default_selected=preset.default_enabled and available,
            )
        )
    return tuple(detected)


def default_enabled_preset_ids(
    *,
    path_exists: Callable[[str], bool] | None = None,
    biuuu_executable: str | os.PathLike[str] | None = None,
    tool_root: str | os.PathLike[str] | None = None,
) -> list[str]:
    return [
        item.preset.preset_id
        for item in detect_presets(
            path_exists=path_exists,
            biuuu_executable=biuuu_executable,
            tool_root=tool_root,
        )
        if item.default_selected
    ]


def resolve_preset(
    preset_id: str,
    *,
    biuuu_executable: str | os.PathLike[str] | None = None,
    tool_root: str | os.PathLike[str] | None = None,
) -> ResolvedPreset:
    """Normalize all declared candidates, including currently missing installs.

    Keeping safe missing paths in a rule means a later app update or reinstall is
    still covered without turning a broad process-name or CDN rule on.
    """

    preset = get_preset(preset_id)
    executable = biuuu_executable or r"D:\biuuu\Biuuu.exe"
    directories = normalize_directories(
        preset.directories,
        biuuu_executable=executable,
        tool_root=tool_root,
        allow_missing=True,
    )
    executables = normalize_executables(
        preset.executables,
        biuuu_executable=executable,
        tool_root=tool_root,
        allow_missing=True,
    )
    domains = normalize_domains(preset.domains)
    geosites: list[str] = []
    for geosite in preset.geosites:
        normalized = geosite.strip().casefold()
        if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{1,63}", normalized):
            raise ConfigError(f"invalid geosite tag in preset {preset_id}: {geosite}")
        if normalized in {"cn", "geolocation-cn", "private"}:
            raise ConfigError(f"broad geosite tag is forbidden: {normalized}")
        if normalized not in geosites:
            geosites.append(normalized)
    return ResolvedPreset(
        preset_id=preset.preset_id,
        directories=tuple(directories),
        executables=tuple(executables),
        domains=tuple(domains),
        geosites=tuple(sorted(geosites)),
    )


__all__ = [
    "DEFAULT_ENABLED_PRESETS",
    "PRESETS",
    "PRESET_ALIASES",
    "WINDOWS_UPDATE_DOMAINS",
    "DetectedPreset",
    "Preset",
    "ResolvedPreset",
    "default_enabled_preset_ids",
    "detect_presets",
    "get_preset",
    "resolve_preset",
]
