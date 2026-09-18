@echo off
setlocal
cd /d "%~dp0"
set "PYTHONPATH=%~dp0src"
if not exist "%~dp0.venv\Scripts\pythonw.exe" (
  echo [MASTERS] Project Python environment was not found.
  echo Expected: %~dp0.venv\Scripts\pythonw.exe
  pause
  exit /b 1
)
start "MASTERS" "%~dp0.venv\Scripts\pythonw.exe" "%~dp0scripts\run_gui.py"
endlocal
