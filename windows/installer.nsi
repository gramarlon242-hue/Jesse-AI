Target amd64-unicode
!include "MUI2.nsh"
!include "x64.nsh"
!include "WinVer.nsh"
!include "FileFunc.nsh"
!define UNINSTALL_KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\JesseAI"
!define WEBVIEW_KEY "Software\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
Var DesktopLock

Name "Jesse AI"
OutFile "${OUTPUT}"
InstallDir "$LOCALAPPDATA\Programs\JesseAI"
InstallDirRegKey HKCU "${UNINSTALL_KEY}" "InstallLocation"
RequestExecutionLevel user
SetCompressor /SOLID lzma

VIProductVersion "${VERSION}.0"
VIAddVersionKey /LANG=1043 "ProductName" "Jesse AI"
VIAddVersionKey /LANG=1043 "FileDescription" "Jesse AI Windows-installatie"
VIAddVersionKey /LANG=1043 "FileVersion" "${VERSION}"
VIAddVersionKey /LANG=1043 "ProductVersion" "${VERSION}"
VIAddVersionKey /LANG=1043 "LegalCopyright" "Jesse AI"

!define MUI_ABORTWARNING
!define MUI_ICON "jesse.ico"
!define MUI_UNICON "jesse.ico"
!define MUI_FINISHPAGE_RUN "$INSTDIR\JesseAI.exe"
!define MUI_FINISHPAGE_RUN_TEXT "Jesse AI openen"
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "Dutch"

Function .onInit
  ${IfNot} ${AtLeastWin10}
    MessageBox MB_OK|MB_ICONSTOP "Jesse AI vereist Windows 10 of Windows 11."
    Abort
  ${EndIf}
  ${IfNot} ${RunningX64}
    MessageBox MB_OK|MB_ICONSTOP "Dit installatiebestand vereist 64-bits Windows."
    Abort
  ${EndIf}
  SetRegView 64
  Call WaitForUpdater
  Call RequireClosedApp
FunctionEnd

Function WaitForUpdater
  ${GetParameters} $0
  ClearErrors
  ${GetOptions} "$0" "/JESSEUPDATE=" $1
  ${IfNot} ${Errors}
  ${AndIf} $1 > 0
    System::Call 'kernel32::OpenProcess(i 0x00100000, i 0, i r1) p.r2'
    ${If} $2 != 0
      System::Call 'kernel32::WaitForSingleObject(p r2, i 20000) i.r3'
      System::Call 'kernel32::CloseHandle(p r2)'
      ${If} $3 != 0
        SetErrorLevel 1
        Quit
      ${EndIf}
    ${EndIf}
  ${EndIf}
FunctionEnd

Function RequireClosedApp
  FindWindow $0 "webview" "Jesse AI"
  ${If} $0 == 0
    FindWindow $0 "JesseAI.SchedulerTray" ""
  ${EndIf}
  ${If} $0 == 0
    FindWindow $0 "JesseAI.Browser" ""
  ${EndIf}
  IntCmp $0 0 done
  MessageBox MB_OK|MB_ICONEXCLAMATION "Sluit Jesse AI af, ook in het systeemvak, en start de installatie opnieuw." /SD IDOK
  SetErrorLevel 1
  Abort
  done:
FunctionEnd

Function LockDesktop
  System::Call 'kernel32::CreateMutexExW(p 0, w "Local\JesseAI.Desktop", i 0, i 0x00100001) p.r4'
  ${If} $4 != 0
    System::Call 'kernel32::WaitForSingleObject(p r4, i 1000) i.r3'
    ${If} $3 == 0
    ${OrIf} $3 == 128
      StrCpy $DesktopLock $4
      Return
    ${EndIf}
    System::Call 'kernel32::CloseHandle(p r4)'
  ${EndIf}
  MessageBox MB_OK|MB_ICONEXCLAMATION "Jesse AI of een andere installatie is nog bezig. Sluit Jesse AI af en probeer de installatie opnieuw." /SD IDOK
  SetErrorLevel 1
  Quit
FunctionEnd

Function EnsureWebView
  ClearErrors
  ReadRegStr $0 HKCU "${WEBVIEW_KEY}" "pv"
  ${If} $0 != ""
  ${AndIf} $0 != "0.0.0.0"
    Return
  ${EndIf}
  SetRegView 32
  ClearErrors
  ReadRegStr $0 HKLM "${WEBVIEW_KEY}" "pv"
  SetRegView 64
  ${If} $0 != ""
  ${AndIf} $0 != "0.0.0.0"
    Return
  ${EndIf}
  InitPluginsDir
  SetOutPath "$PLUGINSDIR"
  File "${WEBVIEW}"
  DetailPrint "Microsoft Edge WebView2 Runtime installeren..."
  ClearErrors
  ExecWait '"$PLUGINSDIR\MicrosoftEdgeWebview2Setup.exe" /silent /install' $0
  ${If} ${Errors}
  ${OrIf} $0 != 0
    MessageBox MB_OK|MB_ICONSTOP "De installatie van Microsoft Edge WebView2 is mislukt. Controleer je internetverbinding en start de installatie opnieuw." /SD IDOK
    SetErrorLevel 1
    Quit
  ${EndIf}
FunctionEnd

Section "Jesse AI"
  SetShellVarContext current
  Call LockDesktop
  Call RequireClosedApp
  Call EnsureWebView
  SetOutPath "$INSTDIR"
  File /r "${PAYLOAD}/*"
  ${If} ${FileExists} "$LOCALAPPDATA\JesseAI\app\Start-Jesse.ps1"
    SetOutPath "$LOCALAPPDATA\JesseAI\app"
    File /oname=Start-Jesse.ps1 "${LEGACY_LAUNCHER}"
    SetOutPath "$INSTDIR"
  ${EndIf}
  WriteUninstaller "$INSTDIR\Verwijder Jesse AI.exe"
  CreateShortCut "$SMPROGRAMS\Jesse AI.lnk" "$INSTDIR\JesseAI.exe"
  CreateShortCut "$DESKTOP\Jesse AI.lnk" "$INSTDIR\JesseAI.exe"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayName" "Jesse AI"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "Publisher" "Jesse AI"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayIcon" "$INSTDIR\JesseAI.exe"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "UninstallString" '$\"$INSTDIR\Verwijder Jesse AI.exe$\"'
  WriteRegDWORD HKCU "${UNINSTALL_KEY}" "NoModify" 1
  WriteRegDWORD HKCU "${UNINSTALL_KEY}" "NoRepair" 1
  System::Call 'kernel32::ReleaseMutex(p $DesktopLock)'
  System::Call 'kernel32::CloseHandle(p $DesktopLock)'
SectionEnd

Function .onInstSuccess
  ${GetParameters} $0
  ClearErrors
  ${GetOptions} "$0" "/JESSERESTART=" $1
  ${IfNot} ${Errors}
  ${AndIf} $1 == "1"
    Exec '"$INSTDIR\JesseAI.exe"'
  ${EndIf}
FunctionEnd

Function un.onInit
  SetRegView 64
  FindWindow $0 "" "Jesse AI"
  ${If} $0 == 0
    FindWindow $0 "JesseAI.SchedulerTray" ""
  ${EndIf}
  ${If} $0 == 0
    FindWindow $0 "JesseAI.Browser" ""
  ${EndIf}
  IntCmp $0 0 done
  MessageBox MB_OK|MB_ICONEXCLAMATION "Sluit Jesse AI en probeer het opnieuw."
  Abort
  done:
FunctionEnd

Section "Uninstall"
  SetShellVarContext current
  Delete "$SMPROGRAMS\Jesse AI.lnk"
  Delete "$DESKTOP\Jesse AI.lnk"
  Delete "$INSTDIR\JesseAI.exe"
  Delete "$INSTDIR\Verwijder Jesse AI.exe"
  RMDir /r "$INSTDIR\runtime"
  RMDir /r "$INSTDIR\llama"
  RMDir /r "$INSTDIR\diffusion"
  RMDir /r "$INSTDIR\jesse"
  RMDir /r "$INSTDIR\licences"
  RMDir "$INSTDIR"
  DeleteRegKey HKCU "${UNINSTALL_KEY}"
SectionEnd
