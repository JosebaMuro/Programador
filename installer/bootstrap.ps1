# ════════════════════════════════════════════════════════════════════════════
#  CodeForge · arranque de la instalación en Windows (PowerShell 5.1+)
#  Lo ejecuta CodeForge-Installer-windows.exe o INSTALAR.cmd. No pregunta nada.
#  Descarga un Python portable oficial (python-build-standalone), verifica su
#  SHA-256 y lanza el instalador común. Todo queda dentro de -Root.
# ════════════════════════════════════════════════════════════════════════════
param(
  [string]$Root = (Join-Path $env:USERPROFILE "CodeForge"),
  [string]$Payload = "",
  [Parameter(ValueFromRemainingArguments = $true)][string[]]$Rest = @()
)
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"          # Invoke-WebRequest es 10x más rápido sin barra
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$PbsRepo = "astral-sh/python-build-standalone"
$PySeries = "3.12"

function Say($m)  { Write-Host "▶ $m" -ForegroundColor Cyan }
function Warn($m) { Write-Host "⚠ $m" -ForegroundColor Yellow }
function Die($m)  {
  Write-Host "✗ $m" -ForegroundColor Red
  if (-not $env:CODEFORGE_NO_PAUSE) { Write-Host "Esta ventana se cerrará en 30 s…"; Start-Sleep -Seconds 30 }
  exit 1
}

try { [Console]::OutputEncoding = [Text.Encoding]::UTF8 } catch {}
Write-Host "════════ CodeForge · instalación desatendida ════════"
New-Item -ItemType Directory -Force -Path $Root | Out-Null
$Root = (Resolve-Path $Root).Path
if (-not $Payload) { $Payload = Split-Path -Parent $PSScriptRoot }
Write-Host "Destino: $Root"

$arch = $env:PROCESSOR_ARCHITECTURE
if ($env:PROCESSOR_ARCHITEW6432) { $arch = $env:PROCESSOR_ARCHITEW6432 }
$triple = "x86_64-pc-windows-msvc"
if ($arch -eq "ARM64") { $triple = "aarch64-pc-windows-msvc" }

$py = Join-Path $Root "python\python.exe"
if (Test-Path $py) {
  Say "Python portable ya presente"
} elseif ($env:CODEFORGE_PYTHON_ARCHIVE -and (Test-Path $env:CODEFORGE_PYTHON_ARCHIVE)) {
  Say "Python portable desde $($env:CODEFORGE_PYTHON_ARCHIVE) (sin conexión)"
  tar -xzf $env:CODEFORGE_PYTHON_ARCHIVE -C $Root
} else {
  Say "Descargando Python $PySeries portable ($triple)"
  $pattern = "cpython-" + [regex]::Escape($PySeries) + "\.\d+(\+|%2B)\d+-" + [regex]::Escape($triple) + "-install_only\.tar\.gz$"
  $url = $null; $expected = $null
  try {
    $rel = Invoke-RestMethod -UseBasicParsing -Headers @{ "User-Agent" = "CodeForge" } "https://api.github.com/repos/$PbsRepo/releases/latest"
    $asset = $rel.assets | Where-Object { $_.name -match $pattern } | Select-Object -First 1
    if ($asset) {
      $url = $asset.browser_download_url
      if ($asset.digest) { $expected = ($asset.digest -replace "^sha256:", "") }
    }
  } catch { Warn "API de GitHub no disponible; se usa la página de versiones" }
  if (-not $url) {
    $resp = Invoke-WebRequest -UseBasicParsing -MaximumRedirection 5 "https://github.com/$PbsRepo/releases/latest"
    $tag = ($resp.BaseResponse.ResponseUri.AbsoluteUri -split "/")[-1]
    if (-not $tag) { $tag = ($resp.BaseResponse.RequestMessage.RequestUri.AbsoluteUri -split "/")[-1] }
    $html = (Invoke-WebRequest -UseBasicParsing "https://github.com/$PbsRepo/releases/expanded_assets/$tag").Content
    $m = [regex]::Match($html, "cpython-" + [regex]::Escape($PySeries) + "\.\d+(\+|%2B)\d+-" + [regex]::Escape($triple) + "-install_only\.tar\.gz")
    if ($m.Success) { $url = "https://github.com/$PbsRepo/releases/download/$tag/$($m.Value)" }
  }
  if (-not $url) { Die "No se encontró Python portable para $triple (¿sin conexión?)" }
  $cache = Join-Path $Root ".cache"; New-Item -ItemType Directory -Force -Path $cache | Out-Null
  $archive = Join-Path $cache "python.tar.gz"
  Invoke-WebRequest -UseBasicParsing $url -OutFile $archive
  if (-not $expected) {
    try {
      $file = ([IO.Path]::GetFileName($url)) -replace "%2B", "+"
      $sums = (Invoke-WebRequest -UseBasicParsing ($url.Substring(0, $url.LastIndexOf("/")) + "/SHA256SUMS")).Content
      $line = ($sums -split "`n") | Where-Object { $_ -match (" " + [regex]::Escape($file) + "$") } | Select-Object -First 1
      if ($line) { $expected = ($line -split " ")[0] }
    } catch {}
  }
  if ($expected) {
    $got = (Get-FileHash -Algorithm SHA256 $archive).Hash.ToLower()
    if ($got -ne $expected.ToLower()) { Die "SHA-256 de Python no coincide: descarga corrupta o manipulada" }
    Write-Host "  ✓ SHA-256 verificado"
  } else { Warn "No se pudo obtener el SHA-256 publicado; se continúa con la descarga HTTPS de GitHub" }
  if (Test-Path (Join-Path $Root "python")) { Remove-Item -Recurse -Force (Join-Path $Root "python") }
  tar -xzf $archive -C $Root
  if ($LASTEXITCODE -ne 0) { Die "No se pudo descomprimir Python (se necesita Windows 10 1803 o posterior)" }
  Remove-Item -Force $archive
}
if (-not (Test-Path $py)) { Die "Python portable no disponible" }

Say "Ejecutando el instalador"
$env:PYTHONUTF8 = "1"
$args2 = @((Join-Path $Payload "installer\install.py"), "--root", $Root)
if ((Resolve-Path $Payload).Path -ne $Root) { $args2 += @("--payload", $Payload) }
& $py @args2 @Rest
$code = $LASTEXITCODE
Write-Host ""
if ($code -eq 0) {
  Write-Host "Instalación terminada. Abre CodeForge con el acceso directo o con '$Root\Iniciar CodeForge.cmd'" -ForegroundColor Green
} else {
  Write-Host "La instalación terminó con errores (código $code). Revisa $Root\INSTALL_REPORT.txt" -ForegroundColor Red
}
if (-not $env:CODEFORGE_NO_PAUSE) { Write-Host "Esta ventana se cerrará en 15 s…"; Start-Sleep -Seconds 15 }
exit $code
