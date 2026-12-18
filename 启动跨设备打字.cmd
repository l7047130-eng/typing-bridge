@echo off
setlocal
cd /d "%~dp0"
set "TYPING_PYTHON=python"
if exist ".venv\Scripts\python.exe" (
  set "TYPING_PYTHON=.venv\Scripts\python.exe"
) else (
  where python >nul 2>nul
  if errorlevel 1 (
    echo Python 3.11 or newer is required.
    pause
    exit /b 1
  )
)
"%TYPING_PYTHON%" -c "import nacl, PIL, pystray, qrcode, comtypes" >nul 2>nul
if errorlevel 1 (
  echo Install the app dependencies first:
  echo "%TYPING_PYTHON%" -m pip install -r requirements.txt
  pause
  exit /b 1
)
"%TYPING_PYTHON%" app.py %*
if errorlevel 1 pause
