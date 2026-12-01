# Empaqueta NEO en dist\NEO\NEO.exe en un solo paso.
#   powershell -ExecutionPolicy Bypass -File .\build.ps1          # build incremental
#   powershell -ExecutionPolicy Bypass -File .\build.ps1 -Clean   # desde cero
param([switch]$Clean)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$py = ".\.venv\Scripts\python.exe"
if (-not (Test-Path $py)) { throw "No existe .venv; crea el entorno primero (ver README)." }

& $py -m pip install --quiet pyinstaller
& $py tools\make_assets.py
$flags = @("NEO.spec", "--noconfirm")
if ($Clean) { $flags += "--clean" }
& $py -m PyInstaller @flags
if ($LASTEXITCODE -ne 0) { throw "PyInstaller falló ($LASTEXITCODE)." }

# Datos que viven junto al .exe (gitignored o pesados): ver neo/paths.py.
$dist = "dist\NEO"
foreach ($dir in "piper", "voices") {
    if (Test-Path $dir) { Copy-Item $dir $dist -Recurse -Force } else { Write-Warning "Falta $dir\" }
}
foreach ($file in ".env", "neo.ico", "personality.json") {
    if (Test-Path $file) { Copy-Item $file $dist -Force }
}
Write-Host "Listo: $dist\NEO.exe" -ForegroundColor Green
