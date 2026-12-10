@echo off
REM EBF deal bot -- launcher for Windows Task Scheduler.
REM First run installs what it needs, then every run just works.

cd /d "%~dp0"

if not exist "node_modules\playwright" (
  echo First run: installing Playwright. This happens once.
  call npm install playwright --no-fund --no-audit
  if errorlevel 1 goto failed
  call npx playwright install chromium
  if errorlevel 1 goto failed
)

node ebf-bot.mjs %*
if errorlevel 1 goto failed
exit /b 0

:failed
echo.
echo The bot did not finish. See bot.log in this folder.
exit /b 1
