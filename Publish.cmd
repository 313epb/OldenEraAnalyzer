@echo off
cd /d "%~dp0" || exit /b 1
python -B build_portable.py %*
if errorlevel 1 (pause & exit /b 1)
