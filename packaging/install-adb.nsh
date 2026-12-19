; The bundled USB server can keep its executable and DLLs mapped after exit.
; PyInstaller resets timestamps on every build, so compare the bytes instead.
!define ADB_DIR "_internal\.tools\adb"
!macro InstallAdbFile Name
  InitPluginsDir
  SetOutPath "$PLUGINSDIR\adb"
  File "${PAYLOAD}\${ADB_DIR}\${Name}"
  SetOutPath "$INSTDIR\${ADB_DIR}"
  StrCpy $1 "$PLUGINSDIR\adb\${Name}"
  StrCpy $2 "$OUTDIR\${Name}"
  ${Do}
    ${If} ${FileExists} "$2"
      nsExec::Exec '"$SYSDIR\fc.exe" /B "$1" "$2"'
      Pop $0
      ${If} $0 == 0
        ${ExitDo}
      ${EndIf}
    ${EndIf}
    System::Call 'kernel32::CopyFileW(w r1, w r2, i 0) i.r0'
    ${If} $0 != 0
      ${ExitDo}
    ${EndIf}
    MessageBox MB_RETRYCANCEL|MB_ICONEXCLAMATION "无法更新 USB 组件 $2。请退出跨设备打字，关闭使用此目录的 adb 进程，并确认目录可写后重试。" /SD IDCANCEL IDRETRY +2
    Abort "USB 组件更新已取消"
  ${Loop}
!macroend
