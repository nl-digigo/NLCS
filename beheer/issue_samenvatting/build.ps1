# build.ps1 - Bouw de issue-samenvatting-tool tot één console-.exe:
#     dist\Issue-Samenvatting.exe
#
# CLI (zelfde subcommando's als github_issues.py):
#     Issue-Samenvatting.exe fetch --states OPEN
#     Issue-Samenvatting.exe request-code
#     Issue-Samenvatting.exe poll --device-code <code> --states OPEN
#     Issue-Samenvatting.exe filter --milestones "A,B" --label "X"
#     Issue-Samenvatting.exe build --out "<pad.html>"
#
# De issue-samenvattingen (per issue probleem/oplossing) schrijft Claude; de .exe
# doet het ophalen (login), filteren en het bouwen van de HTML.
# Gebruik (vanuit deze map):  .\build.ps1

$ErrorActionPreference = "Stop"

$py = "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe"
if (-not (Test-Path $py)) { Write-Error "Python niet gevonden op $py." }

& $py -m pip install --quiet --upgrade pyinstaller requests
if ($LASTEXITCODE -ne 0) { Write-Error "pip install mislukte." }

$name = "Issue-Samenvatting"
Remove-Item -Recurse -Force build, "$name.spec" -ErrorAction SilentlyContinue
Remove-Item -Force "dist\$name.exe" -ErrorAction SilentlyContinue

& $py -m PyInstaller --onefile --name $name github_issues.py
if ($LASTEXITCODE -ne 0) { Write-Error "PyInstaller-build mislukte." }

Remove-Item -Recurse -Force build, "$name.spec", __pycache__ -ErrorAction SilentlyContinue
Write-Host "Klaar: dist\$name.exe" -ForegroundColor Green
