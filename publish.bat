@echo off
rem Publish your reading notes (see publish.py for what it does).
rem Extra arguments pass through, e.g.  publish.bat 2026-12-19   or   publish.bat --no-push
cd /d "%~dp0"
where py >nul 2>nul
if %errorlevel%==0 (
  py -3 publish.py %*
) else (
  python publish.py %*
)
pause
