# build.ps1 - Bouw de tabelstijl-tool tot één console-.exe:
#     dist\Tabelstijl.exe
#
# CLI (zelfde argumenten als tabelstijl.py):
#     Tabelstijl.exe list
#     Tabelstijl.exe overview --out "<docs>\beheer\tabelstijlen-overzicht.html"
#     Tabelstijl.exe apply --file "<md>" --heading "<kop>" --style tabel3
#     Tabelstijl.exe apply --file "<md>" --all --style tabel3
#     Tabelstijl.exe apply --dir "<map>" --style tabel3
#
# Gebruik (vanuit deze map):  .\build.ps1

$ErrorActionPreference = "Stop"

$py = "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe"
if (-not (Test-Path $py)) { Write-Error "Python niet gevonden op $py." }

& $py -m pip install --quiet --upgrade pyinstaller
if ($LASTEXITCODE -ne 0) { Write-Error "pip install mislukte." }

$name = "Tabelstijl"
Remove-Item -Recurse -Force build, "$name.spec" -ErrorAction SilentlyContinue
Remove-Item -Force "dist\$name.exe" -ErrorAction SilentlyContinue

& $py -m PyInstaller --onefile --name $name tabelstijl.py
if ($LASTEXITCODE -ne 0) { Write-Error "PyInstaller-build mislukte." }

Remove-Item -Recurse -Force build, "$name.spec", __pycache__ -ErrorAction SilentlyContinue
Write-Host "Klaar: dist\$name.exe" -ForegroundColor Green
