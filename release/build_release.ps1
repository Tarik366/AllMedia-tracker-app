# Medya Günlüğü — Windows Portable (.zip) & Kurulum (Setup .exe) Tek Tık Derleyici
param(
    [string]$OutputDir = "",
    [string]$AppVersion = "2.5.0"
)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"

$ReleaseDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$ProjectRoot = Split-Path -Parent $ReleaseDir
if (-not $OutputDir) {
    $OutputDir = Join-Path (Split-Path -Parent $ProjectRoot) "medya-takip-release"
}

$BuildTemp = Join-Path $env:TEMP "medya_gunlugu_build"
$DistDir = Join-Path $BuildTemp "dist"
$WorkDir = Join-Path $BuildTemp "work"
$IconPath = Join-Path $ReleaseDir "MedyaGunlugu.ico"
$SpecPath = Join-Path $ReleaseDir "MedyaGunlugu.spec"
$IssPath = Join-Path $ReleaseDir "MedyaGunlugu.iss"

Write-Host "=== Medya Gunlugu v$AppVersion Release Builder ===" -ForegroundColor Cyan
Write-Host "Proje  : $ProjectRoot"
Write-Host "Cikti  : $OutputDir"

# 1. Generate high-DPI .ico
Write-Host "`n[1/4] Uygulama ikonu uretiliyor..." -ForegroundColor Yellow
python (Join-Path $ReleaseDir "generate_icon.py") $IconPath
if ($LASTEXITCODE -ne 0) { throw "Ikon uretilemedi." }

# 2. Build standalone executable with PyInstaller
Write-Host "`n[2/4] PyInstaller ile bagimsiz Windows .exe derleniyor..." -ForegroundColor Yellow
if (Test-Path $BuildTemp) { Remove-Item -Recurse -Force $BuildTemp }
New-Item -ItemType Directory -Force -Path $DistDir, $WorkDir, $OutputDir | Out-Null

python -m PyInstaller --noconfirm --clean --distpath $DistDir --workpath $WorkDir $SpecPath
if ($LASTEXITCODE -ne 0) { throw "PyInstaller derlemesi basarisiz oldu. (pip install pyinstaller pywebview)" }

$BuiltAppDir = Join-Path $DistDir "MedyaGunlugu"
if (-not (Test-Path (Join-Path $BuiltAppDir "MedyaGunlugu.exe"))) {
    throw "MedyaGunlugu.exe olusturulamadi."
}

# 3. Package Portable folder + Portable ZIP
Write-Host "`n[3/4] Portable surum (klasor + .zip) hazirlaniyor..." -ForegroundColor Yellow
$PortableDir = Join-Path $OutputDir "MedyaGunlugu-Portable-Win64"
$PortableZip = Join-Path $OutputDir "MedyaGunlugu-Portable-Win64.zip"

if (Test-Path $PortableDir) { Remove-Item -Recurse -Force $PortableDir }
if (Test-Path $PortableZip) { Remove-Item -Force $PortableZip }

Copy-Item -Recurse -Force $BuiltAppDir $PortableDir

# Mark portable mode so all DB/covers/plugins/logs stay right inside Portable\data\
Set-Content -Path (Join-Path $PortableDir "portable.flag") -Value "portable=1" -Encoding ASCII

# Add 1-click Widget launcher (no black console window)
$WidgetVbs = @'
Set WshShell = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
curDir = fso.GetParentFolderName(WScript.ScriptFullName)
WshShell.CurrentDirectory = curDir
WshShell.Run """" & curDir & "\MedyaGunlugu.exe"" --widget", 0, False
'@
Set-Content -Path (Join-Path $PortableDir "Widget_Baslat.vbs") -Value $WidgetVbs -Encoding ASCII

$ReadmePortable = @"
Medya Gunlugu v$AppVersion (Portable Windows 64-bit)
====================================================
- Python kurulumu GEREKTIRMEZ.
- Baslatmak icin: MedyaGunlugu.exe dosyasina cift tiklayin.
- Masaustu Widget icin: Widget_Baslat.vbs dosyasina cift tiklayin (veya uygulama icinden Widget butonuna basin).
- Tum verileriniz (veritabani, kapaklar, eklentiler, loglar) bu klasordeki 'data\' altinda saklanir.
  Klasoru istediginiz yere (USB / baska disk) tasiyabilirsiniz.
"@
Set-Content -Path (Join-Path $PortableDir "OKU_BENI.txt") -Value $ReadmePortable -Encoding UTF8

Add-Type -AssemblyName System.IO.Compression.FileSystem
[System.IO.Compression.ZipFile]::CreateFromDirectory($PortableDir, $PortableZip, [System.IO.Compression.CompressionLevel]::Optimal, $true)
Write-Host "  -> Hazir: $PortableZip" -ForegroundColor Green

# 4. Build Setup Installer .exe via Inno Setup 6
Write-Host "`n[4/4] Kurulum sihirbazi (Setup .exe) hazirlaniyor..." -ForegroundColor Yellow
$IsccCandidates = @(
    (Get-Command iscc -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source),
    "C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
    "C:\Program Files\Inno Setup 6\ISCC.exe",
    (Join-Path $env:LOCALAPPDATA "Programs\Inno Setup 6\ISCC.exe")
) | Where-Object { $_ -and (Test-Path $_) }

$IsccExe = $IsccCandidates | Select-Object -First 1
if ($IsccExe) {
    & $IsccExe "/DSourceDir=$BuiltAppDir" "/DOutputDir=$OutputDir" "/DAppVersion=$AppVersion" $IssPath
    if ($LASTEXITCODE -ne 0) { throw "Inno Setup derlemesi basarisiz oldu." }
    $SetupExe = Join-Path $OutputDir "MedyaGunlugu-Setup-Win64.exe"
    Write-Host "  -> Hazir: $SetupExe" -ForegroundColor Green
} else {
    Write-Warning "Inno Setup 6 (ISCC.exe) bulunamadi. Setup .exe uretmek icin 'winget install JRSoftware.InnoSetup' kurup scripti tekrar calistirabilir veya GitHub Actions'i kullanabilirsiniz."
}

# Cleanup temp build folder
Remove-Item -Recurse -Force $BuildTemp -ErrorAction SilentlyContinue

Write-Host "`n=== Release Ciktilari ($OutputDir) ===" -ForegroundColor Cyan
Get-ChildItem -Path $OutputDir | Select-Object Name, @{N="SizeMB";E={if($_.PSIsContainer){"DIR"}else{[math]::Round($_.Length/1MB,2)}}} | Format-Table -AutoSize
