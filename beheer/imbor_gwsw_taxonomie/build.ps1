# build.ps1 - Bouw de GWSW-in-IMBOR-tool tot één console-.exe:
#     dist\GWSW-in-IMBOR.exe
#
# Leest de IMBOR-kern-2025-TTL (rdflib) en queryt de classificatie-RI voor de
# NLCS-rioleringsclassificatie-overlap (login uit de Windows-kluis via nlcs_sparql /
# nlcs_cred). Schrijft een CSV + een zelfstandige HTML-taxonomie. Het
# taxonomie-gwsw-in-imbor.locaties-bestand blijft los naast de exe (map erboven).
#
# Gebruik (vanuit deze map):  .\build.ps1

$ErrorActionPreference = "Stop"
$py = "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe"
if (-not (Test-Path $py)) { Write-Error "Python niet gevonden op $py." }
Set-Location -Path $PSScriptRoot

& $py -m pip install --quiet --upgrade pyinstaller rdflib
if ($LASTEXITCODE -ne 0) { Write-Error "pip install mislukte." }

$name = "GWSW-in-IMBOR"
Remove-Item -Recurse -Force build, "$name.spec", __pycache__ -ErrorAction SilentlyContinue
Remove-Item -Force "dist\$name.exe" -ErrorAction SilentlyContinue

& $py -m PyInstaller --noconfirm --onefile --console --name $name `
    --paths "..\nlcs_token" `
    --hidden-import nlcs_sparql --hidden-import nlcs_cred `
    --collect-all rdflib --copy-metadata rdflib `
    imbor_gwsw.py
if ($LASTEXITCODE -ne 0) { Write-Error "PyInstaller-build mislukte." }

Remove-Item -Recurse -Force build, "$name.spec", __pycache__ -ErrorAction SilentlyContinue
Write-Host "Klaar: dist\$name.exe" -ForegroundColor Green
