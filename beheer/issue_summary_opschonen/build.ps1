# build.ps1 - Bouw de issue-summary-opschoon-tool tot één console-.exe:
#     dist\Issue-Summary-Opschonen.exe
#
# CLI (zelfde argumenten als opschonen.py):
#     Issue-Summary-Opschonen.exe --file "<index.html>" [--dry-run]
#     Issue-Summary-Opschonen.exe --dir  "<docs-map>"  [--dry-run]
#
# Gebruik (vanuit deze map):  .\build.ps1

$ErrorActionPreference = "Stop"

$py = "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe"
if (-not (Test-Path $py)) { Write-Error "Python niet gevonden op $py." }

& $py -m pip install --quiet --upgrade pyinstaller
if ($LASTEXITCODE -ne 0) { Write-Error "pip install mislukte." }

$name = "Issue-Summary-Opschonen"
Remove-Item -Recurse -Force build, "$name.spec" -ErrorAction SilentlyContinue
Remove-Item -Force "dist\$name.exe" -ErrorAction SilentlyContinue

& $py -m PyInstaller --onefile --name $name opschonen.py
if ($LASTEXITCODE -ne 0) { Write-Error "PyInstaller-build mislukte." }

Remove-Item -Recurse -Force build, "$name.spec", __pycache__ -ErrorAction SilentlyContinue
Write-Host "Klaar: dist\$name.exe" -ForegroundColor Green
