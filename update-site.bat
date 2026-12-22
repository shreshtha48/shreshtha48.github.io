@echo off
rem Uploads every change in this folder to GitHub. The site rebuilds a minute or two later.
cd /d "%~dp0"
git add -A
git diff --cached --quiet
if errorlevel 1 (
  git commit -q -m "Update site"
) else (
  echo No new changes to commit.
)
git push
if errorlevel 1 (
  echo.
  echo The upload didn't go through; the message above says why.
  pause & exit /b 1
)
echo.
echo Uploaded. The site rebuilds in a minute or two: https://shreshtha48.github.io
pause
