@echo off
setlocal
cd /d "%~dp0"
set "ARCH=%~1"
if not defined ARCH set "ARCH=x64"
if /i not "%ARCH%"=="x64" if /i not "%ARCH%"=="x86" exit /b 2
set "FINDER=%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe"
if not exist "%FINDER%" (
  echo Visual Studio C++ Build Tools are required.
  exit /b 1
)
for /f "usebackq delims=" %%i in (`"%FINDER%" -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath`) do set "VS=%%i"
if not defined VS (
  echo Install the Desktop development with C++ workload.
  exit /b 1
)
call "%VS%\VC\Auxiliary\Build\vcvarsall.bat" %ARCH%
if errorlevel 1 exit /b 1
if not exist "bin\%ARCH%" mkdir "bin\%ARCH%"
cl /nologo /utf-8 /std:c++20 /EHsc /W4 /O2 /MT /LD /DUNICODE /D_UNICODE /Fo"bin\%ARCH%\typing_ime.obj" typing_ime.cpp /link /DEF:typing_ime.def /OUT:"bin\%ARCH%\TypingBridgeIME.dll" /IMPLIB:"bin\%ARCH%\TypingBridgeIME.lib" /DYNAMICBASE /NXCOMPAT ole32.lib oleaut32.lib user32.lib advapi32.lib uuid.lib
if errorlevel 1 exit /b 1
if /i not "%~2"=="smoke" exit /b 0
cl /nologo /utf-8 /std:c++20 /EHsc /W4 /wd4191 /O2 /MT /DUNICODE /D_UNICODE /Fo"bin\%ARCH%\ime_smoke.obj" "..\tests\ime_smoke.cpp" /link /OUT:"bin\%ARCH%\ImeSmoke.exe" ole32.lib user32.lib uuid.lib
if errorlevel 1 exit /b 1
"bin\%ARCH%\ImeSmoke.exe" "%CD%\bin\%ARCH%\TypingBridgeIME.dll"
exit /b %errorlevel%
