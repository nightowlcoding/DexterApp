@echo off
REM Product Mix Database - Web Application Startup Script (Windows)

setlocal enabledelayedexpansion

echo.
echo ==========================================
echo Product Mix Database Web Application
echo ==========================================
echo.

REM Check if Python is installed
python --version >nul 2>&1
if errorlevel 1 (
    echo Error: Python is not installed or not in PATH
    exit /b 1
)

REM Check if dependencies are installed
echo [*] Checking dependencies...
python -c "import flask" >nul 2>&1
if errorlevel 1 (
    echo [!] Flask not installed. Installing dependencies...
    pip install flask pandas openpyxl
)

REM Get the directory where this script is located
set "SCRIPT_DIR=%~dp0"
set "WEB_DIR=%SCRIPT_DIR%product_mix_web"

REM Check if web directory exists
if not exist "%WEB_DIR%" (
    echo Error: Web directory not found at %WEB_DIR%
    exit /b 1
)

echo [+] Starting Product Mix Database Web Application...
echo [+] Navigate to: http://localhost:5000
echo.
echo Press Ctrl+C to stop the server
echo.

REM Run the Flask app
cd "%WEB_DIR%"
python app.py

pause
