@echo off
rem Double-click to run the Rock Band 3 Update to check song cache/library csv and write the RB3 spreadsheet
rem must set path for your RB3 save folder in settings.py (RB3_SAVE_PATH) for this to work
cd /d "%~dp0"
where py >nul 2>nul
if %errorlevel%==0 (
    py -3 -m d_level rb3 %*
) else (
    python -m d_level rb3 %*
)
echo.
pause