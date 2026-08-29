# Third-Party Notices

## Runtime dependencies

### Qt for Python / PySide6 6.11.1

- Project: https://www.qt.io/qt-for-python
- License: LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only
- DualFlow uses the dynamically linked PySide6 distribution included in its onedir package.

### PyYAML 6.0.3

- Project: https://pyyaml.org/
- License: MIT

## Build dependencies

### PyInstaller 6.20.0

- Project: https://pyinstaller.org/
- License: GPL-2.0-or-later with the PyInstaller bootloader exception.

### pytest / pytest-qt

- Used only for development and verification; not required by the installed DualFlow runtime.

## Design and engineering references

The following projects were reviewed for interaction patterns or data-model ideas but are not vendored runtime dependencies:

- Clash Verge Rev: https://github.com/clash-verge-rev/clash-verge-rev
- mihomo-traffic-ledger: https://github.com/severin-ye/mihomo-traffic-ledger (MIT)
- MetaCubeXD: https://github.com/MetaCubeX/metacubexd (MIT)
- Yacd-meta: https://github.com/MetaCubeX/Yacd-meta (reviewed as a design reference only)
- pyside6-fluent-ui: https://github.com/ejacques11/pyside6-fluent-ui (MIT)

No React, Chart.js, Highcharts, WebView, Go service, or source file from these references is included. DualFlow's traffic-series module, SVG icons, and QML chart implementation are original clean rewrites for the existing PySide6 stack.
