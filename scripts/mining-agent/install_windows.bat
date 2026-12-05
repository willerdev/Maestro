@echo off
setlocal
cd /d "%~dp0"

where py >nul 2>nul
if %errorlevel%==0 (
  set PY=py -3
) else (
  set PY=python
)

echo Installing psutil for Maestro mining agent...
%PY% -m pip install --upgrade pip
%PY% -m pip install psutil

if not exist config.json (
  copy /Y config.example.json config.json >nul
  echo Created config.json - edit api_base and agent_token before running.
)

echo.
echo Start the agent with:
echo   %PY% maestro_mining_agent.py
echo.
pause
