@echo off
REM Starts WoodMiles with a console window, so any error message stays visible.
cd /d "%~dp0"
"runtime\python.exe" "app\woodmiles_desktop.py"
echo.
echo WoodMiles has closed. If an error is shown above, send it to the developer.
pause
