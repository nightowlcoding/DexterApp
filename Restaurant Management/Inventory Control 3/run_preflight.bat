@echo off
setlocal
cd /d "%~dp0"

set "NO_PAUSE="
if /I "%~1"=="--no-pause" set "NO_PAUSE=1"

for %%I in ("%~dp0..\..") do set "ROOT_DIR=%%~fI"
set "PYTHON_EXE=%ROOT_DIR%\venv\Scripts\python.exe"

if not exist "%PYTHON_EXE%" (
    echo Shared virtual environment not found at "%PYTHON_EXE%"
    echo Run start.bat first, or create the shared venv in the workspace root.
    if not defined NO_PAUSE pause
    exit /b 1
)

echo Running preflight checks for Inventory Control 3...
echo.
echo [1/2] Compile check
"%PYTHON_EXE%" -m py_compile "%~dp0app.py" "%~dp0test_app.py"
if errorlevel 1 (
    echo.
    echo Compile check failed.
    if not defined NO_PAUSE pause
    exit /b 1
)

echo.
echo [2/2] Workflow smoke test
"%PYTHON_EXE%" "%~dp0test_app.py"
if errorlevel 1 (
    echo.
    echo Smoke test failed.
    if not defined NO_PAUSE pause
    exit /b 1
)

echo.
echo Preflight passed.
if not defined NO_PAUSE pause