# Instala CodeForge EN ESTA CARPETA desde el código fuente (mismo proceso que el instalador .exe).
#   powershell -ExecutionPolicy Bypass -File install.ps1 [opciones del instalador]
& (Join-Path $PSScriptRoot "installer\bootstrap.ps1") -Root $PSScriptRoot -Payload $PSScriptRoot @args
exit $LASTEXITCODE
