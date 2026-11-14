@echo off
rem Double-click to run the Clone Hero Update to check song cache/library csv and write the CH-specific spreadsheet
rem For Task Scheduler, run "python -m d_level clonehero" with this folder as "Start in"
cd /d "%~dp0"
where py >nul 2>nul
if %errorlevel%==0 (
    py -3 -m d_level clonehero %*
) else (
    python -m d_level clonehero %*
)
echo.
pause
