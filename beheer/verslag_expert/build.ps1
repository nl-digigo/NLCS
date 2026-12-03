# build.ps1 - Bouw de verslag-expert-tool tot TWEE console-.exe's:
#     dist\Verslag-Expert.exe    (JSON -> verslag-PDF; logo/skyline ingebed)
#     dist\Verslag-Comment.exe   (verslag-JSON -> GitHub-comments per issue)
#
# CLI:
#     Verslag-Expert.exe  --verslag "<json>" --out "<pdf>"
#     Verslag-Comment.exe post --verslag "<json>" --date JJJJ-MM-DD [--dry-run | --device-code ...]
#     Verslag-Comment.exe request-code
#
# Gebruik (vanuit deze map):  .\build.ps1

$ErrorActionPreference = "Stop"

$py = "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe"
if (-not (Test-Path $py)) { Write-Error "Python niet gevonden op $py." }

& $py -m pip install --quiet --upgrade pyinstaller requests
if ($LASTEXITCODE -ne 0) { Write-Error "pip install mislukte." }

# (naam, entrypoint, assets nodig?)
$targets = @(
    @{ name = "Verslag-Expert";  entry = "verslag_expert.py"; data = $true  },
    @{ name = "Verslag-Comment"; entry = "github_comment.py"; data = $false }
)

foreach ($t in $targets) {
    Remove-Item -Recurse -Force build, "$($t.name).spec" -ErrorAction SilentlyContinue
    Remove-Item -Force "dist\$($t.name).exe" -ErrorAction SilentlyContinue

    $dataArgs = @()
    if ($t.data) {
        $dataArgs = @("--add-data", "digigo-logo.png;.", "--add-data", "digigo-skyline.png;.")
    }

    & $py -m PyInstaller --onefile --name $t.name @dataArgs $t.entry
    if ($LASTEXITCODE -ne 0) { Write-Error "PyInstaller-build van $($t.name) mislukte." }

    Remove-Item -Recurse -Force build, "$($t.name).spec", __pycache__ -ErrorAction SilentlyContinue
    Write-Host "Klaar: dist\$($t.name).exe" -ForegroundColor Green
}
