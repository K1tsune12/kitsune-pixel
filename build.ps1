# Builds dist\Kitsune Pixel\Kitsune Pixel.exe (one folder, no console). With -Install, copies it to the
# install folder and creates Start menu and desktop shortcuts. With -Release, also writes the files of a GitHub
# release to dist\release: the Windows installer (needs Inno Setup 6) and the portable zip.
param(
    [switch]$Install,
    [switch]$Release,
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
    --hidden-import pyaudiowpatch `
    --distpath dist --workpath build\pyinstaller `
    run.py
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }

if ($Release) {
    $version = (Select-String -Path "app\paths.py" -Pattern 'VERSION = "([^"]+)"').Matches[0].Groups[1].Value
    $out = "dist\release"
    if (Test-Path $out) { Remove-Item $out -Recurse -Force }
    New-Item -ItemType Directory -Force $out | Out-Null

    # portable: the same app with portable.txt beside the exe, so its data stays in a data folder next to it
    $stage = "build\portable\Kitsune Pixel"
    if (Test-Path "build\portable") { Remove-Item "build\portable" -Recurse -Force }
    New-Item -ItemType Directory -Force $stage | Out-Null
    robocopy "dist\Kitsune Pixel" $stage /MIR /NFL /NDL /NJH /NJS /NP | Out-Null
    if ($LASTEXITCODE -ge 8) { throw "robocopy failed ($LASTEXITCODE)" }
    Copy-Item LICENSE $stage
    @(
        "Kitsune Pixel portable",
        "",
        "While this file sits next to Kitsune Pixel.exe, the app keeps its library, settings and log in the",
        "data folder here instead of %APPDATA%. Delete this file to use %APPDATA% again.",
        "",
        "Enquanto este arquivo estiver ao lado do Kitsune Pixel.exe, o app guarda a biblioteca, as configuracoes",
        "e o log na pasta data aqui, em vez do %APPDATA%. Apague este arquivo para voltar a usar o %APPDATA%."
    ) | Set-Content -Encoding UTF8 (Join-Path $stage "portable.txt")
    Compress-Archive -Path "build\portable\Kitsune Pixel" -DestinationPath "$out\KitsunePixel-$version-Portable.zip"

    $iscc = @("${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe", "$env:ProgramFiles\Inno Setup 6\ISCC.exe",
              "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
    if (-not $iscc) { throw "Inno Setup 6 not found: install it to build the installer (the portable zip is ready)" }
    & $iscc /Q "/DAppVersion=$version" "installer\kitsune-pixel.iss"
    if ($LASTEXITCODE -ne 0) { throw "Inno Setup failed" }
    Get-ChildItem $out | ForEach-Object { "{0}  {1:N1} MB" -f $_.Name, ($_.Length / 1MB) }
}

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
