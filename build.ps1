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

# Intel PresentMon (MIT), the FPS source when RivaTuner is not running. Fetched once and checked against its hash.
$presentMon = "vendor\PresentMon\PresentMon.exe"
$presentMonUrl = "https://github.com/GameTechDev/PresentMon/releases/download/v2.6.1/PresentMon-2.6.1-x64.exe"
$presentMonHash = "809C339627136CB618B1C702A330045614D90BED42A9A4C74F0D817D8142845A"
if (-not (Test-Path $presentMon)) {
    New-Item -ItemType Directory -Force (Split-Path $presentMon) | Out-Null
    Invoke-WebRequest $presentMonUrl -OutFile $presentMon
}
if ((Get-FileHash $presentMon -Algorithm SHA256).Hash -ne $presentMonHash) {
    Remove-Item $presentMon
    throw "PresentMon download does not match its hash"
}
& $python -c "from app.samples import app_icon; app_icon(r'build\icon.ico')"

& $python -m PyInstaller --noconfirm --clean --windowed `
    --name "Kitsune Pixel" `
    --icon "build\icon.ico" `
    --add-data "app\ui;app\ui" `
    --add-binary "$presentMon;presentmon" `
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
