@echo off
cd /d "%~dp0" || exit /b 1
if not exist work mkdir work
type nul >work\stop-publish
