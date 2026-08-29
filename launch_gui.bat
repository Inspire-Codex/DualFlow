@echo off
setlocal
cd /d "%~dp0"

if exist ".venv\Scripts\pythonw.exe" (
    start "DualFlow" ".venv\Scripts\pythonw.exe" -m dualflow --tray
    exit /b 0
)

where pythonw.exe >nul 2>nul
if errorlevel 1 (
    echo Python was not found. Run build_windows.bat first.
    pause
    exit /b 1
)

start "DualFlow" pythonw.exe -m dualflow --tray

