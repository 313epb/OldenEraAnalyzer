@echo off
cd /d "%~dp0" || exit /b 1
if not exist work mkdir work
python -u -B watch_publish.py >>work\publish.log 2>&1
