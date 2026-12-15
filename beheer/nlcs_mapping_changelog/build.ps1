# build.ps1 - Bouw de mapping-pagina-tool tot één console-.exe:
#     dist\NLCS-Mapping-Changelog.exe
#
# Subcommando's (zie nlcs_mapping_changelog.py): bgt, gwsw, gwsw-check.
# Hergebruikt de engine uit ..\objectentabellen_changelog (bgt_changelog,
# gwsw_check, ot_compare, ot_html, ...) ONGEWIJZIGD. gwsw-check leest een TTL
# met rdflib; de Excel-uitvoer gebruikt openpyxl.
# check-gwsw-uri.locaties blijft los naast de exe (map erboven).
#
# Gebruik (vanuit deze map):  .\build.ps1

$ErrorActionPreference = "Stop"

$py = "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe"
if (-not (Test-Path $py)) { Write-Error "Python niet gevonden op $py." }

& $py -m pip install --quiet --upgrade pyinstaller rdflib openpyxl
if ($LASTEXITCODE -ne 0) { Write-Error "pip install mislukte." }

$name = "NLCS-Mapping-Changelog"
Remove-Item -Recurse -Force build, "$name.spec" -ErrorAction SilentlyContinue
Remove-Item -Force "dist\$name.exe" -ErrorAction SilentlyContinue

& $py -m PyInstaller --onefile --console --name $name `
    --paths "..\objectentabellen_changelog" `
    --hidden-import bgt_changelog `
    --hidden-import gwsw_check `
    --hidden-import ot_compare --hidden-import ot_html `
    --hidden-import ot_config --hidden-import ot_assets `
    --collect-all rdflib --copy-metadata rdflib `
    nlcs_mapping_changelog.py
if ($LASTEXITCODE -ne 0) { Write-Error "PyInstaller-build mislukte." }

Remove-Item -Recurse -Force build, "$name.spec", __pycache__ -ErrorAction SilentlyContinue
Write-Host "Klaar: dist\$name.exe" -ForegroundColor Green
