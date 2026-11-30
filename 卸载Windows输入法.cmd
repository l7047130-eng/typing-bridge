@echo off
setlocal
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
if exist "%SystemRoot%\SysWOW64\regsvr32.exe" (
  if exist "%LOCATION%\x64\TypingBridgeIME.dll" (
    "%REGISTRY_TOOL%" /u /s "%LOCATION%\x64\TypingBridgeIME.dll"
    if errorlevel 1 goto failed
  )
  if exist "%LOCATION%\x86\TypingBridgeIME.dll" (
    "%SystemRoot%\SysWOW64\regsvr32.exe" /u /s "%LOCATION%\x86\TypingBridgeIME.dll"
    if errorlevel 1 goto failed
  )
) else (
  if exist "%LOCATION%\x86\TypingBridgeIME.dll" (
    "%REGISTRY_TOOL%" /u /s "%LOCATION%\x86\TypingBridgeIME.dll"
    if errorlevel 1 goto failed
  )
)
echo Input method unregistered. Sign out and back in if the profile is still shown.
pause
exit /b 0

:failed
echo The input method could not be unregistered completely.
pause
exit /b 1
