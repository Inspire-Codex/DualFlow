from pathlib import Path

from dualflow.version import get_version


def test_version_matches_authority() -> None:
    expected = (Path(__file__).parents[1] / "VERSION").read_text(encoding="utf-8-sig").strip()
    assert get_version() == expected


def test_pyinstaller_package_includes_version_authority() -> None:
    spec = (Path(__file__).parents[1] / "packaging" / "DualFlow.spec").read_text(encoding="utf-8")

    assert '(str(root / "VERSION"), ".")' in spec
