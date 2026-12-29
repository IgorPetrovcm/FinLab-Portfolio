@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  python -m venv .venv || goto failed
)
".venv\Scripts\python.exe" -m pip install -r requirements.txt -r requirements-search.txt || goto failed
".venv\Scripts\python.exe" -m tools.setup_search || goto failed
call demo.cmd
exit /b %errorlevel%
:failed
pause
exit /b 1
