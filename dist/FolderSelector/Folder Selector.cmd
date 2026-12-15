@echo off
rem Folder Selector - portable. Starts the app from this folder; nothing is installed.
start "" "%~dp0runtime\pythonw.exe" -E -s "%~dp0app\app.py" %*
