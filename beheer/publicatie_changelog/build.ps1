# Bouwt Publicatie-Changelog.exe (console). Vergelijkt twee NLCS-publicaties (TTL).
# Gebruik (vanuit deze map):  .\build.ps1
$ErrorActionPreference = "Stop"
$py = "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe"
if (-not (Test-Path $py)) { Write-Error "Python niet gevonden op $py." }
Set-Location -Path $PSScriptRoot

& $py -m pip install --quiet --upgrade pyinstaller rdflib
if ($LASTEXITCODE -ne 0) { Write-Error "pip install mislukte." }

Remove-Item -Recurse -Force build, "Publicatie-Changelog.spec", __pycache__ `
    -ErrorAction SilentlyContinue
Remove-Item -Force "dist\Publicatie-Changelog.exe" -ErrorAction SilentlyContinue

& $py -m PyInstaller --noconfirm --onefile --console `
    --name "Publicatie-Changelog" `
    --collect-all rdflib `
    --copy-metadata rdflib `
    publicatie_changelog.py
if ($LASTEXITCODE -ne 0) { Write-Error "PyInstaller-build mislukte." }

Remove-Item -Recurse -Force build, "Publicatie-Changelog.spec", __pycache__ `
    -ErrorAction SilentlyContinue
Write-Host "OK: dist/Publicatie-Changelog.exe"
