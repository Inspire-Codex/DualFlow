from __future__ import annotations

from dualflow.presets import (
    DEFAULT_ENABLED_PRESETS,
    GZU_LIBRARY_JOURNAL_DOMAINS,
    PRESETS,
    WINDOWS_UPDATE_DOMAINS,
    default_enabled_preset_ids,
    detect_presets,
    resolve_preset,
)


def test_required_presets_are_present_with_expected_defaults() -> None:
    required = {
        "bilibili",
        "steam",
        "tencent-games",
        "douyin",
        "wechat",
        "qq",
        "netease-gameviewer",
        "xunlei",
        "baidu-netdisk",
        "windows-update",
    }
    optional = {"iqiyi", "youku", "kuaishou", "douyu", "huya", "mgtv"}

    assert required <= PRESETS.keys()
    assert required <= set(DEFAULT_ENABLED_PRESETS)
    assert optional.isdisjoint(DEFAULT_ENABLED_PRESETS)


def test_gzu_library_journal_preset_uses_navigation_snapshot_and_is_opt_in() -> None:
    preset = resolve_preset("gzu-library-journals")
    assert preset.preset_id == "gzu-library-journals"
    assert preset.domains == GZU_LIBRARY_JOURNAL_DOMAINS
    assert len(preset.domains) == 86
    assert "sciencedirect.com" in preset.domains
    assert "elsevier.com" in preset.domains
    assert PRESETS["gzu-library-journals"].website_only
    assert "gzu-library-journals" not in DEFAULT_ENABLED_PRESETS


def test_machine_verified_install_candidates_are_kept_exactly() -> None:
    assert r"D:\WeGameApps\LOL" in resolve_preset("tencent-games").directories
    assert r"D:\AppWeiXin\Weixin" in resolve_preset("wechat").directories
    thunder = resolve_preset("xunlei")
    assert r"D:\AppXunLei\Thunder" in thunder.directories
    assert (
        r"C:\Program Files (x86)\Common Files\Thunder Network\bho\xl_ext_chrome\xl_ext_chrome.exe"
        in thunder.executables
    )
    assert r"D:\AppBaiDuWangPan\BaiduNetdisk" in resolve_preset("baidu-netdisk").directories


def test_bilibili_uses_specific_local_geosite_not_cn() -> None:
    preset = resolve_preset("bilibili")
    assert preset.geosites == ("bilibili",)
    assert "cn" not in preset.geosites


def test_ui_era_preset_keys_resolve_to_canonical_safe_presets() -> None:
    assert resolve_preset("uu-remote").preset_id == "netease-gameviewer"
    assert resolve_preset("thunder").preset_id == "xunlei"
    assert resolve_preset("mango-tv").preset_id == "mgtv"


def test_windows_update_is_domain_only_and_uses_documented_endpoint_suffixes() -> None:
    preset = resolve_preset("windows-update")
    assert not preset.directories
    assert not preset.executables
    assert set(WINDOWS_UPDATE_DOMAINS) <= set(preset.domains)
    assert "prod.do.dsp.mp.microsoft.com" in preset.domains
    assert "windowsupdate.com" in preset.domains
    assert all("svchost" not in value.casefold() for value in preset.executables)


def test_detection_reports_only_existing_local_candidates() -> None:
    found = {r"D:\APPSteam".casefold(), r"D:\APPSteam\bin\steamservice.exe".casefold()}
    detected = detect_presets(
        ["steam", "tencent-games", "bilibili"],
        path_exists=lambda value: value.casefold() in found,
    )

    steam, games, bilibili = detected
    assert steam.available and steam.default_selected
    assert steam.existing_directories == (r"D:\APPSteam",)
    assert steam.existing_executables == (r"D:\APPSteam\bin\steamservice.exe",)
    assert not games.available and not games.default_selected
    assert bilibili.available and bilibili.default_selected


def test_initial_defaults_select_sites_and_only_detected_apps() -> None:
    selected = default_enabled_preset_ids(path_exists=lambda value: value.casefold() == r"F:\douyin".casefold())
    assert "bilibili" in selected
    assert "windows-update" in selected
    assert "douyin" in selected
    assert "steam" not in selected
