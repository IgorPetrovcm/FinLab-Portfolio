@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  python -m venv .venv || goto failed
)
".venv\Scripts\python.exe" -c "import streamlit, pdfplumber" 2>nul || (
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto failed
)
".venv\Scripts\python.exe" -m streamlit run app.py --server.address=127.0.0.1 --server.port=8502 --browser.serverAddress=127.0.0.1 --browser.gatherUsageStats=false --server.headless=false
if not errorlevel 1 exit /b 0
:failed
pause
exit /b 1
