# Clango v1.0.0 Windows Build Script
# Builds:
#   1) dist\Clango.exe       (standalone portable executable)
#   2) dist\ClangoSetup.exe  (single-file Glassmorphism installer)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

$VenvDir = Join-Path $Root ".venv"
$PythonExe = Join-Path $VenvDir "Scripts\python.exe"
$PyInstallerExe = Join-Path $VenvDir "Scripts\pyinstaller.exe"

if (-not (Test-Path $PythonExe)) {
    Write-Host "[Clango] Creating virtual environment..." -ForegroundColor Green
    python -m venv $VenvDir
}

Write-Host "[Clango] Installing dependencies..." -ForegroundColor Green
& $PythonExe -m pip install --upgrade pip
& $PythonExe -m pip install -r "Windows\requirements.txt" pyinstaller

if (-not (Test-Path "assets\clango.ico")) {
    Write-Host "[Clango] Generating icon assets..." -ForegroundColor Green
    & $PythonExe "Windows\generate_assets.py"
}

Write-Host "[Clango] Staging Whisper Small offline model (Clango Intelligence 2 · zero download for end users)..." -ForegroundColor Green
New-Item -ItemType Directory -Force -Path "build\speech_models" | Out-Null
& $PythonExe -c "import hashlib, requests; from pathlib import Path; out = Path('build/speech_models/clango-whisper-small-en.bin'); expected = 'bfdff4894dcb76bbf647d56263ea2a96645423f1669176f4844a1bf8e478ad30'; url = 'https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-small.en-q5_1.bin'; out.parent.mkdir(parents=True, exist_ok=True); need = not (out.exists() and out.stat().st_size > 1000000); (lambda: print('Cached:', out.name))() if not need else (lambda: (lambda r: (r.raise_for_status(), tmp := out.with_suffix('.tmp'), sha := hashlib.sha256(), f := tmp.open('wb'), [f.write(c) or sha.update(c) for c in r.iter_content(1048576) if c], f.close(), (sha.hexdigest().lower()==expected or (_ for _ in ()).throw(ValueError('SHA mismatch'))), tmp.replace(out), print('Bundled:', out.name)))(requests.get(url, stream=True, timeout=120)))()"

Write-Host "[Clango] Building dist\Clango.exe (v2.0.0)..." -ForegroundColor Green
& $PyInstallerExe `
    --noconfirm `
    --clean `
    --onefile `
    --windowed `
    --name Clango `
    --icon "assets\clango.ico" `
    --add-data "Resources;Resources" `
    --add-data "assets;assets" `
    --add-data "Windows\ui;Windows\ui" `
    --add-data "build\speech_models;speech_models" `
    --collect-binaries "pywhispercpp" `
    --exclude-module "av" `
    --paths "Windows" `
    --hidden-import "pywhispercpp" `
    --hidden-import "pywhispercpp.model" `
    --hidden-import "_pywhispercpp" `
    --hidden-import "pystray._win32" `
    --hidden-import "sounddevice" `
    --hidden-import "certifi" `
    --hidden-import "webview.platforms.edgechromium" `
    --hidden-import "clr_loader" `
    --hidden-import "tkinter" `
    --distpath "dist" `
    "Windows\app.py"

Write-Host "[Clango] Compiling native uninstaller build\Uninstall Clango.exe..." -ForegroundColor Green
$CscExe = Join-Path $env:WINDIR "Microsoft.NET\Framework64\v4.0.30319\csc.exe"
if (-not (Test-Path $CscExe)) {
    $CscExe = Join-Path $env:WINDIR "Microsoft.NET\Framework\v4.0.30319\csc.exe"
}
New-Item -ItemType Directory -Force -Path "build" | Out-Null
& $CscExe /nologo /target:winexe /optimize+ /platform:anycpu `
    /win32icon:"assets\clango.ico" `
    /out:"build\Uninstall Clango.exe" `
    /reference:System.dll /reference:System.Drawing.dll /reference:System.Windows.Forms.dll `
    "Windows\uninstaller.cs"
if ($LASTEXITCODE -ne 0) {
    throw "Failed to compile Uninstall Clango.exe"
}

Write-Host "[Clango] Building single-file installer dist\ClangoSetup.exe..." -ForegroundColor Green
& $PyInstallerExe `
    --noconfirm `
    --onefile `
    --windowed `
    --name ClangoSetup `
    --icon "assets\clango.ico" `
    --add-data "assets;assets" `
    --add-data "Windows\ui;Windows\ui" `
    --add-data "dist\Clango.exe;payload" `
    --add-data "build\Uninstall Clango.exe;payload" `
    --paths "Windows" `
    --hidden-import "webview.platforms.edgechromium" `
    --hidden-import "clr_loader" `
    --hidden-import "certifi" `
    --distpath "dist" `
    "Windows\installer.py"

foreach ($f in @("dist\Clango.exe", "dist\ClangoSetup.exe")) {
    if (Test-Path $f) {
        $SizeMB = [math]::Round((Get-Item $f).Length / 1MB, 2)
        Write-Host "[Clango] Ready: $f ($SizeMB MB)" -ForegroundColor Green
    } else {
        throw "Build failed: $f not found."
    }
}
