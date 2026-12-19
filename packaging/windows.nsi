Unicode True
ManifestDPIAware true
!include "${PACKAGE_SETTINGS}"
!include "MUI2.nsh"
!include "x64.nsh"
!include "WinVer.nsh"

!define APP_NAME "跨设备打字"
!define APP_KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\TypingBridge"
!define SYSTEM_DIR "$PROGRAMFILES64\TypingBridge"
!define IME_DIR "${SYSTEM_DIR}\IME-1"
!define SHORTCUT_NAME "${APP_NAME}.lnk"
!define LAN_RULE "TypingBridge-LAN-TCP-8765"
!define MUI_ICON "${APP_ICON}"
!define MUI_UNICON "${APP_ICON}"
!define MUI_ABORTWARNING

Var ExistingInstallDir
Var DesktopShortcut
Var LanFirewall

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
!define MUI_DIRECTORYPAGE_TEXT_TOP "请选择接收端的安装目录。"
!define MUI_PAGE_CUSTOMFUNCTION_LEAVE ValidateInstallLocation
!insertmacro MUI_PAGE_DIRECTORY
Page custom ShowInstallOptions
!insertmacro MUI_PAGE_INSTFILES
!define MUI_FINISHPAGE_RUN
!define MUI_FINISHPAGE_RUN_TEXT "打开跨设备打字"
!define MUI_FINISHPAGE_RUN_FUNCTION LaunchReceiver
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "SimpChinese"

Function LaunchReceiver
  ; Ask the interactive Explorer session to launch the receiver without elevation.
  System::Call 'kernel32::SetEnvironmentVariableW(w "TYPINGBRIDGE_RESTART_EXE", w "$INSTDIR\TypingBridge.exe") i'
  nsExec::Exec '"$SYSDIR\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -NonInteractive -Command "$$shell = New-Object -ComObject Shell.Application; $$hwnd = 0; $$desktop = $$shell.Windows().FindWindowSW(0, 0, 8, [ref]$$hwnd, 1); $$desktop.Document.Application.ShellExecute($$env:TYPINGBRIDGE_RESTART_EXE)"'
  Pop $0
FunctionEnd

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
  ReadRegDWORD $LanFirewall HKLM "${APP_KEY}" "LanFirewall"
  ${If} $LanFirewall != ${BST_CHECKED}
    StrCpy $LanFirewall ${BST_UNCHECKED}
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

Function ShowInstallOptions
  !insertmacro MUI_HEADER_TEXT "安装选项" "选择快捷方式及局域网连接权限。"
  nsDialogs::Create 1018
  Pop $0
  ${If} $0 == error
    Abort
  ${EndIf}
  ${NSD_CreateCheckbox} 0 10u 100% 14u "创建桌面快捷方式（所有用户）"
  Pop $0
  ${NSD_SetState} $0 $DesktopShortcut
  ${NSD_OnClick} $0 SaveShortcutOptions
  ${NSD_CreateCheckbox} 0 36u 100% 14u "允许手机通过 Windows 防火墙连接（含热点）"
  Pop $0
  ${NSD_SetState} $0 $LanFirewall
  ${NSD_OnClick} $0 SaveLanFirewall
  ${NSD_CreateLabel} 13u 54u 92% 28u "仅放行本地子网到本应用 TCP 8765 端口的连接。"
  Pop $0
  nsDialogs::Show
FunctionEnd

Function SaveShortcutOptions
  Pop $0
  ${NSD_GetState} $0 $DesktopShortcut
FunctionEnd

Function SaveLanFirewall
  Pop $0
  ${NSD_GetState} $0 $LanFirewall
FunctionEnd

!macro DeleteLanFirewallRule
  ExecWait '$\"$SYSDIR\netsh.exe$\" advfirewall firewall delete rule name=$\"${LAN_RULE}$\" dir=in program=$\"$INSTDIR\TypingBridge.exe$\"' $0
!macroend

!macro RemoveLegacyIme
  !insertmacro UnregisterLegacyIme "x64" "Sysnative"
  !insertmacro UnregisterLegacyIme "x86" "SysWOW64"
  RMDir /REBOOTOK "${IME_DIR}"
!macroend

!macro UnregisterLegacyIme Architecture SystemFolder
  ${If} ${FileExists} "${IME_DIR}\${Architecture}\TypingBridgeIME.dll"
    ClearErrors
    ExecWait '$\"$WINDIR\${SystemFolder}\regsvr32.exe$\" /u /s $\"${IME_DIR}\${Architecture}\TypingBridgeIME.dll$\"' $0
    ${IfNot} ${Errors}
    ${AndIf} $0 == 0
      Delete /REBOOTOK "${IME_DIR}\${Architecture}\TypingBridgeIME.dll"
      RMDir /REBOOTOK "${IME_DIR}\${Architecture}"
    ${Else}
      MessageBox MB_OK|MB_ICONEXCLAMATION "旧版输入法暂时无法移除。请切换到你平时使用的输入法并注销后，再运行新版安装程序。" /SD IDOK
    ${EndIf}
  ${EndIf}
!macroend

Section "安装" Main
  !include "${ROOT}\packaging\install-adb.nsh"
  !include "${ADB_FILES}"
  !insertmacro RemoveLegacyIme
  SetOutPath "$INSTDIR"
  SetOverwrite on
  File /r /x adb "${PAYLOAD}\*"

  SetOutPath "${SYSTEM_DIR}"
  WriteUninstaller "${SYSTEM_DIR}\Uninstall.exe"
  WriteRegStr HKLM "${APP_KEY}" "DisplayName" "${APP_NAME}"
  WriteRegStr HKLM "${APP_KEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKLM "${APP_KEY}" "DisplayIcon" "$INSTDIR\TypingBridge.exe"
  WriteRegStr HKLM "${APP_KEY}" "DisplayVersion" "${APP_VERSION}"
  WriteRegStr HKLM "${APP_KEY}" "Publisher" "TypingBridge"
  WriteRegStr HKLM "${APP_KEY}" "UninstallString" '$\"${SYSTEM_DIR}\Uninstall.exe$\"'
  WriteRegDWORD HKLM "${APP_KEY}" "NoModify" 1
  WriteRegDWORD HKLM "${APP_KEY}" "NoRepair" 1
  !insertmacro DeleteLanFirewallRule
  ${If} $LanFirewall == ${BST_CHECKED}
    ClearErrors
    ExecWait '$\"$SYSDIR\netsh.exe$\" advfirewall firewall add rule name=$\"${LAN_RULE}$\" dir=in action=allow program=$\"$INSTDIR\TypingBridge.exe$\" protocol=TCP localport=8765 remoteip=localsubnet profile=private,public' $0
    ${IfNot} ${Errors}
    ${AndIf} $0 == 0
      WriteRegDWORD HKLM "${APP_KEY}" "LanFirewall" ${BST_CHECKED}
    ${Else}
      DeleteRegValue HKLM "${APP_KEY}" "LanFirewall"
      MessageBox MB_OK|MB_ICONEXCLAMATION "Windows 未能添加局域网入站规则。请检查防火墙的管理策略，或使用 Android USB 或跨网络 HTTPS。" /SD IDOK
    ${EndIf}
  ${Else}
    DeleteRegValue HKLM "${APP_KEY}" "LanFirewall"
  ${EndIf}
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
  !insertmacro DeleteLanFirewallRule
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
