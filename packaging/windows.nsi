Unicode True
ManifestDPIAware true
!include "${PACKAGE_SETTINGS}"
!include "MUI2.nsh"
!include "x64.nsh"
!include "WinVer.nsh"

!define APP_NAME "跨设备打字"
!define APP_VERSION "1.1.0"
!define APP_KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\TypingBridge"
!define SYSTEM_DIR "$PROGRAMFILES64\TypingBridge"
!define IME_DIR "${SYSTEM_DIR}\IME-1"
!define SHORTCUT_NAME "${APP_NAME}.lnk"
!define MUI_ICON "${APP_ICON}"
!define MUI_UNICON "${APP_ICON}"
!define MUI_ABORTWARNING

Var ExistingInstallDir
Var DesktopShortcut

Name "${APP_NAME}"
OutFile "${OUTPUT}"
InstallDir "${SYSTEM_DIR}"
RequestExecutionLevel admin
SetCompressor /SOLID lzma
VIProductVersion "${APP_VERSION}.0"
VIAddVersionKey /LANG=2052 "ProductName" "${APP_NAME}"
VIAddVersionKey /LANG=2052 "FileDescription" "${APP_NAME} Windows 安装程序"
VIAddVersionKey /LANG=2052 "FileVersion" "${APP_VERSION}"
VIAddVersionKey /LANG=2052 "LegalCopyright" "TypingBridge"

!insertmacro MUI_PAGE_WELCOME
!define MUI_DIRECTORYPAGE_TEXT_TOP "请选择接收端的安装目录。Windows 输入法组件保存在系统的 Program Files 目录。"
!define MUI_PAGE_CUSTOMFUNCTION_LEAVE ValidateInstallLocation
!insertmacro MUI_PAGE_DIRECTORY
Page custom ShowShortcutOptions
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
  SetRegView 64
  SetShellVarContext all
  ReadRegStr $ExistingInstallDir HKLM "${APP_KEY}" "InstallLocation"
  ${If} $ExistingInstallDir != ""
    GetFullPathName $ExistingInstallDir "$ExistingInstallDir"
    StrCpy $INSTDIR "$ExistingInstallDir"
  ${EndIf}
  StrCpy $DesktopShortcut ${BST_UNCHECKED}
  ${If} ${FileExists} "$DESKTOP\${SHORTCUT_NAME}"
    StrCpy $DesktopShortcut ${BST_CHECKED}
  ${EndIf}
FunctionEnd

Function ValidateInstallLocation
  GetFullPathName $INSTDIR "$INSTDIR"
  ${If} $ExistingInstallDir != ""
  ${AndIf} $INSTDIR != $ExistingInstallDir
    MessageBox MB_OK|MB_ICONEXCLAMATION "更改安装位置前，请在 Windows 的「已安装的应用」中卸载旧版，再运行此安装程序。" /SD IDOK
    Abort
  ${EndIf}
FunctionEnd

Function ShowShortcutOptions
  !insertmacro MUI_HEADER_TEXT "快捷方式" "选择是否在桌面上添加快捷方式。"
  nsDialogs::Create 1018
  Pop $0
  ${If} $0 == error
    Abort
  ${EndIf}
  ${NSD_CreateCheckbox} 0 10u 100% 14u "创建桌面快捷方式（所有用户）"
  Pop $0
  ${NSD_SetState} $0 $DesktopShortcut
  ${NSD_OnClick} $0 SaveShortcutOptions
  nsDialogs::Show
FunctionEnd

Function SaveShortcutOptions
  Pop $0
  ${NSD_GetState} $0 $DesktopShortcut
FunctionEnd

Section "安装" Main
  SetOutPath "$INSTDIR"
  SetOverwrite ifnewer
  File /r "${PAYLOAD}\*"
  ; The registered IME and elevated uninstaller stay in Program Files.
  SetOutPath "${IME_DIR}\x86"
  File "${ROOT}\native\bin\x86\TypingBridgeIME.dll"
  SetOutPath "${IME_DIR}\x64"
  File "${ROOT}\native\bin\x64\TypingBridgeIME.dll"

  WriteUninstaller "${SYSTEM_DIR}\Uninstall.exe"
  WriteRegStr HKLM "${APP_KEY}" "DisplayName" "${APP_NAME}"
  WriteRegStr HKLM "${APP_KEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKLM "${APP_KEY}" "DisplayIcon" "$INSTDIR\TypingBridge.exe"
  WriteRegStr HKLM "${APP_KEY}" "DisplayVersion" "${APP_VERSION}"
  WriteRegStr HKLM "${APP_KEY}" "Publisher" "TypingBridge"
  WriteRegStr HKLM "${APP_KEY}" "UninstallString" '$\"${SYSTEM_DIR}\Uninstall.exe$\"'
  WriteRegDWORD HKLM "${APP_KEY}" "NoModify" 1
  WriteRegDWORD HKLM "${APP_KEY}" "NoRepair" 1
  ClearErrors
  ExecWait '$\"$WINDIR\SysWOW64\regsvr32.exe$\" /s $\"${IME_DIR}\x86\TypingBridgeIME.dll$\"' $0
  IfErrors failed
  StrCmp $0 0 0 failed
  ExecWait '$\"$WINDIR\Sysnative\regsvr32.exe$\" /s $\"${IME_DIR}\x64\TypingBridgeIME.dll$\"' $0
  IfErrors failed
  StrCmp $0 0 done
  failed:
    MessageBox MB_OK|MB_ICONSTOP "Windows 输入法注册失败。请退出接收端，切回其他输入法，再重新运行安装程序。"
    Abort "Windows 输入法注册失败"
  done:
  SetOutPath "$INSTDIR"
  CreateShortCut "$SMPROGRAMS\${SHORTCUT_NAME}" "$INSTDIR\TypingBridge.exe"
  ${If} $DesktopShortcut == ${BST_CHECKED}
    CreateShortCut "$DESKTOP\${SHORTCUT_NAME}" "$INSTDIR\TypingBridge.exe"
  ${Else}
    Delete "$DESKTOP\${SHORTCUT_NAME}"
  ${EndIf}
SectionEnd

Function un.onInit
  SetRegView 64
  SetShellVarContext all
  ReadRegStr $0 HKLM "${APP_KEY}" "InstallLocation"
  ${If} $0 != ""
    StrCpy $INSTDIR "$0"
  ${EndIf}
FunctionEnd

Section "Uninstall"
  IfFileExists "${IME_DIR}\x64\TypingBridgeIME.dll" 0 skip64
  ClearErrors
  ExecWait '$\"$WINDIR\Sysnative\regsvr32.exe$\" /u /s $\"${IME_DIR}\x64\TypingBridgeIME.dll$\"' $0
  IfErrors failed
  StrCmp $0 0 0 failed
  skip64:
  IfFileExists "${IME_DIR}\x86\TypingBridgeIME.dll" 0 skip86
  ClearErrors
  ExecWait '$\"$WINDIR\SysWOW64\regsvr32.exe$\" /u /s $\"${IME_DIR}\x86\TypingBridgeIME.dll$\"' $0
  IfErrors failed
  StrCmp $0 0 0 failed
  skip86:
  Delete /REBOOTOK "${IME_DIR}\x86\TypingBridgeIME.dll"
  Delete /REBOOTOK "${IME_DIR}\x64\TypingBridgeIME.dll"
  RMDir /REBOOTOK "${IME_DIR}\x86"
  RMDir /REBOOTOK "${IME_DIR}\x64"
  RMDir /REBOOTOK "${IME_DIR}"
  !include "${UNINSTALL_PAYLOAD}"
  Delete "$SMPROGRAMS\${SHORTCUT_NAME}"
  Delete "$DESKTOP\${SHORTCUT_NAME}"
  DeleteRegKey HKLM "${APP_KEY}"
  Delete /REBOOTOK "${SYSTEM_DIR}\Uninstall.exe"
  RMDir /REBOOTOK "$INSTDIR"
  ${If} $INSTDIR != "${SYSTEM_DIR}"
    RMDir /REBOOTOK "${SYSTEM_DIR}"
  ${EndIf}
  Goto done
  failed:
    MessageBox MB_OK|MB_ICONSTOP "输入法尚未取消注册。请切回其他输入法后重试。"
    Abort "Windows 输入法取消注册失败"
  done:
SectionEnd
