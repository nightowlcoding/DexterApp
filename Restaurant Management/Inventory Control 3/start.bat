@echo off
REM Inventory Control 3 startup script for Windows.
REM Prepares the shared workspace environment, then launches the splash-screen startup flow.

cd /d "%~dp0"

echo Starting Inventory Control System...
echo.

for %%I in ("%~dp0..\..") do set "ROOT_DIR=%%~fI"
set "PYTHON_EXE=%ROOT_DIR%\venv\Scripts\python.exe"
set "PYTHONW_EXE=%ROOT_DIR%\venv\Scripts\pythonw.exe"
set "LAUNCHER_FILE=%~dp0inventory_control3_launcher.py"

if not exist "%PYTHON_EXE%" (
    echo Creating shared virtual environment at "%ROOT_DIR%\venv"...
    py -3 -m venv "%ROOT_DIR%\venv" >nul 2>&1
    if errorlevel 1 (
        python -m venv "%ROOT_DIR%\venv" >nul 2>&1
        if errorlevel 1 (
            echo Python 3 is not installed or not found in PATH.
            echo Install Python 3.11+ and run this script again.
            pause
            exit /b 1
        )
    )
)

if not exist "%PYTHON_EXE%" (
    echo Failed to prepare shared Python environment.
    pause
    exit /b 1
)

echo Using Python: %PYTHON_EXE%
echo Checking dependencies...
"%PYTHON_EXE%" -m pip install --upgrade pip >nul

if exist "requirements.txt" (
    "%PYTHON_EXE%" -m pip install -r requirements.txt
    if errorlevel 1 (
        echo Failed to install dependencies from requirements.txt
        pause
        exit /b 1
    )
) else (
    "%PYTHON_EXE%" -m pip install Flask pandas openpyxl numpy scikit-learn pillow
    if errorlevel 1 (
        echo Failed to install default dependencies.
        pause
        exit /b 1
    )
)

REM Check if CSV file exists
if not exist "Update - Sept 13th.csv" (
    echo Warning: Product CSV file not found!
    echo Please add 'Update - Sept 13th.csv' to this folder
    echo.
)

REM Launch the splash-screen startup flow
echo All dependencies ready
if not exist "%LAUNCHER_FILE%" (
    echo Launcher file not found: %LAUNCHER_FILE%
    pause
    exit /b 1
)

echo Starting splash launcher...
echo.

if exist "%PYTHONW_EXE%" (
    "%PYTHONW_EXE%" "%LAUNCHER_FILE%"
) else (
    "%PYTHON_EXE%" "%LAUNCHER_FILE%"
)

if errorlevel 1 (
    echo Failed to launch Inventory Control 3.
    pause
    exit /b 1
)

exit /b 0
