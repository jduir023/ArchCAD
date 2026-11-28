@echo off
cd /d "C:\Program Files (x86)\Windows Kits\10\App Certification Kit"
echo RESET_START %DATE% %TIME%
appcert.exe reset
echo RESET_EXIT %ERRORLEVEL% %TIME%
echo TEST_START %TIME%
appcert.exe test -appxpackagepath "F:\Free_apps\ArchCAD\dist\DennCad_1.0.1.0_x64.msix" -reportoutputpath "F:\Free_apps\ArchCAD\packaging\wack\DennCad-1.0.1.0-wack-denntech.xml"
echo TEST_EXIT %ERRORLEVEL% %TIME%
echo END %DATE% %TIME%
