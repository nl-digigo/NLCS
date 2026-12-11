# build.ps1 - Bouw het controle-overzicht tot een console-.exe:
#   dist\Controle-Overzicht.exe
#
# Hergebruikt ot_html (+ ot_assets) uit de zustermap objectentabellen_changelog/
# voor de digiGO-shell en de controle-beschrijvingen (_D_*). Die map staat met
# --paths op het zoekpad en wordt als hidden-imports meegebundeld (geen kopie).
#
# Gebruik (vanuit deze map):
#     & .\build.ps1

$ErrorActionPreference = "Stop"

$py = "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe"
if (-not (Test-Path $py)) {
    Write-Error "Python niet gevonden op $py. Pas het pad in build.ps1 aan."
}

& $py -m pip install --quiet --upgrade pyinstaller
if ($LASTEXITCODE -ne 0) { Write-Error "pip install mislukte." }

Remove-Item -Recurse -Force build, "Controle-Overzicht.spec" -ErrorAction SilentlyContinue
Remove-Item -Force "dist\Controle-Overzicht.exe" -ErrorAction SilentlyContinue

& $py -m PyInstaller `
    --onefile `
    --name Controle-Overzicht `
    --paths "..\objectentabellen_changelog" `
    --hidden-import ot_html `
    --hidden-import ot_assets `
    --hidden-import ot_compare `
    controle_overzicht.py
if ($LASTEXITCODE -ne 0) { Write-Error "PyInstaller-build mislukte." }

Remove-Item -Recurse -Force build, "Controle-Overzicht.spec", __pycache__ -ErrorAction SilentlyContinue
Write-Host "Klaar: dist\Controle-Overzicht.exe" -ForegroundColor Green
