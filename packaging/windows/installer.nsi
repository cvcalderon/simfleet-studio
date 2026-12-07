Unicode true
RequestExecutionLevel user

!include "MUI2.nsh"
!include "x64.nsh"

!ifndef STUDIO_DIST
  !error "STUDIO_DIST must point to the PyInstaller distribution."
!endif

!ifndef SETUP_OUTPUT
  !error "SETUP_OUTPUT must contain the installer output path."
!endif

!define APP_NAME "SimFleet Studio 0.1.0"
!define APP_REG "Software\Microsoft\Windows\CurrentVersion\Uninstall\SimFleetStudio_0.1.0"

Name "${APP_NAME}"
OutFile "${SETUP_OUTPUT}"
VIProductVersion "0.1.0.0"
VIAddVersionKey "ProductName" "SimFleet Studio"
VIAddVersionKey "ProductVersion" "0.1.0"
VIAddVersionKey "FileVersion" "0.1.0.0"
VIAddVersionKey "FileDescription" "SimFleet Studio Windows x64 Setup"
VIAddVersionKey "CompanyName" "Universitat Politecnica de Valencia - VRAIN"
VIAddVersionKey "LegalCopyright" "Copyright (c) 2026 Universidad Politecnica de Valencia - VRAIN"

; Keep this installation separate from previous versions.
InstallDir "$DOCUMENTS\${APP_NAME}"

!define MUI_ABORTWARNING
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_COMPONENTS
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!define MUI_UNCONFIRMPAGE_TEXT_TOP "Close SimFleet Studio before continuing. Uninstall removes everything in its app folder, including any files placed there manually. Scenarios and results in local application data are not removed."
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"

Function .onInit
  ${IfNot} ${RunningX64}
    MessageBox MB_ICONSTOP|MB_OK "This installer requires 64-bit Windows." /SD IDOK
    Abort
  ${EndIf}
  ReadRegStr $0 HKCU "${APP_REG}" "UninstallString"
  StrCmp $0 "" ready
    MessageBox MB_ICONSTOP|MB_OK "${APP_NAME} is already installed. Uninstall it before installing another copy." /SD IDOK
    Abort
  ready:
FunctionEnd

Section "SimFleet Studio (required)" SEC_APP
  SectionIn RO
  SetShellVarContext current
  IfFileExists "$INSTDIR\app\*.*" 0 install_files
    MessageBox MB_ICONSTOP|MB_OK "The app folder already exists and is not empty. Choose another installation directory; upgrades are not supported by this installer." /SD IDOK
    Abort

  install_files:
  SetOutPath "$INSTDIR\app"
  File /r "${STUDIO_DIST}\*"
  WriteUninstaller "$INSTDIR\Uninstall.exe"

  CreateDirectory "$SMPROGRAMS\${APP_NAME}"
  CreateShortcut "$SMPROGRAMS\${APP_NAME}\SimFleet Studio.lnk" "$INSTDIR\app\SimFleetStudio.exe" "" "$INSTDIR\app\SimFleetStudio.exe"
  CreateShortcut "$SMPROGRAMS\${APP_NAME}\Uninstall.lnk" "$INSTDIR\Uninstall.exe"

  WriteRegStr HKCU "${APP_REG}" "DisplayName" "${APP_NAME}"
  WriteRegStr HKCU "${APP_REG}" "DisplayVersion" "0.1.0"
  WriteRegStr HKCU "${APP_REG}" "Publisher" "Universitat Politecnica de Valencia - VRAIN"
  WriteRegStr HKCU "${APP_REG}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegStr HKCU "${APP_REG}" "DisplayIcon" "$INSTDIR\app\SimFleetStudio.exe"
  WriteRegDWORD HKCU "${APP_REG}" "NoModify" 1
  WriteRegDWORD HKCU "${APP_REG}" "NoRepair" 1
SectionEnd

Section /o "Desktop shortcut" SEC_DESKTOP
  SetShellVarContext current
  CreateShortcut "$DESKTOP\${APP_NAME}.lnk" "$INSTDIR\app\SimFleetStudio.exe" "" "$INSTDIR\app\SimFleetStudio.exe"
SectionEnd

Section "Uninstall"
  SetShellVarContext current
  Delete "$DESKTOP\${APP_NAME}.lnk"
  Delete "$SMPROGRAMS\${APP_NAME}\SimFleet Studio.lnk"
  Delete "$SMPROGRAMS\${APP_NAME}\Uninstall.lnk"
  RMDir "$SMPROGRAMS\${APP_NAME}"
  DeleteRegKey HKCU "${APP_REG}"
  RMDir /r "$INSTDIR\app"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir "$INSTDIR"
SectionEnd
