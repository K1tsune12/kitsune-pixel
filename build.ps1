# Builds dist\Kitsune Pixel\Kitsune Pixel.exe (one folder, no console) and, with -Install, copies it to the
# install folder and creates Start menu and desktop shortcuts.
param(
    [switch]$Install,
    [string]$InstallDir = "D:\Programas\Kitsune Pixel"
)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$python = ".\.venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    python -m venv .venv
    & $python -m pip install --upgrade pip
}
& $python -m pip install -q -r requirements.txt pyinstaller

New-Item -ItemType Directory -Force build | Out-Null
& $python -c "from app.samples import app_icon; app_icon(r'build\icon.ico')"

& $python -m PyInstaller --noconfirm --clean --windowed `
    --name "Kitsune Pixel" `
    --icon "build\icon.ico" `
    --add-data "app\ui;app\ui" `
    --collect-all bleak `
    --collect-submodules winrt `
    --collect-all idotmatrix `
    --hidden-import pystray._win32 `
    --distpath dist --workpath build\pyinstaller `
    run.py
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }

if ($Install) {
    if (Get-Process "Kitsune Pixel" -ErrorAction SilentlyContinue) {
        throw "Close Kitsune Pixel before installing"
    }
    New-Item -ItemType Directory -Force $InstallDir | Out-Null
    robocopy "dist\Kitsune Pixel" $InstallDir /MIR /NFL /NDL /NJH /NJS /NP | Out-Null
    if ($LASTEXITCODE -ge 8) { throw "robocopy failed ($LASTEXITCODE)" }

    $shell = New-Object -ComObject WScript.Shell
    $targets = @(
        (Join-Path ([Environment]::GetFolderPath("Programs")) "Kitsune Pixel.lnk"),
        (Join-Path ([Environment]::GetFolderPath("Desktop")) "Kitsune Pixel.lnk")
    )
    foreach ($link in $targets) {
        $shortcut = $shell.CreateShortcut($link)
        $shortcut.TargetPath = Join-Path $InstallDir "Kitsune Pixel.exe"
        $shortcut.WorkingDirectory = $InstallDir
        $shortcut.IconLocation = Join-Path $InstallDir "Kitsune Pixel.exe"
        $shortcut.Description = "Estudio de GIFs para telas iDotMatrix"
        $shortcut.Save()
    }
    Write-Host "Installed to $InstallDir"
}
