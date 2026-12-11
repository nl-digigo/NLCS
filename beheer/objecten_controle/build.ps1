# build.ps1 - Bouw de objecten-controle tot een console-.exe:
#   dist\Objecten-Controle.exe
#
# De tool hergebruikt de controles (ot_compare) en de HTML-opbouw (ot_html +
# ot_assets) uit de zustermap objectentabellen_changelog/. Die wordt met --paths
# op het zoekpad gezet en als hidden-imports meegebundeld (geen kopie).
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

Remove-Item -Recurse -Force build, "Objecten-Controle.spec" -ErrorAction SilentlyContinue
Remove-Item -Force "dist\Objecten-Controle.exe" -ErrorAction SilentlyContinue

& $py -m PyInstaller `
    --onefile `
    --name Objecten-Controle `
    --paths "..\objectentabellen_changelog" `
    --hidden-import ot_compare `
    --hidden-import ot_html `
    --hidden-import ot_assets `
    --hidden-import openpyxl `
    objecten_controle.py
if ($LASTEXITCODE -ne 0) { Write-Error "PyInstaller-build mislukte." }

Remove-Item -Recurse -Force build, "Objecten-Controle.spec", __pycache__ -ErrorAction SilentlyContinue
Write-Host "Klaar: dist\Objecten-Controle.exe" -ForegroundColor Green
