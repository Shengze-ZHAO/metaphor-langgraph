@echo off
setlocal
rem ============================================================
rem  Metaphor LangGraph Web Console - zero-proxy direct launcher
rem
rem  Opens web/index.html in an ISOLATED Chromium profile with
rem  the same-origin policy disabled, so the intranet vLLM hosts
rem  (192.168.0.194 / 192.168.0.213) are fetched directly by the
rem  page. No CORS block, no local proxy process needed.
rem
rem  The profile lives in %LOCALAPPDATA%\mlg-console-nocors and is
rem  used ONLY for this console - never browse other sites in the
rem  window it opens (same-origin protection is off there).
rem  Double-click this file to start; close the window when done.
rem ============================================================

set "PAGE=%~dp0index.html"
if not exist "%PAGE%" (
  echo [!] index.html not found next to this script.
  pause
  exit /b 1
)

set "BROWSER="
for %%P in (
  "%ProgramFiles%\Google\Chrome\Application\chrome.exe"
  "%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe"
  "%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"
  "%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"
  "%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"
) do (
  if not defined BROWSER if exist %%P set "BROWSER=%%~P"
)

if not defined BROWSER (
  echo [!] Google Chrome / Microsoft Edge not found.
  echo     Install either one, then run this script again.
  pause
  exit /b 1
)

set "PROFILE=%LOCALAPPDATA%\mlg-console-nocors"

start "" "%BROWSER%" ^
  --user-data-dir="%PROFILE%" ^
  --disable-web-security ^
  --disable-site-isolation-trials ^
  --no-first-run ^
  --no-default-browser-check ^
  "%PAGE%"

endlocal
exit /b 0
