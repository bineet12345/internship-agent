@echo off
cd /d "%~dp0backend"
if not exist .venv\Scripts\python.exe (
  echo Run setup.bat first.
  pause
  exit /b 1
)
echo Internship agent: http://localhost:8787
echo Keep this window open. Searches and reminders run while it is open. Close it to stop the app.
start "" /min cmd /c "timeout /t 4 >nul & start http://localhost:8787"
.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8787 --log-level warning
pause
