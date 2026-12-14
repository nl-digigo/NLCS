# build.ps1 - Bouw de classificatie-RI taxonomie-tool tot één console-.exe:
#     dist\Riool-Taxonomie.exe
#
# Queryt de classificatie-RI (directe exactMatch + boom), leest de GWSW- en
# IMBOR-kern-2025-TTL (rdflib) en schrijft een HTML-objectenboom met GWSW/IMBOR-badges.
# Login uit de Windows-kluis (nlcs_sparql / nlcs_cred). Het taxonomie-riolering.locaties-
# bestand blijft los naast de exe (map erboven).
#
# Gebruik (vanuit deze map):  .\build.ps1

$ErrorActionPreference = "Stop"
$py = "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe"
if (-not (Test-Path $py)) { Write-Error "Python niet gevonden op $py." }
Set-Location -Path $PSScriptRoot

& $py -m pip install --quiet --upgrade pyinstaller rdflib
if ($LASTEXITCODE -ne 0) { Write-Error "pip install mislukte." }

$name = "Riool-Taxonomie"
Remove-Item -Recurse -Force build, "$name.spec", __pycache__ -ErrorAction SilentlyContinue
Remove-Item -Force "dist\$name.exe" -ErrorAction SilentlyContinue

& $py -m PyInstaller --noconfirm --onefile --console --name $name `
    --paths "..\nlcs_token" `
    --hidden-import nlcs_sparql --hidden-import nlcs_cred `
    --collect-all rdflib --copy-metadata rdflib `
    riool_taxonomie.py
if ($LASTEXITCODE -ne 0) { Write-Error "PyInstaller-build mislukte." }

Remove-Item -Recurse -Force build, "$name.spec", __pycache__ -ErrorAction SilentlyContinue
Write-Host "Klaar: dist\$name.exe" -ForegroundColor Green
