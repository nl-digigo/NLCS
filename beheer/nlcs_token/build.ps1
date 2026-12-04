# build.ps1 - Bouw het gedeelde token-setup-programma tot één console-.exe:
#     dist\NLCS-Token.exe
#
# Zet de Laces-tokens per omgeving klaar in de Windows Credential Manager:
#     NLCS-Token.exe set    --env test        (vraagt Token-ID + secret, verborgen)
#     NLCS-Token.exe set    --env live --key <id>
#     NLCS-Token.exe list
#     NLCS-Token.exe delete --env test
#     NLCS-Token.exe detect --endpoint "<link>"
#
# nlcs_cred.py is ook de gedeelde module die de andere tools importeren.
# Gebruik (vanuit deze map):  .\build.ps1

$ErrorActionPreference = "Stop"

$py = "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe"
if (-not (Test-Path $py)) { Write-Error "Python niet gevonden op $py." }

& $py -m pip install --quiet --upgrade pyinstaller
if ($LASTEXITCODE -ne 0) { Write-Error "pip install mislukte." }

$name = "NLCS-Token"
Remove-Item -Recurse -Force build, "$name.spec" -ErrorAction SilentlyContinue
Remove-Item -Force "dist\$name.exe" -ErrorAction SilentlyContinue

& $py -m PyInstaller --onefile --name $name nlcs_cred.py
if ($LASTEXITCODE -ne 0) { Write-Error "PyInstaller-build mislukte." }

Remove-Item -Recurse -Force build, "$name.spec", __pycache__ -ErrorAction SilentlyContinue
Write-Host "Klaar: dist\$name.exe" -ForegroundColor Green
