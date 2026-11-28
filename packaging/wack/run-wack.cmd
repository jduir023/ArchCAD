@echo off
cd /d "C:\Program Files (x86)\Windows Kits\10\App Certification Kit"
echo START %DATE% %TIME%
appcert.exe test -appxpackagepath "F:\Free_apps\ArchCAD\dist\DennCad_1.0.1.0_x64.msix" -reportoutputpath "F:\Free_apps\ArchCAD\packaging\wack\DennCad-1.0.1.0-wack.xml"
echo EXIT %ERRORLEVEL%
echo END %DATE% %TIME%
