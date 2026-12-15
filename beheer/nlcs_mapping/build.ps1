# build.ps1 - Bouw de NLCS-mapping/classificatie-tool tot één console-.exe:
#     dist\NLCS-Mapping.exe
#
# Subcommando's (zie nlcs_mapping.py): bgt, gwsw, class, viewer.
# Hergebruikt ex_core (../nlcs_exporter_tool), gen_classificatie_html
# (../objectentabellen_changelog) en de kluis-login nlcs_sparql (../nlcs_token).
# De <skill>.endpoints-bestanden blijven los naast de exe (map erboven).
#
# Gebruik (vanuit deze map):  .\build.ps1

$ErrorActionPreference = "Stop"

$py = "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe"
if (-not (Test-Path $py)) { Write-Error "Python niet gevonden op $py." }

& $py -m pip install --quiet --upgrade pyinstaller
if ($LASTEXITCODE -ne 0) { Write-Error "pip install mislukte." }

$name = "NLCS-Mapping"
Remove-Item -Recurse -Force build, "$name.spec" -ErrorAction SilentlyContinue
Remove-Item -Force "dist\$name.exe" -ErrorAction SilentlyContinue

& $py -m PyInstaller --onefile --name $name `
    --paths "..\nlcs_exporter_tool" `
    --paths "..\objectentabellen_changelog" `
    --paths "..\nlcs_token" `
    --hidden-import ex_core `
    --hidden-import gen_classificatie_html `
    --hidden-import nlcs_sparql --hidden-import nlcs_cred `
    --hidden-import requests `
    --add-data "..\objectentabellen_changelog\classificatie-prototype.html;." `
    nlcs_mapping.py
if ($LASTEXITCODE -ne 0) { Write-Error "PyInstaller-build mislukte." }

Remove-Item -Recurse -Force build, "$name.spec", __pycache__ -ErrorAction SilentlyContinue
Write-Host "Klaar: dist\$name.exe" -ForegroundColor Green
