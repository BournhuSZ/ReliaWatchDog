@echo off
setlocal
title RDT Reliability Monitor Launcher
cd /d "%~dp0"

set "RDT_UV="
where uv.exe >nul 2>&1
if not errorlevel 1 set "RDT_UV=uv.exe"
if not defined RDT_UV if exist "%USERPROFILE%\.local\bin\uv.exe" set "RDT_UV=%USERPROFILE%\.local\bin\uv.exe"
if not defined RDT_UV if exist "%LOCALAPPDATA%\Programs\Python\Python311\Scripts\uv.exe" set "RDT_UV=%LOCALAPPDATA%\Programs\Python\Python311\Scripts\uv.exe"

if not defined RDT_UV (
    echo Cannot find uv. Install uv, then double-click this file again.
    pause
    exit /b 1
)

echo Starting RDT Reliability Monitor...
echo Keep this window open while the monitor is running.
"%RDT_UV%" run --project "application/rdt_monitor" --extra inference --locked rdt-monitor-qml
if errorlevel 1 (
    echo.
    echo The monitor could not start or closed with an error. See the details above.
    pause
    exit /b 1
)
endlocal
