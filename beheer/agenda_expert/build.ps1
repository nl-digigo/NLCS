# build.ps1 - Bouw de agenda-expert-tool tot één console-.exe:
#     dist\Agenda-Expert.exe
#
# CLI (zelfde argumenten als agenda_expert.py):
#     Agenda-Expert.exe --agenda "<json>" --out "<pdf>" [--datum ... --locatie ...]
#
# Het digiGO-logo en de skyline-footer worden in de .exe ingebed (--add-data).
# Gebruik (vanuit deze map):  .\build.ps1

$ErrorActionPreference = "Stop"

$py = "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe"
if (-not (Test-Path $py)) { Write-Error "Python niet gevonden op $py." }

& $py -m pip install --quiet --upgrade pyinstaller
if ($LASTEXITCODE -ne 0) { Write-Error "pip install mislukte." }

$name = "Agenda-Expert"
Remove-Item -Recurse -Force build, "$name.spec" -ErrorAction SilentlyContinue
Remove-Item -Force "dist\$name.exe" -ErrorAction SilentlyContinue

& $py -m PyInstaller --onefile --name $name `
    --add-data "digigo-logo.png;." `
    --add-data "digigo-skyline.png;." `
    agenda_expert.py
if ($LASTEXITCODE -ne 0) { Write-Error "PyInstaller-build mislukte." }

Remove-Item -Recurse -Force build, "$name.spec", __pycache__ -ErrorAction SilentlyContinue
Write-Host "Klaar: dist\$name.exe" -ForegroundColor Green
