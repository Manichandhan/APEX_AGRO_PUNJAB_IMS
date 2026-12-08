@echo off
setlocal
title Apex Agro Spares - Warehouse Server
cd /d "%~dp0"
if errorlevel 1 goto :failed

echo ========================================================
echo   APEX AGRO SPARES - INVENTORY MANAGEMENT SYSTEM
echo ========================================================
echo.

set "PY_CMD="
where py >nul 2>&1
if not errorlevel 1 (
    py -3.12 --version >nul 2>&1
    if not errorlevel 1 set "PY_CMD=py -3.12"
)
if not defined PY_CMD (
    where python >nul 2>&1
    if not errorlevel 1 set "PY_CMD=python"
)
if not defined PY_CMD (
    echo [ERROR] Python 3.12 was not found.
    echo Install Python 3.12 from python.org and enable "Add Python to PATH".
    goto :failed
)

if not exist "venv\Scripts\python.exe" (
    echo [1/3] Creating the app's Python environment...
    %PY_CMD% -m venv venv
    if errorlevel 1 goto :failed
)

set "APP_PYTHON=%~dp0venv\Scripts\python.exe"
echo [2/3] Checking app dependencies...
"%APP_PYTHON%" -m pip install -r requirements.txt
if errorlevel 1 goto :failed

echo.
echo [3/3] Starting the server at http://127.0.0.1:8000
echo Keep this window open while using the app.
echo Press Ctrl+C to stop the server.
echo.
start "" cmd /c "timeout /t 3 /nobreak >nul && start http://127.0.0.1:8000"
"%APP_PYTHON%" run.py
set "APP_EXIT=%ERRORLEVEL%"
if not "%APP_EXIT%"=="0" echo [ERROR] The server exited with code %APP_EXIT%.
echo.
pause
exit /b %APP_EXIT%

:failed
echo.
echo [ERROR] App setup or startup failed. Read the message above.
echo You can copy the error text and share it for troubleshooting.
echo.
pause
exit /b 1
