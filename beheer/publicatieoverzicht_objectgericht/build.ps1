# build.ps1 - Bouw de publicatieoverzicht-objectgericht-tool tot één console-.exe:
#     dist\Publicatieoverzicht-Objectgericht.exe
#
# De tool hergebruikt de engine (docs_overview / ot_html / ot_assets uit
# beheer\objectentabellen_changelog). Die map wordt via --paths meegegeven zodat
# PyInstaller die modules meebundelt.
#
# CLI:
#     Publicatieoverzicht-Objectgericht.exe [--docs "<docs-map>"] [--out "<uitvoer.html>"]
#         [--base-url ...] [--title ...] [--default-version 5.0]
#
# Gebruik (vanuit deze map):  .\build.ps1

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$py = "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe"
if (-not (Test-Path $py)) { Write-Error "Python niet gevonden op $py." }

& $py -m pip install --quiet --upgrade pyinstaller
if ($LASTEXITCODE -ne 0) { Write-Error "pip install mislukte." }

$name = "Publicatieoverzicht-Objectgericht"
$sib  = Resolve-Path "..\objectentabellen_changelog"
Remove-Item -Recurse -Force build, "$name.spec" -ErrorAction SilentlyContinue
Remove-Item -Force "dist\$name.exe" -ErrorAction SilentlyContinue

& $py -m PyInstaller --onefile --name $name `
    --paths "$sib" `
    --hidden-import ot_html --hidden-import docs_overview --hidden-import ot_assets `
    publicatieoverzicht_objectgericht.py
if ($LASTEXITCODE -ne 0) { Write-Error "PyInstaller-build mislukte." }

Remove-Item -Recurse -Force build, "$name.spec", __pycache__ -ErrorAction SilentlyContinue
Write-Host "Klaar: dist\$name.exe" -ForegroundColor Green
