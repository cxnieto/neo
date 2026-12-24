# Builds dist\NEO\NEO.exe and, if Inno Setup 6 is installed, dist\NEO-Setup-<version>.exe
#   pwsh .\build.ps1            incremental
#   pwsh .\build.ps1 -Clean     from scratch
# Nothing personal goes in: no .env, no databases, no voiceprint.
param([switch]$Clean)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$py = if (Test-Path .\.venv\Scripts\python.exe) { ".\.venv\Scripts\python.exe" } else { "python" }
$version = & $py -c "import neo; print(neo.__version__)"

& $py -m pip install --quiet "pyinstaller==6.22.3"
$flags = @("NEO.spec", "--noconfirm")
if ($Clean) { $flags += "--clean" }
& $py -m PyInstaller @flags
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed ($LASTEXITCODE)." }

$iscc = @("$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe", "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe") |
    Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $iscc) {
    Write-Warning "Inno Setup 6 not found: only dist\NEO was built. Install it with: winget install JRSoftware.InnoSetup"
    return
}
& $iscc /Qp "/DAppVersion=$version" installer\neo.iss
if ($LASTEXITCODE -ne 0) { throw "Inno Setup failed ($LASTEXITCODE)." }
Write-Host "Done: dist\NEO-Setup-$version.exe" -ForegroundColor Green
