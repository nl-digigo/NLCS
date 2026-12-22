# build.ps1 - Bouw de NLCS Objectgericht-publicatie-querytool tot één console-.exe:
#     dist\NLCS-Object-Query.exe
#
# Subcommando's:
#     NLCS-Object-Query.exe config                 (maakt/print nlcs-object-publicaties.md)
#     NLCS-Object-Query.exe vocabulaire   [--out-dir <map>] [--version 5-0] [--endpoint <url>]
#     NLCS-Object-Query.exe concepten     ...
#     NLCS-Object-Query.exe kenmerken     ...
#     NLCS-Object-Query.exe domeinwaarden ...
#     NLCS-Object-Query.exe all           ...
#
# De gedeelde kluis-/SPARQL-modules (beheer\nlcs_token\nlcs_sparql.py + nlcs_cred.py)
# worden meegebundeld. Gebruik (vanuit deze map):  .\build.ps1

$ErrorActionPreference = "Stop"

$py = "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe"
if (-not (Test-Path $py)) { Write-Error "Python niet gevonden op $py." }

& $py -m pip install --quiet --upgrade pyinstaller
if ($LASTEXITCODE -ne 0) { Write-Error "pip install mislukte." }

$name = "NLCS-Object-Query"
Remove-Item -Recurse -Force build, "$name.spec" -ErrorAction SilentlyContinue
Remove-Item -Force "dist\$name.exe" -ErrorAction SilentlyContinue

& $py -m PyInstaller --onefile --name $name `
    --paths "..\nlcs_token" `
    --hidden-import nlcs_sparql --hidden-import nlcs_cred `
    nlcs_object_query.py
if ($LASTEXITCODE -ne 0) { Write-Error "PyInstaller-build mislukte." }

Remove-Item -Recurse -Force build, "$name.spec", __pycache__ -ErrorAction SilentlyContinue
Write-Host "Klaar: dist\$name.exe" -ForegroundColor Green
