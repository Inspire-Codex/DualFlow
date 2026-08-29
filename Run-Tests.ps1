[CmdletBinding()]
param([switch]$SkipUi)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$python = Join-Path $root '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    throw '项目虚拟环境不存在，请先运行 build_windows.bat。'
}

Push-Location $root
try {
    if ($SkipUi) {
        & $python -m pytest tests_py -q --ignore=tests_py/test_ui_contract.py
    }
    else {
        $env:QT_QPA_PLATFORM = 'offscreen'
        & $python -m pytest tests_py -q
    }
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}
finally {
    Pop-Location
}

