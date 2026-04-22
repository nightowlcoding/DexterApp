@echo off
REM Manager App Launcher
REM This script uses the shared AIO-Python\venv and starts the Manager App

echo =========================================
echo   Manager App - Starting...
echo =========================================
echo.

cd /d "%~dp0"
for %%I in ("%~dp0..\..") do set "ROOT_DIR=%%~fI"
set "PYTHON_EXE=%ROOT_DIR%\venv\Scripts\python.exe"

if not exist "%PYTHON_EXE%" (
    echo Shared venv not found. Creating at "%ROOT_DIR%\venv"...
    py -3 -m venv "%ROOT_DIR%\venv" >nul 2>&1
    if errorlevel 1 (
        python -m venv "%ROOT_DIR%\venv" >nul 2>&1
    )
)

if not exist "%PYTHON_EXE%" (
    echo ERROR: Could not find or create shared venv at "%ROOT_DIR%\venv".
    pause
    exit /b 1
)

"%PYTHON_EXE%" -m pip install --upgrade pip >nul
if exist "%ROOT_DIR%\requirements.txt" (
    "%PYTHON_EXE%" -m pip install -r "%ROOT_DIR%\requirements.txt"
)

REM Start the application
echo Starting Flask server...
echo.
echo Once started, open your browser to: http://127.0.0.1:8000
echo.
echo Press Ctrl+C to stop the server
echo.
"%PYTHON_EXE%" manager_app.py

REM Keep window open if there's an error
if errorlevel 1 (
    echo.
    echo ERROR: Application failed to start!
    echo Check the error messages above.
    echo.
    pause
)
