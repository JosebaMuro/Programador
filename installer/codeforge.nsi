; ════════════════════════════════════════════════════════════════════════════
;  CodeForge · instalador de Windows (NSIS)
;  makensis -DPAYLOAD=<carpeta> -DOUTFILE=<exe> -DVERSION=1.2.0 installer/codeforge.nsi
;  - Sin preguntas: solo muestra el progreso. Admite /S (silencioso) y /D=C:\ruta (destino).
;  - Sin administrador: instala en %USERPROFILE%\CodeForge, no toca el registro ni el PATH.
; ════════════════════════════════════════════════════════════════════════════
Unicode true
!ifndef VERSION
  !define VERSION "1.2.0"
!endif
!ifndef PAYLOAD
  !error "Define PAYLOAD"
!endif
!ifndef OUTFILE
  !define OUTFILE "CodeForge-Installer-windows.exe"
!endif

Name "CodeForge ${VERSION}"
OutFile "${OUTFILE}"
InstallDir "$PROFILE\CodeForge"
RequestExecutionLevel user
SetCompressor /SOLID lzma
ShowInstDetails show
ShowUninstDetails show
BrandingText "CodeForge ${VERSION} · programador autónomo local"

!include "MUI2.nsh"
!define MUI_INSTFILESPAGE_FINISHHEADER_TEXT "CodeForge está instalado"
!define MUI_INSTFILESPAGE_FINISHHEADER_SUBTEXT "Ábrelo desde el acceso directo «CodeForge» del escritorio o del menú Inicio."
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "Spanish"

VIProductVersion "${VERSION}.0"
VIAddVersionKey /LANG=${LANG_SPANISH} "ProductName" "CodeForge"
VIAddVersionKey /LANG=${LANG_SPANISH} "FileDescription" "Instalador de CodeForge"
VIAddVersionKey /LANG=${LANG_SPANISH} "FileVersion" "${VERSION}"
VIAddVersionKey /LANG=${LANG_SPANISH} "ProductVersion" "${VERSION}"
VIAddVersionKey /LANG=${LANG_SPANISH} "LegalCopyright" "CodeForge"

Section "CodeForge" SecMain
  SetOutPath "$INSTDIR\.payload"
  File /r "${PAYLOAD}\*"
  SetOutPath "$INSTDIR"
  DetailPrint "Instalando: Python portable, dependencias, llama.cpp y el modelo adecuado a tu hardware."
  DetailPrint "Puede tardar varios minutos (el modelo pesa varios GB). Se abre una ventana con el progreso."
  ExecWait '"$SYSDIR\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -ExecutionPolicy Bypass -File "$INSTDIR\.payload\installer\bootstrap.ps1" -Root "$INSTDIR"' $0
  RMDir /r "$INSTDIR\.payload"
  CreateShortCut "$SMPROGRAMS\CodeForge.lnk" "$INSTDIR\Iniciar CodeForge.cmd" "" "$SYSDIR\shell32.dll" 13
  CreateShortCut "$DESKTOP\CodeForge.lnk" "$INSTDIR\Iniciar CodeForge.cmd" "" "$SYSDIR\shell32.dll" 13
  WriteUninstaller "$INSTDIR\Desinstalar CodeForge.exe"
  IntCmp $0 0 ok
    DetailPrint "La instalación terminó con avisos (código $0). Consulta $INSTDIR\INSTALL_REPORT.txt"
    Goto end
  ok:
    DetailPrint "Instalación completada. Informe: $INSTDIR\INSTALL_REPORT.txt"
  end:
SectionEnd

; Desinstalar: borra el programa pero CONSERVA tus proyectos (workspace) y la memoria (data).
Section "Uninstall"
  Delete "$SMPROGRAMS\CodeForge.lnk"
  Delete "$DESKTOP\CodeForge.lnk"
  RMDir /r "$INSTDIR\python"
  RMDir /r "$INSTDIR\codeforge"
  RMDir /r "$INSTDIR\installer"
  RMDir /r "$INSTDIR\bin"
  RMDir /r "$INSTDIR\models"
  RMDir /r "$INSTDIR\docs"
  RMDir /r "$INSTDIR\scripts"
  RMDir /r "$INSTDIR\tests"
  RMDir /r "$INSTDIR\build"
  RMDir /r "$INSTDIR\.cache"
  RMDir /r "$INSTDIR\.venv"
  Delete "$INSTDIR\*.cmd"
  Delete "$INSTDIR\*.md"
  Delete "$INSTDIR\*.txt"
  Delete "$INSTDIR\*.toml"
  Delete "$INSTDIR\Desinstalar CodeForge.exe"
  DetailPrint "Se conservan $INSTDIR\workspace (tus proyectos), $INSTDIR\data (memoria) y config.yaml."
SectionEnd
