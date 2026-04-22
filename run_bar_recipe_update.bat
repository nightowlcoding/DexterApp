@echo off
setlocal
cd /d "%~dp0"

set "PYTHON_EXE=%~dp0venv\Scripts\python.exe"

if not exist "%PYTHON_EXE%" (
  echo Shared venv not found at "%PYTHON_EXE%"
  echo Run run_billaverage.ps1 or create venv with: py -3 -m venv venv
  pause >nul
  exit /b 1
)

"%PYTHON_EXE%" update_bar_recipe_outputs.py

if %errorlevel% neq 0 (
  echo.
  echo Update failed. Press any key to close.
  pause >nul
  exit /b %errorlevel%
)

echo.
echo Update complete. Press any key to close.
pause >nul
