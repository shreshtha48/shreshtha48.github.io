@echo off
rem One-time set-up: connects this folder to github.com/shreshtha48/shreshtha48.github.io
rem and uploads the site. Safe to run again if something goes wrong part-way.
cd /d "%~dp0"

where git >nul 2>nul
if errorlevel 1 (
  echo Git isn't installed, or Windows can't find it. Install it from https://git-scm.com and run this again.
  pause & exit /b 1
)

rem The daily-update workflow has to live in .github\workflows
if exist pages.yml (
  if not exist .github\workflows mkdir .github\workflows
  move /y pages.yml .github\workflows\pages.yml >nul
)

if not exist .git git init -b main
git remote get-url origin >nul 2>nul || git remote add origin https://github.com/shreshtha48/shreshtha48.github.io.git

rem Use your personal name and email for this site, and sign in to GitHub as shreshtha48 (this folder only)
git config user.name "Shreshtha Modi"
git config user.email "modishreshtha48@gmail.com"
git config credential.username shreshtha48

echo.
echo Getting what's already on GitHub...
git fetch origin
if errorlevel 1 (
  echo Couldn't reach GitHub. Check your internet connection and run this again.
  pause & exit /b 1
)
git reset -q origin/main

git add -A
git commit -q -m "New website"
echo.
echo Uploading. If a GitHub sign-in window opens, sign in as shreshtha48.
git push -u origin main
if errorlevel 1 (
  echo.
  echo The upload didn't go through; the message above says why.
  echo If it says permission denied for another account, open Windows Credential Manager,
  echo go to Windows Credentials, remove the entry for git:https://github.com, and run this again.
  pause & exit /b 1
)
echo.
echo Done. The site builds in a minute or two: https://shreshtha48.github.io
echo You can watch it under the Actions tab: https://github.com/shreshtha48/shreshtha48.github.io/actions
pause
