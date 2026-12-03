# build.ps1 - Bouw de definitie-toevoegen-tool tot één console-.exe:
#     dist\Definitie-Toevoegen.exe
#
# CLI (zelfde argumenten als definitie_toevoegen.py):
#     Definitie-Toevoegen.exe scan --file "<md>" [--central "<pad>"]
#     Definitie-Toevoegen.exe add  --term "..." --definition "..." --file "<md>" ...
#
# Gebruik (vanuit deze map):  .\build.ps1

$ErrorActionPreference = "Stop"

$py = "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe"
if (-not (Test-Path $py)) { Write-Error "Python niet gevonden op $py." }

& $py -m pip install --quiet --upgrade pyinstaller
if ($LASTEXITCODE -ne 0) { Write-Error "pip install mislukte." }

$name = "Definitie-Toevoegen"
Remove-Item -Recurse -Force build, "$name.spec" -ErrorAction SilentlyContinue
Remove-Item -Force "dist\$name.exe" -ErrorAction SilentlyContinue

& $py -m PyInstaller --onefile --name $name definitie_toevoegen.py
if ($LASTEXITCODE -ne 0) { Write-Error "PyInstaller-build mislukte." }

Remove-Item -Recurse -Force build, "$name.spec", __pycache__ -ErrorAction SilentlyContinue
Write-Host "Klaar: dist\$name.exe" -ForegroundColor Green
