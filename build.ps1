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

Write-Host "[Clango] Staging offline speech runtime & bundled English model pack (zero download for end users)..." -ForegroundColor Green
New-Item -ItemType Directory -Force -Path "build\speech_native", "build\speech_models" | Out-Null
Remove-Item -Force -ErrorAction SilentlyContinue "build\speech_native\*"
& $PythonExe -c "import shutil, importlib.util; from pathlib import Path; spec = importlib.util.find_spec('tinyasr'); d = Path(spec.origin).parent; hits = list(d.glob('_native*.pyd')) + list(d.glob('_native*.so')); assert hits, 'native speech runtime not found'; shutil.copy2(hits[0], Path('build/speech_native') / hits[0].name); print('Staged:', hits[0].name)"
& $PythonExe -c "import gzip, hashlib, requests; from pathlib import Path; out = Path('build/speech_models'); out.mkdir(parents=True, exist_ok=True); packs = [('clango-vad.bin', 'https://raw.githubusercontent.com/dkaraush/tinyasr/c2e03f26442ab2e4b9e14c3919a85eede2f86d84/models/silero_vad.onnx.gz', '4f4fd094f7d05a852d037c5c190c91fd2c0b87047f4f788da63ad7322e7fbc13'), ('clango-en-pack.bin', 'https://raw.githubusercontent.com/dkaraush/tinyasr/c2e03f26442ab2e4b9e14c3919a85eede2f86d84/models/en-es-it-pt.tzf.gz', '7f2dcfcf16abd076769291aff538afa48ae08697c1ec69b90c7b9896f28b2e20')]; [print('Cached:', f) if (out/f).exists() and (out/f).stat().st_size > 100000 else (lambda b: (hashlib.sha256(b).hexdigest().lower()==s or (_ for _ in ()).throw(ValueError(f)), (out/f).write_bytes(gzip.decompress(b)), print('Bundled:', f)))(requests.get(u, timeout=120).content) for f,u,s in packs]"

Write-Host "[Clango] Building dist\Clango.exe (v1.3.0)..." -ForegroundColor Green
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
    --add-data "build\speech_native;speech_native" `
    --add-data "build\speech_models;speech_models" `
    --exclude-module "av" `
    --paths "Windows" `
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
