# build.ps1 - Bouw de lijndiktes-overzicht-tool tot één console-.exe:
#     dist\Lijndiktes-Overzicht.exe
#
# CLI (zelfde argumenten als generate_lijndiktes.py):
#     Lijndiktes-Overzicht.exe --objectentabellen "<map>" [--output-dir "<map>"] [--output "<pad.html>"]
#
# Gebruik (vanuit deze map):
#     .\build.ps1
#
# Console-exe (geen --windowed) zodat de uitvoer (pad/aantallen) leesbaar is en
# door de skill kan worden opgevangen.

$ErrorActionPreference = "Stop"

$py = "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe"
if (-not (Test-Path $py)) { Write-Error "Python niet gevonden op $py." }

& $py -m pip install --quiet --upgrade pyinstaller
if ($LASTEXITCODE -ne 0) { Write-Error "pip install mislukte." }

$name = "Lijndiktes-Overzicht"
Remove-Item -Recurse -Force build, "$name.spec" -ErrorAction SilentlyContinue
Remove-Item -Force "dist\$name.exe" -ErrorAction SilentlyContinue

& $py -m PyInstaller --onefile --name $name generate_lijndiktes.py
if ($LASTEXITCODE -ne 0) { Write-Error "PyInstaller-build mislukte." }

Remove-Item -Recurse -Force build, "$name.spec", __pycache__ -ErrorAction SilentlyContinue
Write-Host "Klaar: dist\$name.exe" -ForegroundColor Green
