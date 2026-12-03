@echo off
setlocal EnableExtensions
cd /d "%~dp0"
echo === Kyenote setup ===
if not exist "requirements.txt" (
  echo Put setup.bat inside the unzipped Kyenote folder, next to requirements.txt.
  pause & exit /b 1
)

rem The setup window (progress bars, then Run Kyenote or Close). It runs this same
rem file with /console in the background. "setup.bat /console" skips the window.
if /i "%~1"=="/console" goto console
if not exist "scripts\setup_gui.ps1" goto console
echo Opening the Kyenote setup window...
rem The window drops a marker file once it is on screen. No marker plus an error
rem means it never opened (for example a broken .NET), so install here instead.
set "KYENOTE_GUI_MARKER=%TEMP%\kyenote-setup-gui.shown"
if exist "%KYENOTE_GUI_MARKER%" del /q "%KYENOTE_GUI_MARKER%" >nul 2>&1
powershell -NoProfile -ExecutionPolicy Bypass -STA -File "scripts\setup_gui.ps1" -Root "%CD%"
set "GUIRC=%ERRORLEVEL%"
set "GUISHOWN=0"
if exist "%KYENOTE_GUI_MARKER%" set "GUISHOWN=1"
if exist "%KYENOTE_GUI_MARKER%" del /q "%KYENOTE_GUI_MARKER%" >nul 2>&1
set "KYENOTE_GUI_MARKER="
if %GUIRC% GEQ 10 goto gui_failed
if "%GUISHOWN%"=="1" exit /b %GUIRC%
if %GUIRC% EQU 0 exit /b 0
:gui_failed
echo The setup window couldn't open. Installing here instead.

:console

set "PY=.python\tools\python.exe"
set "PYZIP=%TEMP%\kyenote-python-3.12.8.zip"
set "PYURL=https://www.nuget.org/api/v2/package/python/3.12.8"

if exist "%PY%" (
  "%PY%" -c "import sys,venv,ensurepip; raise SystemExit(0 if sys.version_info[:2]==(3,12) else 1)" >nul 2>&1
  if not errorlevel 1 goto havepy
  echo The private Python in .python looks broken. Downloading a fresh copy...
)

echo Downloading Python 3.12.8...
if exist "%PYZIP%" del /f /q "%PYZIP%"
powershell -NoProfile -ExecutionPolicy Bypass -Command "[Net.ServicePointManager]::SecurityProtocol='Tls12'; Invoke-WebRequest -UseBasicParsing '%PYURL%' -OutFile '%PYZIP%'"
call :zipok
if defined ZIPOK goto unpack

echo Download via PowerShell failed, trying curl...
if exist "%PYZIP%" del /f /q "%PYZIP%"
curl.exe -L --fail --output "%PYZIP%" "%PYURL%"
call :zipok
if not defined ZIPOK (
  echo Could not download Python. Check your internet connection and run setup.bat again.
  pause & exit /b 1
)

:unpack
echo Unpacking Python into .python...
if exist ".python" rmdir /s /q ".python"
mkdir ".python"
tar -xf "%PYZIP%" -C ".python" 2>nul
if not exist "%PY%" (
  powershell -NoProfile -Command "Expand-Archive -LiteralPath '%PYZIP%' -DestinationPath '.python' -Force"
)
if not exist "%PY%" (
  echo Could not unpack Python. Delete the .python folder and run setup.bat again.
  pause & exit /b 1
)
del /f /q "%PYZIP%" >nul 2>&1

:havepy
if exist ".venv\Scripts\python.exe" goto instpkgs

echo Creating virtual environment...
"%PY%" -m venv .venv
if exist ".venv\Scripts\python.exe" goto instpkgs

echo Installing packages into the private Python instead.
"%PY%" -m ensurepip --upgrade
if errorlevel 1 (
  echo Could not set up pip. Delete the .python folder and run setup.bat again.
  pause & exit /b 1
)

:instpkgs
set "PIPPY=.venv\Scripts\python.exe"
if not exist "%PIPPY%" set "PIPPY=.python\tools\python.exe"
echo Updating pip...
"%PIPPY%" -m pip install --upgrade pip --disable-pip-version-check --progress-bar off -q
if exist "scripts\install_progress.py" (
  "%PIPPY%" scripts\install_progress.py requirements.txt
) else (
  "%PIPPY%" -m pip install -r requirements.txt --disable-pip-version-check --progress-bar off -q
)
if errorlevel 1 (
  echo Package install failed. If the path is very long, move this folder to C:\Kyenote and run setup.bat again.
  pause & exit /b 1
)
call :verify
if errorlevel 1 (
  pause & exit /b 1
)
echo Registering Kyenote in the Start menu...
call :register
echo.
echo Done. Double-click run.bat
if not "%KYENOTE_PROGRESS_LINES%"=="1" pause
exit /b 0

:verify
rem Make sure Kyenote can load everything it needs, so run.bat never fails silently.
rem A folder left half-deleted by an uninstall can make pip think packages are present.
echo Checking the install...
"%PIPPY%" -c "import PySide6.QtWidgets, PySide6.QtNetwork, numpy, httpx, websockets, keyring, sounddevice, kyenote.app"
if not errorlevel 1 (
  echo   All Kyenote components load.
  exit /b 0
)
echo Some components did not load. Reinstalling them...
"%PIPPY%" -m pip install --force-reinstall --no-cache-dir -r requirements.txt --disable-pip-version-check --progress-bar off -q
"%PIPPY%" -c "import PySide6.QtWidgets, PySide6.QtNetwork, numpy, httpx, websockets, keyring, sounddevice, kyenote.app"
if errorlevel 1 (
  echo Kyenote still cannot load its components. The error is shown above.
  echo Delete the .venv and .python folders in this folder and run setup.bat again.
  exit /b 1
)
echo   Repaired. All Kyenote components load.
exit /b 0

:zipok
set "ZIPOK="
if not exist "%PYZIP%" exit /b 1
for %%A in ("%PYZIP%") do set "ZIPSIZE=%%~zA"
if not defined ZIPSIZE exit /b 1
if %ZIPSIZE% LSS 1000000 exit /b 1
set "ZIPOK=1"
exit /b 0

:register
rem Per-user Add/Remove Programs entry and Start menu shortcut.
rem Failures are ignored so registration never fails the install.
rem Do not walk the install folder for size: .venv and .python hold tens of
rem thousands of files, and a recursive scan can stall for minutes when this
rem script is run with stdin redirected (the setup window).
set "INSTALL=%CD%"
if "%INSTALL:~-1%"=="\" set "INSTALL=%INSTALL:~0,-1%"
set "UNKEY=HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\Kyenote"
set "UNBAT=%INSTALL%\uninstall.bat"
reg add "%UNKEY%" /f >nul 2>&1
reg add "%UNKEY%" /v DisplayName /t REG_SZ /d "Kyenote" /f >nul 2>&1
reg add "%UNKEY%" /v DisplayVersion /t REG_SZ /d "1.0.0" /f >nul 2>&1
reg add "%UNKEY%" /v Publisher /t REG_SZ /d "Rohith Mallamgunta" /f >nul 2>&1
reg add "%UNKEY%" /v InstallLocation /t REG_SZ /d "%INSTALL%" /f >nul 2>&1
reg add "%UNKEY%" /v UninstallString /t REG_SZ /d "\"%UNBAT%\"" /f >nul 2>&1
reg add "%UNKEY%" /v QuietUninstallString /t REG_SZ /d "\"%UNBAT%\" /quiet" /f >nul 2>&1
reg add "%UNKEY%" /v NoModify /t REG_DWORD /d 1 /f >nul 2>&1
reg add "%UNKEY%" /v NoRepair /t REG_DWORD /d 1 /f >nul 2>&1
if exist "%INSTALL%\assets\logo\kyenote.ico" (
  reg add "%UNKEY%" /v DisplayIcon /t REG_SZ /d "%INSTALL%\assets\logo\kyenote.ico" /f >nul 2>&1
)
rem Fixed estimate (~512 MB) for Add/Remove Programs; do not recurse the folder.
set "SIZEKB=524288"
reg add "%UNKEY%" /v EstimatedSize /t REG_DWORD /d %SIZEKB% /f >nul 2>&1
rem Shortcuts and startup. The setup window sets KYENOTE_SKIP_SHORTCUTS=1 and does these
rem itself once the user has ticked or unticked its four checkboxes (Start menu, desktop,
rem start when I sign in, run now). A console install ("setup.bat /console") gets the
rem defaults: Start menu and desktop shortcuts, and start when I sign in to Windows.
if "%KYENOTE_SKIP_SHORTCUTS%"=="1" exit /b 0
call :shortcuts 1 1
echo Turning on: start Kyenote when I sign in to Windows...
"%PIPPY%" -m kyenote.install_options --startup on
exit /b 0

:shortcuts
rem %1 = Start menu (1/0), %2 = desktop (1/0). Timed child process (8 s), no inherited
rem stdin, so a hung WScript.Shell call cannot stall the installer. [char]34 builds the
rem quotes inside PowerShell, so cmd never sees nested double quotes.
set "KYENOTE_SC_START=%~1"
set "KYENOTE_SC_DESK=%~2"
powershell -NoProfile -NonInteractive -ExecutionPolicy Bypass -Command "try { $q = [char]34; $psi = New-Object System.Diagnostics.ProcessStartInfo; $psi.FileName = Join-Path $PSHOME 'powershell.exe'; $psi.Arguments = '-NoProfile -NonInteractive -ExecutionPolicy Bypass -STA -File ' + $q + (Join-Path $env:INSTALL 'scripts\install_shortcuts.ps1') + $q + ' -Root ' + $q + $env:INSTALL + $q + ' -StartMenu ' + $env:KYENOTE_SC_START + ' -Desktop ' + $env:KYENOTE_SC_DESK; $psi.UseShellExecute = $false; $psi.CreateNoWindow = $true; $psi.RedirectStandardInput = $true; $psi.RedirectStandardOutput = $true; $psi.RedirectStandardError = $true; if ($env:INSTALL) { $psi.WorkingDirectory = $env:INSTALL }; $p = [Diagnostics.Process]::Start($psi); $p.StandardInput.Close(); if (-not $p.WaitForExit(8000)) { try { $p.Kill() } catch {} } } catch {}" <nul >nul 2>&1
set "KYENOTE_SC_START="
set "KYENOTE_SC_DESK="
exit /b 0
