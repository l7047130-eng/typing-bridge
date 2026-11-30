@echo off
setlocal
cd /d "%~dp0"
set "BASE=%ProgramFiles%"
set "REGISTRY_TOOL=%SystemRoot%\System32\regsvr32.exe"
if defined ProgramW6432 set "BASE=%ProgramW6432%"
if exist "%SystemRoot%\Sysnative\regsvr32.exe" set "REGISTRY_TOOL=%SystemRoot%\Sysnative\regsvr32.exe"
set "LOCATION=%BASE%\TypingBridge\IME-1"
powershell.exe -NoProfile -Command "$p = [Security.Principal.WindowsPrincipal]::new([Security.Principal.WindowsIdentity]::GetCurrent()); if (-not $p.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) { exit 1 }"
if errorlevel 1 (
  echo Right-click this file and choose Run as administrator.
  pause
  exit /b 1
)
if /i "%PROCESSOR_ARCHITECTURE%"=="ARM64" goto unsupported
if /i "%PROCESSOR_ARCHITEW6432%"=="ARM64" goto unsupported
set "ARCH=x86"
if exist "%SystemRoot%\SysWOW64\regsvr32.exe" set "ARCH=x64"
if not exist "native\bin\%ARCH%\TypingBridgeIME.dll" goto missing
if "%ARCH%"=="x64" if not exist "native\bin\x86\TypingBridgeIME.dll" goto missing
if not exist "%LOCATION%" mkdir "%LOCATION%"
if not exist "%LOCATION%" goto failed
call :stage %ARCH%
if errorlevel 1 goto failed
if "%ARCH%"=="x64" (
  call :stage x86
  if errorlevel 1 goto failed
  "%SystemRoot%\SysWOW64\regsvr32.exe" /s "%LOCATION%\x86\TypingBridgeIME.dll"
  if errorlevel 1 goto failed
)
"%REGISTRY_TOOL%" /s "%LOCATION%\%ARCH%\TypingBridgeIME.dll"
if errorlevel 1 goto failed
echo Installed. Select the new Simplified Chinese typing profile with Win+Space.
echo If it is missing, sign out and back in, or check language settings.
pause
exit /b 0

:stage
if not exist "%LOCATION%\%~1" mkdir "%LOCATION%\%~1"
if exist "%LOCATION%\%~1\TypingBridgeIME.dll" (
  fc /b "native\bin\%~1\TypingBridgeIME.dll" "%LOCATION%\%~1\TypingBridgeIME.dll" >nul
  if not errorlevel 1 exit /b 0
)
copy /y "native\bin\%~1\TypingBridgeIME.dll" "%LOCATION%\%~1\TypingBridgeIME.dll" >nul
exit /b %errorlevel%

:missing
echo Build the native input method first with native\build-ime.cmd x64 and x86.
pause
exit /b 1

:unsupported
echo This release supports native x64 and x86 Windows.
pause
exit /b 1

:failed
echo Installation could not finish. Switch away from the old input method and sign out if an older DLL is loaded.
echo Run this installer again to finish any incomplete registration.
pause
exit /b 1
