@echo off
cd /d "%~dp0"
set "PY=.venv\Scripts\python.exe"
set "PYW=.venv\Scripts\pythonw.exe"
if not exist "%PY%" (
  set "PY=.python\tools\python.exe"
  set "PYW=.python\tools\pythonw.exe"
)
if not exist "%PY%" (
  echo Kyenote is not set up yet. Run setup.bat first.
  pause & exit /b 1
)
if not exist "%PYW%" set "PYW=%PY%"
if /i "%~1"=="debug" (
  rem run.bat debug  -> keeps a console open so you can see errors
  "%PY%" -m kyenote
  pause
  exit /b
)
start "" "%PYW%" -m kyenote
