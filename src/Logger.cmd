@echo off
cd /d "%~dp0"
python logger.py
if errorlevel 1 pause
