@echo off
REM Console launcher (errors visible). Shortcuts use Launch.vbs + pythonw.
cd /d "%~dp0"
set PYTHONPATH=%~dp0
set PYTHONIOENCODING=utf-8
set PYTHONUTF8=1
set PYTHONDONTWRITEBYTECODE=1
"%~dp0python\python.exe" "%~dp0main.py" %*
