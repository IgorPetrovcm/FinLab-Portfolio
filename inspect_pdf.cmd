@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  python -m venv .venv || goto failed
)
".venv\Scripts\python.exe" -c "import pdfplumber, tkinter, PIL.ImageTk" 2>nul || (
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto failed
)
start "" ".venv\Scripts\pythonw.exe" -m tools.inspect_pdf
exit /b 0
:failed
echo Could not prepare PDF inspector. Check Python 3.12 and pip.
pause
exit /b 1
