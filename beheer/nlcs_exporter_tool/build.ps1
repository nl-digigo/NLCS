# build.ps1 - GUI opgeheven.
#
# De Mapping-Exporter-GUI (dist\Mapping-Exporter.exe, main_mapping.py / ex_gui.py)
# is opgevolgd door de CONSOLE-tool NLCS-Mapping.exe (beheer\nlcs_mapping\), met een
# skill per export:
#   /query-bgt              -> NLCS-Mapping.exe bgt
#   /query-gwsw-mapping     -> NLCS-Mapping.exe gwsw
#   /query-class            -> NLCS-Mapping.exe class   (GWSW via classificatie-RI)
#   /viewer-classificatie   -> NLCS-Mapping.exe viewer  (boom-pagina)
#
# De export-engine ex_core.py blijft hier staan en wordt ONGEWIJZIGD door
# beheer\nlcs_mapping\nlcs_mapping.py hergebruikt. ex_gui.py / main_mapping.py worden
# niet meer gebouwd. Bouw de console-tool met: beheer\nlcs_mapping\build.ps1
#
# (De eerdere NLCS-publicatie-export is al eerder vervangen door NLCS-Query.exe.)

Write-Host "De Mapping-Exporter-GUI is opgeheven. Bouw in plaats daarvan de console-tool:" -ForegroundColor Yellow
Write-Host "  cd ..\nlcs_mapping ; .\build.ps1   ->  dist\NLCS-Mapping.exe" -ForegroundColor Yellow
