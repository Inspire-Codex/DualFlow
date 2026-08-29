from __future__ import annotations

from importlib.metadata import PackageNotFoundError, version
from pathlib import Path


def get_version() -> str:
    try:
        return version("dualflow")
    except PackageNotFoundError:
        authority = Path(__file__).resolve().parent.parent / "VERSION"
        return authority.read_text(encoding="utf-8-sig").strip() if authority.exists() else "0.0.0"

