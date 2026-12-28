# Bouwt Query-Overzicht.exe (console, onefile) met PyInstaller.
Set-Location $PSScriptRoot
$py = "C:/Users/100289/AppData/Local/Programs/Python/Python312/python.exe"
& $py -m PyInstaller --noconfirm --onefile --console `
    --name "Query-Overzicht" `
    "queryoverzicht.py"
if ($LASTEXITCODE -ne 0) { Write-Error "PyInstaller-build mislukte."; exit 1 }
Write-Output "Klaar: dist\Query-Overzicht.exe"
