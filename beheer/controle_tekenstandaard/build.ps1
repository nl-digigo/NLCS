# build.ps1 - Bouw de tekenstandaard-controle tot een console-.exe:
#   dist\Controle-Tekenstandaard.exe
#
# De tool hergebruikt de controles (ot_compare) en de HTML-opbouw (ot_html +
# ot_assets) uit de zustermap objectentabellen_changelog/. Die wordt met --paths
# op het zoekpad gezet en als hidden-imports meegebundeld (geen kopie). ot_gui
# wordt NIET meegenomen (zou tkinter meetrekken); de profielen staan inline.
#
# Gebruik (vanuit deze map):
#     & .\build.ps1

$ErrorActionPreference = "Stop"

$py = "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe"
if (-not (Test-Path $py)) {
    Write-Error "Python niet gevonden op $py. Pas het pad in build.ps1 aan."
}

& $py -m pip install --quiet --upgrade pyinstaller openpyxl
if ($LASTEXITCODE -ne 0) { Write-Error "pip install mislukte." }

Remove-Item -Recurse -Force build, "Controle-Tekenstandaard.spec" -ErrorAction SilentlyContinue
Remove-Item -Force "dist\Controle-Tekenstandaard.exe" -ErrorAction SilentlyContinue

& $py -m PyInstaller `
    --onefile `
    --name Controle-Tekenstandaard `
    --paths "..\objectentabellen_changelog" `
    --hidden-import ot_compare `
    --hidden-import ot_html `
    --hidden-import ot_assets `
    --hidden-import openpyxl `
    controle_tekenstandaard.py
if ($LASTEXITCODE -ne 0) { Write-Error "PyInstaller-build mislukte." }

Remove-Item -Recurse -Force build, "Controle-Tekenstandaard.spec", __pycache__ -ErrorAction SilentlyContinue
Write-Host "Klaar: dist\Controle-Tekenstandaard.exe" -ForegroundColor Green
