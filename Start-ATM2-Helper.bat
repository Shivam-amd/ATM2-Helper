@echo off
rem Starts the ATM2 Helper web UI and opens it in your browser. Keep this window open while using the tool.
cd /d "%~dp0"
where python >nul 2>nul
if %errorlevel%==0 (
    python ui\server.py
) else (
    py ui\server.py
)
pause
