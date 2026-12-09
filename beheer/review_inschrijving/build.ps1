# Bouwt Review-Inschrijving.exe (console, stdlib-only).
$ErrorActionPreference = "Stop"
$py = "C:/Users/100289/AppData/Local/Programs/Python/Python312/python.exe"
Set-Location -Path $PSScriptRoot

& $py -m pip install --quiet --upgrade pyinstaller | Out-Null

& $py -m PyInstaller --noconfirm --onefile --console `
    --name Review-Inschrijving `
    review_inschrijving.py | Out-Null

Write-Host "OK: dist/Review-Inschrijving.exe"
