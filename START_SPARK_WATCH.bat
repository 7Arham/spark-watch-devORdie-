@echo off
setlocal
cd /d "%~dp0"
echo ============================================
echo   Spark Watch - Local Setup and Launcher
echo ============================================

if not exist ".venv\Scripts\python.exe" (
  echo Creating Python virtual environment...
  python -m venv .venv
  if errorlevel 1 (
    echo ERROR: Python 3.12+ is required on PATH.
    pause
    exit /b 1
  )
)

echo Checking pip...
.venv\Scripts\python.exe -m pip --version >nul 2>&1
if errorlevel 1 (
  .venv\Scripts\python.exe -m ensurepip --upgrade
  if errorlevel 1 goto failed
)
echo Installing dependencies...
.venv\Scripts\python.exe -m pip install -r requirements.txt
if errorlevel 1 goto failed

echo Running schema migration and interactive setup...
.venv\Scripts\python.exe -m scripts.setup
if errorlevel 1 (
  echo Setup failed.
  pause
  exit /b 1
)

echo Starting Spark Watch on http://127.0.0.1:8000 ...
start "" "http://127.0.0.1:8000/login"
.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
endlocal

exit /b 0
:failed
echo Dependency installation failed. Check the error above.
pause
exit /b 1
