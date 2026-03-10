@echo off
cd /d "%~dp0"
echo Starting bot...
echo.

REM Use Python Launcher (py) because `python` may be missing from PATH on Windows.
py bot.py

echo.
echo Bot process ended (exit code: %ERRORLEVEL%).
pause
