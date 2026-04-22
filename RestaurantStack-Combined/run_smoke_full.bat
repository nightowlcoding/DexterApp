@echo off
setlocal
set "PREFERRED_PY=c:\Users\arnol\OneDrive\Desktop\AIO-Python\Restaurant Management\Inventory Control 3\venv\Scripts\python.exe"
set "PYTHON_CMD=python"

if exist "%PREFERRED_PY%" set "PYTHON_CMD=%PREFERRED_PY%"

echo Running full smoke test...
"%PYTHON_CMD%" -X utf8 "%~dp0_smoke_full.py"
exit /b %errorlevel%
