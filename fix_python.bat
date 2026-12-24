@echo off
chcp 936 >nul
setlocal
cd /d "%~dp0"
set "PY=.venv\Scripts\python.exe"

if not exist "%PY%" goto repair
for %%F in ("%PY%") do if %%~zF NEQ 0 goto ok

:repair
set "BASE="
for /f "tokens=2 delims==" %%a in ('findstr /b /c:"home = " ".venv\pyvenv.cfg"') do set "BASE=%%a"
if defined BASE set "BASE=%BASE: =%"
if not defined BASE set "BASE=C:\Python313"
if not exist "%BASE%\python.exe" (
  echo [x] Base interpreter not found: %BASE%
  exit /b 1
)
copy /y "%BASE%\python.exe" "%PY%" >nul
echo [ok] Restored python.exe from %BASE%
goto ok

:ok
"%PY%" %*
