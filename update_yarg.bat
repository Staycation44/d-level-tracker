@echo off
rem Double-click to run the YARG Update to check song cache/library csv and write the YARG-specific spreadsheet
rem For Task Scheduler, run "python -m d_level yarg" with this folder as "Start in"
cd /d "%~dp0"
where py >nul 2>nul
if %errorlevel%==0 (
    py -3 -m d_level yarg %*
) else (
    python -m d_level yarg %*
)
echo.
pause
