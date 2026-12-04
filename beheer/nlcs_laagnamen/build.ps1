# build.ps1 - Bouw de nlcs-laagnamen-tool tot één console-.exe:
#     dist\NLCS-Laagnamen.exe
#
# CLI (zelfde argumenten als nlcs_laagnamen.py):
#     NLCS-Laagnamen.exe hoofdgroepen    --endpoint "<publicatielink>"
#     NLCS-Laagnamen.exe laagnamen       --endpoint "<publicatielink>" --hoofdgroep AL [--out out.csv]
#     NLCS-Laagnamen.exe objectsymbolen  --endpoint "<publicatielink>" --hoofdgroep VH [--out tree.xlsx]
#
# Gebruik (vanuit deze map):  .\build.ps1

$ErrorActionPreference = "Stop"

$py = "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe"
if (-not (Test-Path $py)) { Write-Error "Python niet gevonden op $py." }

& $py -m pip install --quiet --upgrade pyinstaller openpyxl
if ($LASTEXITCODE -ne 0) { Write-Error "pip install mislukte." }

$name = "NLCS-Laagnamen"
Remove-Item -Recurse -Force build, "$name.spec" -ErrorAction SilentlyContinue
Remove-Item -Force "dist\$name.exe" -ErrorAction SilentlyContinue

& $py -m PyInstaller --onefile --name $name --paths "..\nlcs_token" `
    --hidden-import nlcs_cred --collect-all openpyxl nlcs_laagnamen.py
if ($LASTEXITCODE -ne 0) { Write-Error "PyInstaller-build mislukte." }

Remove-Item -Recurse -Force build, "$name.spec", __pycache__ -ErrorAction SilentlyContinue
Write-Host "Klaar: dist\$name.exe" -ForegroundColor Green
