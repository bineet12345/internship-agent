@echo off
setlocal
cd /d "%~dp0"
echo Setting up the internship agent. This takes a few minutes the first time.
set "PY="
py -3 -c "import sys;sys.exit(sys.version_info<(3,11))" >nul 2>&1 && set "PY=py -3"
if not defined PY python -c "import sys;sys.exit(sys.version_info<(3,11))" >nul 2>&1 && set "PY=python"
if not defined PY if exist "%USERPROFILE%\anaconda3\python.exe" "%USERPROFILE%\anaconda3\python.exe" -c "import sys;sys.exit(sys.version_info<(3,11))" >nul 2>&1 && set PY="%USERPROFILE%\anaconda3\python.exe"
if not defined PY (
  echo Python 3.11 or newer was not found. Install it from https://www.python.org/downloads/ and tick "Add python.exe to PATH", then run setup again.
  pause
  exit /b 1
)
if not exist backend\.venv\Scripts\python.exe %PY% -m venv backend\.venv || goto failed
backend\.venv\Scripts\python.exe -m pip install --disable-pip-version-check -r backend\requirements.txt || goto failed
backend\.venv\Scripts\python.exe -m playwright install chromium || goto failed
if not exist backend\.env copy backend\.env.example backend\.env >nul
echo.
echo Setup finished. Run start.bat to open the app.
pause
exit /b 0
:failed
echo.
echo Setup stopped because of the error above. Check your internet connection and run setup.bat again.
pause
exit /b 1
