@echo off
setlocal
cd /d "%~dp0"
title Maestro mining agent

where py >nul 2>nul
if %errorlevel%==0 (
  set PY=py -3
) else (
  set PY=python
)

%PY% --version >nul 2>nul
if errorlevel 1 (
  echo Python was not found. Install Python 3 from https://www.python.org/downloads/
  echo Tick "Add python.exe to PATH", then run install_windows.bat
  pause
  exit /b 1
)

if not exist config.json (
  if exist config.example.json copy /Y config.example.json config.json >nul
)

echo Starting Maestro mining agent...
echo Keep this window open.
echo.
%PY% maestro_mining_agent.py
echo.
echo Agent stopped.
pause
