# build.ps1 - Bouw de NLCS-querytool tot één console-.exe:
#     dist\NLCS-Query.exe
#
# Subcommando's (zie nlcs_query.py): <onderwerp> (11 tabellen), all-objects,
# objecten --hoofdgroep <HG>, lin. Login via de Windows-kluis (nlcs_cred).
# (.pat gaat incrementeel via de aparte pat-generator-tool.)
#
# Gebruik (vanuit deze map):  .\build.ps1

$ErrorActionPreference = "Stop"

$py = "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe"
if (-not (Test-Path $py)) { Write-Error "Python niet gevonden op $py." }

& $py -m pip install --quiet --upgrade pyinstaller
if ($LASTEXITCODE -ne 0) { Write-Error "pip install mislukte." }

$name = "NLCS-Query"
Remove-Item -Recurse -Force build, "$name.spec" -ErrorAction SilentlyContinue
Remove-Item -Force "dist\$name.exe" -ErrorAction SilentlyContinue

& $py -m PyInstaller --onefile --name $name `
    --paths "..\nlcs_token" `
    --hidden-import nlcs_sparql --hidden-import nlcs_cred `
    nlcs_query.py
if ($LASTEXITCODE -ne 0) { Write-Error "PyInstaller-build mislukte." }

Remove-Item -Recurse -Force build, "$name.spec", __pycache__ -ErrorAction SilentlyContinue
Write-Host "Klaar: dist\$name.exe" -ForegroundColor Green
