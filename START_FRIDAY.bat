@echo off
cd /d "%~dp0"
title FRIDAY Assistant
echo Starting FRIDAY from: %cd%
echo This window is FRIDAY. Press Ctrl+C or say "stop Friday" to close it.
echo.
powershell -ExecutionPolicy Bypass -File "%~dp0stop_friday.ps1" -Quiet
python main.py
echo.
echo FRIDAY has stopped.
pause
