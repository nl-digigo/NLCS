# build.ps1 - Bouw de changelog-GUI (rode C-familie) tot één .exe:
#   dist\NLCS-Changelog.exe      (rode C)  - objecten/symbolen/lijntypes/
#                                             arceringen + Controles + Overzicht
#
# De vroegere Mapping-Changelog-GUI (blauwe C: classificatie-pagina + BGT-/GWSW-
# mapping + GWSW-URI-check) is OPGEHEVEN en vervangen door console-skills:
#   - /viewer-bgt-mapping, /viewer-gwsw-mapping, /check-gwsw-uri  ->
#     beheer/nlcs_mapping_changelog/NLCS-Mapping-Changelog.exe
#   - de classificatie-pagina -> /viewer-classificatie (beheer/nlcs_mapping,
#     subcommando 'viewer', ook met --from-csv voor een bestaande CSV).
# De engine-modules (bgt_changelog, gwsw_check, gen_classificatie_html, ...)
# blijven hier en worden door die console-tools ONGEWIJZIGD hergebruikt.
#
# Gebruik (vanuit deze map):
#     powershell -ExecutionPolicy Bypass -File .\build.ps1
#
# config-nlcs.json wordt naast de .exe aangemaakt.

$ErrorActionPreference = "Stop"

$py = "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe"
if (-not (Test-Path $py)) {
    Write-Error "Python niet gevonden op $py. Pas het pad in build.ps1 aan."
}

& $py -m pip install --quiet --upgrade pyinstaller openpyxl pillow
if ($LASTEXITCODE -ne 0) { Write-Error "pip install mislukte." }

# Prototype-HTML dat gen_classificatie_html.py als sjabloon leest (classificatie-
# pagina). Zonder --add-data vindt de .exe het niet.
$dataArgs = @()
if (Test-Path "classificatie-prototype.html") {
    $dataArgs = @("--add-data", "classificatie-prototype.html;.")
}

# Alleen nog de NLCS-Changelog-GUI (de Mapping-Changelog is vervangen door
# console-skills, zie de kop van dit bestand).
$targets = @(
    @{ name = "NLCS-Changelog";    entry = "main_nlcs.py";    icon = "C-red.ico";  rdf = $false }
)

foreach ($t in $targets) {
    Remove-Item -Recurse -Force build, "$($t.name).spec" -ErrorAction SilentlyContinue
    Remove-Item -Force "dist\$($t.name).exe" -ErrorAction SilentlyContinue

    $iconArgs = @()
    if (Test-Path $t.icon) { $iconArgs = @("--icon", $t.icon, "--add-data", "$($t.icon);.") }

    $rdfArgs = @()
    if ($t.rdf) { $rdfArgs = @("--collect-all", "rdflib", "--copy-metadata", "rdflib") }

    & $py -m PyInstaller `
        --onefile `
        --windowed `
        --name $t.name `
        --hidden-import openpyxl `
        @iconArgs `
        @dataArgs `
        @rdfArgs `
        $t.entry
    if ($LASTEXITCODE -ne 0) { Write-Error "PyInstaller-build van $($t.name) mislukte." }

    Remove-Item -Recurse -Force build, "$($t.name).spec", __pycache__ -ErrorAction SilentlyContinue
    Write-Host "Klaar: dist\$($t.name).exe" -ForegroundColor Green
}

Write-Host ""
Write-Host "NLCS-Changelog-GUI gebouwd in dist\." -ForegroundColor Green
