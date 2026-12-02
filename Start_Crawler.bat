@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  call Setup.bat
  if errorlevel 1 exit /b 1
)
".venv\Scripts\python.exe" -X utf8 run.py
pause
