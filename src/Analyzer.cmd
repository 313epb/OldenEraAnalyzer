@echo off
cd /d "%~dp0"
python analyzer.py
if errorlevel 1 pause
