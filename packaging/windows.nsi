Unicode True
ManifestDPIAware true
!include "${PACKAGE_SETTINGS}"
!include "MUI2.nsh"
!include "x64.nsh"
!include "WinVer.nsh"

!define APP_NAME "跨设备打字"
!define APP_KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\TypingBridge"
!define MUI_ICON "${APP_ICON}"
!define MUI_UNICON "${APP_ICON}"
!define MUI_ABORTWARNING

Name "${APP_NAME}"
OutFile "${OUTPUT}"
InstallDir "$PROGRAMFILES64\TypingBridge"
RequestExecutionLevel admin
SetCompressor /SOLID lzma
VIProductVersion "1.0.0.0"
VIAddVersionKey /LANG=2052 "ProductName" "${APP_NAME}"
VIAddVersionKey /LANG=2052 "FileDescription" "${APP_NAME} Windows 安装程序"
VIAddVersionKey /LANG=2052 "FileVersion" "1.0.0"
VIAddVersionKey /LANG=2052 "LegalCopyright" "TypingBridge"

!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "SimpChinese"

Function .onInit
  ${IfNot} ${IsNativeAMD64}
  ${OrIfNot} ${AtLeastWin10}
    MessageBox MB_OK|MB_ICONSTOP "请在 x64 Windows 10 或 Windows 11 上运行此安装包。"
    Abort
  ${EndIf}
  ; TSF loads these registered DLLs in other applications, so use Program Files.
  StrCpy $INSTDIR "$PROGRAMFILES64\TypingBridge"
  SetRegView 64
  SetShellVarContext all
FunctionEnd

Section "安装" Main
  SetOutPath "$INSTDIR"
  SetOverwrite ifnewer
  File /r "${PAYLOAD}\*"
  SetOutPath "$INSTDIR\IME-1\x86"
  File "${ROOT}\native\bin\x86\TypingBridgeIME.dll"
  SetOutPath "$INSTDIR\IME-1\x64"
  File "${ROOT}\native\bin\x64\TypingBridgeIME.dll"

  WriteUninstaller "$INSTDIR\Uninstall.exe"
  WriteRegStr HKLM "${APP_KEY}" "DisplayName" "${APP_NAME}"
  WriteRegStr HKLM "${APP_KEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKLM "${APP_KEY}" "DisplayIcon" "$INSTDIR\TypingBridge.exe"
  WriteRegStr HKLM "${APP_KEY}" "DisplayVersion" "1.0.0"
  WriteRegStr HKLM "${APP_KEY}" "Publisher" "TypingBridge"
  WriteRegStr HKLM "${APP_KEY}" "UninstallString" '$\"$INSTDIR\Uninstall.exe$\"'
  WriteRegDWORD HKLM "${APP_KEY}" "NoModify" 1
  WriteRegDWORD HKLM "${APP_KEY}" "NoRepair" 1
  SetOutPath "$INSTDIR"
  CreateShortCut "$SMPROGRAMS\跨设备打字.lnk" "$INSTDIR\TypingBridge.exe"

  ClearErrors
  ExecWait '$\"$WINDIR\SysWOW64\regsvr32.exe$\" /s $\"$INSTDIR\IME-1\x86\TypingBridgeIME.dll$\"' $0
  IfErrors failed
  StrCmp $0 0 0 failed
  ExecWait '$\"$WINDIR\Sysnative\regsvr32.exe$\" /s $\"$INSTDIR\IME-1\x64\TypingBridgeIME.dll$\"' $0
  IfErrors failed
  StrCmp $0 0 done
  failed:
    MessageBox MB_OK|MB_ICONSTOP "Windows 输入法注册失败。请退出接收端，切回其他输入法，再重新运行安装程序。"
    Abort "Windows 输入法注册失败"
  done:
SectionEnd

Function un.onInit
  SetRegView 64
  SetShellVarContext all
FunctionEnd

Section "Uninstall"
  IfFileExists "$INSTDIR\IME-1\x64\TypingBridgeIME.dll" 0 skip64
  ClearErrors
  ExecWait '$\"$WINDIR\Sysnative\regsvr32.exe$\" /u /s $\"$INSTDIR\IME-1\x64\TypingBridgeIME.dll$\"' $0
  IfErrors failed
  StrCmp $0 0 0 failed
  skip64:
  IfFileExists "$INSTDIR\IME-1\x86\TypingBridgeIME.dll" 0 skip86
  ClearErrors
  ExecWait '$\"$WINDIR\SysWOW64\regsvr32.exe$\" /u /s $\"$INSTDIR\IME-1\x86\TypingBridgeIME.dll$\"' $0
  IfErrors failed
  StrCmp $0 0 0 failed
  skip86:
  Delete /REBOOTOK "$INSTDIR\IME-1\x86\TypingBridgeIME.dll"
  Delete /REBOOTOK "$INSTDIR\IME-1\x64\TypingBridgeIME.dll"
  RMDir /REBOOTOK "$INSTDIR\IME-1\x86"
  RMDir /REBOOTOK "$INSTDIR\IME-1\x64"
  RMDir /REBOOTOK "$INSTDIR\IME-1"
  !include "${UNINSTALL_PAYLOAD}"
  Delete "$SMPROGRAMS\跨设备打字.lnk"
  DeleteRegKey HKLM "${APP_KEY}"
  Delete /REBOOTOK "$INSTDIR\Uninstall.exe"
  RMDir /REBOOTOK "$INSTDIR"
  Goto done
  failed:
    MessageBox MB_OK|MB_ICONSTOP "输入法尚未取消注册。请切回其他输入法后重试。"
    Abort "Windows 输入法取消注册失败"
  done:
SectionEnd
