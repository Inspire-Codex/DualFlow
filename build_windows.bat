@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    python -m venv .venv --system-site-packages
    if errorlevel 1 exit /b 1
)

".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements.txt
if errorlevel 1 exit /b 1

".venv\Scripts\python.exe" -m pytest tests_py -q
if errorlevel 1 exit /b 1

".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean packaging\DualFlow.spec
if errorlevel 1 exit /b 1

set "QT_QPA_PLATFORM=offscreen"
start /wait "" "dist\DualFlow\DualFlow.exe" --smoke-test
if errorlevel 1 exit /b 1
set "QT_QPA_PLATFORM="

echo.
echo DualFlow onedir package: %CD%\dist\DualFlow\DualFlow.exe
