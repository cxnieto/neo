<#
    Instala (o quita con -Uninstall) el arranque automatico de NEO al iniciar sesion.
    Crea un acceso directo en la carpeta de Inicio que lanza NEO oculto en la bandeja.
#>
param([switch]$Uninstall)

$ErrorActionPreference = 'Stop'

$projectDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$pythonw    = Join-Path $projectDir '.venv\Scripts\pythonw.exe'
$script     = Join-Path $projectDir 'main.py'
$startup    = [Environment]::GetFolderPath('Startup')
$shortcut   = Join-Path $startup 'NEO.lnk'

if ($Uninstall) {
    if (Test-Path $shortcut) {
        Remove-Item $shortcut -Force
        Write-Host "Autostart de NEO eliminado."
    } else {
        Write-Host "No habia autostart de NEO instalado."
    }
    return
}

if (-not (Test-Path $pythonw)) { throw "No se encontro pythonw.exe en $pythonw" }
if (-not (Test-Path $script))  { throw "No se encontro main.py en $script" }

$ws  = New-Object -ComObject WScript.Shell
$lnk = $ws.CreateShortcut($shortcut)
$lnk.TargetPath       = $pythonw
$lnk.Arguments        = "`"$script`" --hidden"
$lnk.WorkingDirectory = $projectDir
$lnk.IconLocation     = $pythonw
$lnk.Description       = 'NEO - asistente de IA por voz'
$lnk.WindowStyle      = 7
$lnk.Save()

Write-Host "Autostart de NEO instalado en:`n  $shortcut"
Write-Host "NEO arrancara oculto en la bandeja al iniciar sesion."
