# Build the Windows executable (one-folder distribution) with PyInstaller from the project venv.
# Usage (from the project root):  powershell -ExecutionPolicy Bypass -File tools\build_exe.ps1
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$py = Join-Path $root ".venv\Scripts\python.exe"
& $py tools\make_icon.py
& $py -m PyInstaller --noconfirm --clean --windowed `
    --name OpticalLabDesigner `
    --icon src\optlab\resources\app.ico `
    --add-data "src\optlab\resources;optlab\resources" `
    --add-data "src\optlab\catalog\data;optlab\catalog\data" `
    --collect-submodules optlab `
    --exclude-module tkinter --exclude-module PyQt5 --exclude-module PyQt6 --exclude-module IPython `
    --exclude-module pytest `
    --distpath dist --workpath build `
    packaging\launch.py
Copy-Item README.md, PHYSICS.md, REFERENCES.md, VALIDATION_REPORT.md dist\OpticalLabDesigner\ -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force dist\OpticalLabDesigner\examples | Out-Null
Copy-Item examples\*.olab dist\OpticalLabDesigner\examples\ -ErrorAction SilentlyContinue
Write-Host "Built dist\OpticalLabDesigner\OpticalLabDesigner.exe"
