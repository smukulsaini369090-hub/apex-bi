@echo off
setlocal EnableExtensions
title APEX BI - Local Analytics Platform

set "REPO_ROOT=%~dp0"
set "PS_EXE=%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe"

if not exist "%PS_EXE%" (
    echo [APEX BI] ERROR: Windows PowerShell executable was not found at:
    echo   %PS_EXE%
    pause
    exit /b 1
)

where uv >nul 2>&1
if errorlevel 1 (
    echo [APEX BI] Missing required tool: uv ^(Python environment manager^)
    echo Download and install from: https://docs.astral.sh/uv/
    pause
    exit /b 1
)

where node >nul 2>&1
if errorlevel 1 (
    echo [APEX BI] Missing required tool: Node.js ^(v20+^)
    echo Download and install from: https://nodejs.org/
    pause
    exit /b 1
)

cd /d "%REPO_ROOT%"

if not exist "apps\api\.venv" (
    echo [APEX BI] First-time setup: installing Python backend dependencies...
    uv sync --directory "apps\api"
    if errorlevel 1 (
        echo [APEX BI] ERROR: uv sync failed.
        pause
        exit /b 1
    )
)

if not exist "node_modules" (
    echo [APEX BI] First-time setup: installing frontend dependencies...
    call npm install
    if errorlevel 1 (
        echo [APEX BI] ERROR: npm install failed.
        pause
        exit /b 1
    )
)

echo [APEX BI] Starting servers and waiting for http://localhost:3000 ...
start "" /b "%PS_EXE%" -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -Command "for ($i = 0; $i -lt 90; $i++) { try { $r = Invoke-WebRequest -Uri 'http://localhost:3000' -UseBasicParsing -TimeoutSec 2; if ($r.StatusCode -eq 200) { Start-Process 'http://localhost:3000'; break } } catch {} Start-Sleep -Milliseconds 500 }"

"%PS_EXE%" -NoProfile -ExecutionPolicy Bypass -File "%REPO_ROOT%scripts\dev.ps1" -SkipInstall
if errorlevel 1 (
    echo [APEX BI] Server exited with an error.
    pause
    exit /b 1
)
endlocal
