from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .constants import PRODUCT_NAME


class WindowsAdapterError(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class NetworkInterface:
    alias: str
    guid: str
    index: int
    status: str
    admin_status: str
    ipv4_addresses: tuple[str, ...]
    gateway: str
    profile: str

    @property
    def up(self) -> bool:
        return self.status.lower() == "up" and bool(self.ipv4_addresses) and bool(self.gateway)


class WindowsAdapter:
    """Windows-specific observations and per-user startup integration."""

    RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"

    def __init__(self, *, powershell: str | None = None, interface_cache_seconds: float = 5.0) -> None:
        self.powershell = powershell or self._find_powershell()
        self.interface_cache_seconds = max(0.0, float(interface_cache_seconds))
        self._interface_cache: tuple[NetworkInterface, ...] = ()
        self._interface_cache_at = 0.0
        self._interface_lock = threading.RLock()

    @staticmethod
    def _find_powershell() -> str:
        system_root = Path(os.environ.get("SystemRoot", r"C:\Windows"))
        native = system_root / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
        return str(native if native.exists() else "powershell.exe")

    @staticmethod
    def data_root() -> Path:
        local = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
        return local / PRODUCT_NAME

    @staticmethod
    def settings_path() -> Path:
        return WindowsAdapter.data_root() / "settings.json"

    @staticmethod
    def database_path() -> Path:
        return WindowsAdapter.data_root() / "traffic.db"

    @staticmethod
    def backup_root() -> Path:
        return WindowsAdapter.data_root() / "backups"

    def list_interfaces(self, *, force: bool = False) -> list[NetworkInterface]:
        now = time.monotonic()
        with self._interface_lock:
            if (
                not force
                and self._interface_cache
                and now - self._interface_cache_at < self.interface_cache_seconds
            ):
                return list(self._interface_cache)
        script = r"""
$rows = foreach ($adapter in Get-NetAdapter -IncludeHidden -ErrorAction SilentlyContinue) {
  $config = Get-NetIPConfiguration -InterfaceIndex $adapter.ifIndex -ErrorAction SilentlyContinue
  [pscustomobject]@{
    alias = [string]$adapter.Name
    guid = ([string]$adapter.InterfaceGuid).ToUpperInvariant()
    index = [int]$adapter.ifIndex
    status = [string]$adapter.Status
    adminStatus = [string]$adapter.AdminStatus
    ipv4 = @($config.IPv4Address.IPAddress)
    gateway = [string]$config.IPv4DefaultGateway.NextHop
    profile = [string]$config.NetProfile.Name
  }
}
$rows | ConvertTo-Json -Depth 4 -Compress
"""
        value = self._run_powershell_json(script)
        rows = value if isinstance(value, list) else ([value] if value else [])
        result = [
            NetworkInterface(
                alias=str(row.get("alias", "")),
                guid=str(row.get("guid", "")).upper(),
                index=int(row.get("index") or 0),
                status=str(row.get("status", "")),
                admin_status=str(row.get("adminStatus", "")),
                ipv4_addresses=tuple(str(item) for item in row.get("ipv4", []) if item),
                gateway=str(row.get("gateway", "")),
                profile=str(row.get("profile", "")),
            )
            for row in rows
        ]
        with self._interface_lock:
            self._interface_cache = tuple(result)
            self._interface_cache_at = time.monotonic()
        return result

    def find_interface(self, guid: str) -> NetworkInterface | None:
        normalized = guid.strip().upper()
        return next((item for item in self.list_interfaces() if item.guid == normalized), None)

    def set_autostart(self, enabled: bool, executable: Path, arguments: tuple[str, ...] = ()) -> None:
        if os.name != "nt":
            raise WindowsAdapterError("Autostart registration is supported only on Windows.")
        import winreg

        command = subprocess.list2cmdline((str(executable), *arguments))
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, self.RUN_KEY) as key:
            if enabled:
                winreg.SetValueEx(key, PRODUCT_NAME, 0, winreg.REG_SZ, command)
            else:
                try:
                    winreg.DeleteValue(key, PRODUCT_NAME)
                except FileNotFoundError:
                    pass

    def get_autostart(self) -> str | None:
        if os.name != "nt":
            return None
        import winreg

        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, self.RUN_KEY) as key:
                return str(winreg.QueryValueEx(key, PRODUCT_NAME)[0])
        except FileNotFoundError:
            return None

    def default_start_command(self) -> tuple[Path, tuple[str, ...]]:
        if getattr(sys, "frozen", False):
            return Path(sys.executable), ("--tray",)
        return Path(sys.executable), ("-m", "dualflow", "--tray")

    def _run_powershell_json(self, script: str) -> Any:
        script = (
            "[Console]::OutputEncoding = [Text.Encoding]::UTF8; "
            "$OutputEncoding = [Text.Encoding]::UTF8; "
            + script
        )
        result = subprocess.run(
            [self.powershell, "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", script],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
            check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if result.returncode:
            raise WindowsAdapterError(result.stderr.strip() or "PowerShell interface query failed.")
        text = result.stdout.strip()
        if not text:
            return None
        try:
            return json.loads(text)
        except json.JSONDecodeError as exc:
            raise WindowsAdapterError(f"PowerShell returned invalid JSON: {text[:200]}") from exc
