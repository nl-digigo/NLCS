# build.ps1 - Bouw de NLCS PAT-Generator tot een losse .exe
#
# Gebruik (vanuit deze map):
#     powershell -ExecutionPolicy Bypass -File .\build.ps1
#
# Resultaat: dist\NLCS-PAT-Generator.exe (dubbelklikbaar, geen console).
# Bundelt de arceringen-query, het endpoint-config, het centrale versiebestand en de
# token-kluismodules (nlcs_sparql + nlcs_cred) mee.

$ErrorActionPreference = "Stop"

$py = "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe"
if (-not (Test-Path $py)) {
    Write-Error "Python niet gevonden op $py. Pas het pad in build.ps1 aan."
}

& $py -m pip install --quiet --upgrade pyinstaller
if ($LASTEXITCODE -ne 0) { Write-Error "pip install mislukte." }

# Mee te bundelen bestanden
$query = Join-Path $PSScriptRoot "..\generateLIN-PATfiles\resources\retrieveArceringInfo.rq"
$query = [System.IO.Path]::GetFullPath($query)
if (-not (Test-Path $query)) { Write-Error "retrieveArceringInfo.rq niet gevonden op $query" }

$versies = Join-Path $PSScriptRoot "..\versies\huidige-versies.txt"
$versies = [System.IO.Path]::GetFullPath($versies)
if (-not (Test-Path $versies)) { Write-Error "huidige-versies.txt niet gevonden op $versies" }

$sparql = Join-Path $PSScriptRoot "..\nlcs_token\nlcs_sparql.py"
$sparql = [System.IO.Path]::GetFullPath($sparql)
if (-not (Test-Path $sparql)) { Write-Error "nlcs_sparql.py niet gevonden op $sparql" }

$cred = Join-Path $PSScriptRoot "..\nlcs_token\nlcs_cred.py"
$cred = [System.IO.Path]::GetFullPath($cred)
if (-not (Test-Path $cred)) { Write-Error "nlcs_cred.py niet gevonden op $cred" }

if (-not (Test-Path (Join-Path $PSScriptRoot "pat-endpoint.txt"))) {
    Write-Error "pat-endpoint.txt niet gevonden naast build.ps1"
}

# Oude build opruimen
Remove-Item -Recurse -Force build, "NLCS-PAT-Generator.spec", __pycache__ -ErrorAction SilentlyContinue
Remove-Item -Force "dist\NLCS-PAT-Generator.exe" -ErrorAction SilentlyContinue

$iconArgs = @()
if (Test-Path "M-red.ico") { $iconArgs = @("--icon", "M-red.ico") }
elseif (Test-Path "geel.ico") { $iconArgs = @("--icon", "geel.ico") }

# De kluismodules worden als ECHTE modules meegenomen (niet als losse data-bestanden),
# zodat `import nlcs_sparql` / `import nlcs_cred` in de exe de JUISTE versie uit
# ..\nlcs_token pakt en niet een verouderde kopie elders op het zoekpad.
$tokenDir = [System.IO.Path]::GetFullPath((Join-Path $PSScriptRoot "..\nlcs_token"))

& $py -m PyInstaller `
    --onefile `
    --windowed `
    --name "NLCS-PAT-Generator" `
    --add-data "$query;." `
    --add-data "pat-endpoint.txt;." `
    --add-data "$versies;." `
    --paths "$tokenDir" `
    --hidden-import nlcs_sparql `
    --hidden-import nlcs_cred `
    @iconArgs `
    main.py
if ($LASTEXITCODE -ne 0) { Write-Error "PyInstaller-build mislukte." }

Remove-Item -Recurse -Force build, "NLCS-PAT-Generator.spec", __pycache__ -ErrorAction SilentlyContinue

Write-Host ""
Write-Host "Klaar. De executable staat in:  dist\NLCS-PAT-Generator.exe" -ForegroundColor Green
