@echo off
setlocal

set REPO_NAME=chronomed

where gh >nul 2>nul
if errorlevel 1 (
  echo GitHub CLI is not installed.
  echo Install it from https://cli.github.com/ and run this file again.
  pause
  exit /b 1
)

gh auth status >nul 2>nul
if errorlevel 1 (
  echo Sign in to GitHub in the browser window that opens.
  gh auth login --hostname github.com --web --git-protocol https
  if errorlevel 1 (
    echo GitHub login failed.
    pause
    exit /b 1
  )
)

git remote get-url origin >nul 2>nul
if errorlevel 1 (
  gh repo create %REPO_NAME% --public --source . --remote origin --push
) else (
  git push -u origin main
)

if errorlevel 1 (
  echo Publish failed.
  pause
  exit /b 1
)

echo.
echo Published successfully.
gh repo view --web
pause
