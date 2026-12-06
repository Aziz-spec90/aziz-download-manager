; Aziz Download Manager — Windows installer (NSIS 3)
; Installs for the current user only: no admin prompt, no UAC.
; Build: installer/build_windows.sh  (or: makensis -DSTAGE=<folder> -DOUTFILE=<exe> AzizDM.nsi)

Unicode true
SetCompressor /SOLID lzma
SetCompressorDictSize 64

!define APPNAME     "Aziz Download Manager"
!define APPID       "AzizDM"
!ifndef VERSION
  !define VERSION   "1.2.1"
!endif
!define PUBLISHER   "Aziz"
!define UNINSTKEY   "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APPID}"
!ifndef STAGE
  !define STAGE "..\..\winbuild\stage\AzizDM"
!endif
!ifndef OUTFILE
  !define OUTFILE "AzizDM-Setup-${VERSION}.exe"
!endif

Name "${APPNAME}"
OutFile "${OUTFILE}"
InstallDir "$LOCALAPPDATA\Programs\${APPID}"
InstallDirRegKey HKCU "Software\${APPID}" "InstallDir"
RequestExecutionLevel user
BrandingText "${APPNAME} ${VERSION}"
ManifestDPIAware true

VIProductVersion "${VERSION}.0"
VIAddVersionKey "ProductName" "${APPNAME}"
VIAddVersionKey "FileDescription" "${APPNAME} Setup"
VIAddVersionKey "FileVersion" "${VERSION}"
VIAddVersionKey "ProductVersion" "${VERSION}"
VIAddVersionKey "CompanyName" "${PUBLISHER}"
VIAddVersionKey "LegalCopyright" "Free software"

!include "MUI2.nsh"
!include "FileFunc.nsh"

!define MUI_ICON "..\assets\aziz.ico"
!define MUI_UNICON "..\assets\aziz.ico"
!define MUI_ABORTWARNING
!define MUI_WELCOMEPAGE_TITLE "Welcome to ${APPNAME}"
!define MUI_WELCOMEPAGE_TEXT "Fast, free downloads with no serial key.$\r$\n$\r$\n\
• Splits each file across many connections$\r$\n\
• Pause and resume, even after a restart$\r$\n\
• YouTube and 1,800 other video sites$\r$\n\
• Torrents and magnet links$\r$\n\
• Catches downloads from Chrome and Edge$\r$\n$\r$\n\
Aziz installs for your Windows account only and doesn't need administrator rights.$\r$\n$\r$\n\
Click Next to continue."
!define MUI_COMPONENTSPAGE_SMALLDESC
!define MUI_FINISHPAGE_RUN "$INSTDIR\AzizDM.exe"
!define MUI_FINISHPAGE_RUN_TEXT "Start Aziz Download Manager"
!define MUI_FINISHPAGE_SHOWREADME "$INSTDIR\extension"
!define MUI_FINISHPAGE_SHOWREADME_TEXT "Show the browser extension folder (to add Aziz to Chrome or Edge)"
!define MUI_FINISHPAGE_SHOWREADME_NOTCHECKED

!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_COMPONENTS
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH

!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES

!insertmacro MUI_LANGUAGE "English"

; ------------------------------------------------------------------ helpers
!macro CloseRunningApp
  ; Aziz saves its download list every few seconds, so closing it here is safe.
  nsExec::Exec 'taskkill /IM AzizDM.exe /F'
  Pop $0
  Sleep 800
!macroend

; ------------------------------------------------------------------ sections
Section "Aziz Download Manager (required)" SecApp
  SectionIn RO
  !insertmacro CloseRunningApp

  ; clean out an older version's program files (your downloads and settings live elsewhere)
  RMDir /r "$INSTDIR\app"
  RMDir /r "$INSTDIR\Lib"
  RMDir /r "$INSTDIR\DLLs"
  RMDir /r "$INSTDIR\extension"
  RMDir /r "$INSTDIR\tools"
  RMDir /r "$INSTDIR\licenses"

  SetOutPath "$INSTDIR"
  File /r "${STAGE}\*.*"

  WriteUninstaller "$INSTDIR\Uninstall.exe"
  WriteRegStr HKCU "Software\${APPID}" "InstallDir" "$INSTDIR"

  ; Start menu
  CreateDirectory "$SMPROGRAMS\${APPNAME}"
  CreateShortcut "$SMPROGRAMS\${APPNAME}\${APPNAME}.lnk" "$INSTDIR\AzizDM.exe" "" "$INSTDIR\AzizDM.exe" 0
  CreateShortcut "$SMPROGRAMS\${APPNAME}\Browser extension folder.lnk" "$INSTDIR\extension"
  CreateShortcut "$SMPROGRAMS\${APPNAME}\Licenses.lnk" "$INSTDIR\THIRD_PARTY_NOTICES.txt"
  CreateShortcut "$SMPROGRAMS\${APPNAME}\Uninstall ${APPNAME}.lnk" "$INSTDIR\Uninstall.exe"

  ; Apps & features entry
  WriteRegStr HKCU "${UNINSTKEY}" "DisplayName" "${APPNAME}"
  WriteRegStr HKCU "${UNINSTKEY}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${UNINSTKEY}" "Publisher" "${PUBLISHER}"
  WriteRegStr HKCU "${UNINSTKEY}" "DisplayIcon" "$INSTDIR\AzizDM.exe,0"
  WriteRegStr HKCU "${UNINSTKEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${UNINSTKEY}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegStr HKCU "${UNINSTKEY}" "QuietUninstallString" '"$INSTDIR\Uninstall.exe" /S'
  WriteRegDWORD HKCU "${UNINSTKEY}" "NoModify" 1
  WriteRegDWORD HKCU "${UNINSTKEY}" "NoRepair" 1
  ${GetSize} "$INSTDIR" "/S=0K" $0 $1 $2
  IntFmt $0 "0x%08X" $0
  WriteRegDWORD HKCU "${UNINSTKEY}" "EstimatedSize" "$0"
SectionEnd

Section "Desktop shortcut" SecDesktop
  CreateShortcut "$DESKTOP\${APPNAME}.lnk" "$INSTDIR\AzizDM.exe" "" "$INSTDIR\AzizDM.exe" 0
SectionEnd

Section "Start Aziz when Windows starts" SecStartup
  ; starts minimised to the tray so scheduled and unfinished downloads continue
  CreateShortcut "$SMSTARTUP\${APPNAME}.lnk" "$INSTDIR\AzizDM.exe" "--tray" "$INSTDIR\AzizDM.exe" 0
SectionEnd

Section "Open magnet links and .torrent files with Aziz" SecAssoc
  WriteRegStr HKCU "Software\Classes\magnet" "" "URL:Magnet link"
  WriteRegStr HKCU "Software\Classes\magnet" "URL Protocol" ""
  WriteRegStr HKCU "Software\Classes\magnet\DefaultIcon" "" '"$INSTDIR\AzizDM.exe",0'
  WriteRegStr HKCU "Software\Classes\magnet\shell\open\command" "" '"$INSTDIR\AzizDM.exe" "%1"'
  WriteRegStr HKCU "Software\Classes\AzizDM.torrent" "" "Torrent file"
  WriteRegStr HKCU "Software\Classes\AzizDM.torrent\DefaultIcon" "" '"$INSTDIR\AzizDM.exe",0'
  WriteRegStr HKCU "Software\Classes\AzizDM.torrent\shell\open\command" "" '"$INSTDIR\AzizDM.exe" "%1"'
  WriteRegStr HKCU "Software\Classes\.torrent" "" "AzizDM.torrent"
  WriteRegStr HKCU "Software\Classes\.torrent" "Content Type" "application/x-bittorrent"
  WriteRegStr HKCU "Software\Classes\.torrent\OpenWithProgids" "AzizDM.torrent" ""
  WriteRegStr HKCU "Software\${APPID}" "Associations" "1"
  System::Call 'shell32::SHChangeNotify(i 0x08000000, i 0, p 0, p 0)'
SectionEnd

!insertmacro MUI_FUNCTION_DESCRIPTION_BEGIN
  !insertmacro MUI_DESCRIPTION_TEXT ${SecApp} "The app itself, with everything it needs. Python doesn't need to be installed."
  !insertmacro MUI_DESCRIPTION_TEXT ${SecDesktop} "Put an Aziz icon on your desktop."
  !insertmacro MUI_DESCRIPTION_TEXT ${SecStartup} "Start Aziz in the tray when you sign in, so unfinished and scheduled downloads continue."
  !insertmacro MUI_DESCRIPTION_TEXT ${SecAssoc} "Clicking a magnet link in your browser, or double-clicking a .torrent file, opens it in Aziz."
!insertmacro MUI_FUNCTION_DESCRIPTION_END

Function .onInit
  ; Startup is opt-in; the other options start ticked.
  SectionSetFlags ${SecStartup} 0
FunctionEnd

; ------------------------------------------------------------------ uninstall
Section "Uninstall"
  !insertmacro CloseRunningApp

  Delete "$DESKTOP\${APPNAME}.lnk"
  Delete "$SMSTARTUP\${APPNAME}.lnk"
  RMDir /r "$SMPROGRAMS\${APPNAME}"

  ; remove file associations only if they still point at Aziz
  ReadRegStr $0 HKCU "Software\Classes\magnet\shell\open\command" ""
  StrCmp $0 '"$INSTDIR\AzizDM.exe" "%1"' 0 +2
    DeleteRegKey HKCU "Software\Classes\magnet"
  DeleteRegKey HKCU "Software\Classes\AzizDM.torrent"
  DeleteRegValue HKCU "Software\Classes\.torrent\OpenWithProgids" "AzizDM.torrent"
  ReadRegStr $0 HKCU "Software\Classes\.torrent" ""
  StrCmp $0 "AzizDM.torrent" 0 +2
    DeleteRegValue HKCU "Software\Classes\.torrent" ""
  System::Call 'shell32::SHChangeNotify(i 0x08000000, i 0, p 0, p 0)'

  DeleteRegKey HKCU "${UNINSTKEY}"
  DeleteRegKey HKCU "Software\${APPID}"

  RMDir /r "$INSTDIR\app"
  RMDir /r "$INSTDIR\Lib"
  RMDir /r "$INSTDIR\DLLs"
  RMDir /r "$INSTDIR\extension"
  RMDir /r "$INSTDIR\tools"
  RMDir /r "$INSTDIR\licenses"
  Delete "$INSTDIR\*.dll"
  Delete "$INSTDIR\*.exe"
  Delete "$INSTDIR\*.txt"
  Delete "$INSTDIR\*.md"
  RMDir "$INSTDIR"

  ; Your downloaded files are never touched. Settings and the download list are optional.
  IfSilent done
  MessageBox MB_YESNO|MB_ICONQUESTION|MB_DEFBUTTON2 \
    "Also delete your Aziz settings and download list?$\r$\n$\r$\n(Files you downloaded are kept either way.)" IDNO done
    RMDir /r "$APPDATA\AzizDM"
  done:
SectionEnd
