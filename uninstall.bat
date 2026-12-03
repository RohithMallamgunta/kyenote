@echo off
setlocal EnableExtensions
title Kyenote uninstall

rem Uninstall removes Kyenote and ALL user data (history, recordings, name,
rem settings, dictionary, snippets, saved Sarvam key), so a reinstall starts
rem setup from scratch. Downloaded offline models are optional (asked below).
set "QUIET=0"
set "MODE=DELETE"
set "MODELS=DELETE"
if /i "%~1"=="/quiet" (
  set "QUIET=1"
  set "MODE=DELETE"
  set "MODELS=DELETE"
)
if /i "%~1"=="/staged" goto staged

set "INSTALL=%~dp0"
if "%INSTALL:~-1%"=="\" set "INSTALL=%INSTALL:~0,-1%"

if "%QUIET%"=="1" goto after_prompts
rem Launched from Kyenote's Settings, which already asked: /app DELETE|KEEP (models)
if /i "%~1"=="/app" (
  set "QUIET=1"
  if /i "%~2"=="KEEP" set "MODELS=KEEP"
  goto after_prompts
)

rem The uninstall window (same choices, a confirmation, then a progress bar).
rem "uninstall.bat /console" skips the window and asks here instead.
if /i "%~1"=="/console" goto console_prompts
if not exist "%INSTALL%\scripts\uninstall_gui.ps1" goto console_prompts
set "TEMPBAT=%TEMP%\kyenote-uninstall.bat"
set "TEMPGUI=%TEMP%\kyenote-uninstall-gui.ps1"
copy /y "%~f0" "%TEMPBAT%" >nul
copy /y "%INSTALL%\scripts\uninstall_gui.ps1" "%TEMPGUI%" >nul
if not exist "%TEMPBAT%" goto console_prompts
if not exist "%TEMPGUI%" goto console_prompts
set "KYENOTE_GUI_MARKER=%TEMP%\kyenote-uninstall-gui.shown"
if exist "%KYENOTE_GUI_MARKER%" del /q "%KYENOTE_GUI_MARKER%" >nul 2>&1
pushd "%TEMP%"
powershell -NoProfile -ExecutionPolicy Bypass -STA -File "%TEMPGUI%" -Install "%INSTALL%" -StagedBat "%TEMPBAT%"
set "GUIRC=%ERRORLEVEL%"
popd
rem No marker plus an error means the window never opened: ask here instead.
set "GUISHOWN=0"
if exist "%KYENOTE_GUI_MARKER%" set "GUISHOWN=1"
if exist "%KYENOTE_GUI_MARKER%" del /q "%KYENOTE_GUI_MARKER%" >nul 2>&1
set "KYENOTE_GUI_MARKER="
if %GUIRC% GEQ 10 goto gui_failed
if "%GUISHOWN%"=="1" exit /b %GUIRC%
if %GUIRC% EQU 0 exit /b 0
:gui_failed
echo The uninstall window couldn't open. Continuing here.

:console_prompts

echo This will uninstall Kyenote from:
echo   %INSTALL%
echo.
echo It also deletes all your Kyenote data on this PC: history, recordings,
echo your name, settings, dictionary, snippets and the saved Sarvam key.
echo The next install starts setup from the beginning.
echo System Python and files outside this folder will not be touched.
echo.
set "CONFIRM="
where choice >nul 2>&1
if errorlevel 1 goto confirm_type
choice /C YN /N /M "Uninstall Kyenote? [Y/N] "
if errorlevel 2 exit /b 0
if errorlevel 1 goto ask_models
exit /b 0

:confirm_type
set /p CONFIRM=Uninstall Kyenote? [Y/N] 
if /i "%CONFIRM%"=="Y" goto ask_models
if /i "%CONFIRM%"=="YES" goto ask_models
echo Uninstall cancelled.
exit /b 0

:ask_models
echo.
echo Downloaded offline models (Faster-Whisper, Piper voices) can be large.
where choice >nul 2>&1
if errorlevel 1 goto models_type
choice /C YN /N /M "Also delete downloaded offline models? [Y/N] "
if errorlevel 2 set "MODELS=KEEP" & goto after_prompts
set "MODELS=DELETE"
goto after_prompts

:models_type
set "MODANS=Y"
set /p MODANS=Also delete downloaded offline models? [Y/N] (default Y) 
if /i "%MODANS%"=="N" set "MODELS=KEEP"
if /i "%MODANS%"=="NO" set "MODELS=KEEP"

:after_prompts
if not defined MODE set "MODE=DELETE"
if not defined MODELS set "MODELS=DELETE"

rem Copy this script to %TEMP% and re-launch so the install folder can be deleted.
set "TEMPBAT=%TEMP%\kyenote-uninstall.bat"
copy /y "%~f0" "%TEMPBAT%" >nul
if not exist "%TEMPBAT%" (
  echo Could not copy the uninstaller to a temp folder.
  if "%QUIET%"=="0" pause
  exit /b 1
)
"%TEMPBAT%" /staged "%INSTALL%" "%MODE%" "%QUIET%" "%MODELS%"
exit /b %ERRORLEVEL%

:staged
set "INSTALL=%~2"
set "MODE=%~3"
set "QUIET=%~4"
set "MODELS=%~5"
rem Optional 6th value from the uninstall window: KEEP or DELETE the saved Sarvam key.
set "KEY=%~6"
if not defined MODELS set "MODELS=DELETE"
if not defined INSTALL (
  echo Missing install folder.
  if not "%QUIET%"=="1" pause
  exit /b 1
)
if "%INSTALL:~-1%"=="\" set "INSTALL=%INSTALL:~0,-1%"
if not defined MODE set "MODE=DELETE"

set "PLAN=%TEMP%\kyenote-unplan.txt"
if exist "%PLAN%" del /f /q "%PLAN%" >nul 2>&1

set "PIPPY=%INSTALL%\.venv\Scripts\python.exe"
if not exist "%PIPPY%" set "PIPPY=%INSTALL%\.python\tools\python.exe"
set "DELCRED="
if /i "%MODE%"=="DELETE" set "DELCRED=--delete-credentials"
if /i "%KEY%"=="KEEP" set "DELCRED="
if /i "%KEY%"=="DELETE" set "DELCRED=--delete-credentials"
set "KEEPMOD="
if /i "%MODELS%"=="KEEP" set "KEEPMOD=--keep-models"
if exist "%PIPPY%" (
  pushd "%INSTALL%"
  "%PIPPY%" -m kyenote.uninstall --install "%INSTALL%" --write-plan "%PLAN%" %DELCRED% %KEEPMOD%
  popd
)
if not exist "%PLAN%" call :write_fallback_plan

echo.
echo Stopping Kyenote if it is running...
for /f "usebackq tokens=1,* delims==" %%A in ("%PLAN%") do (
  if /i "%%A"=="PID" (
    echo   ending process %%B
    taskkill /PID %%B /F >nul 2>&1
  )
)
call :kill_fallback
ping -n 2 127.0.0.1 >nul 2>&1

echo Removing shortcuts and startup entry...
reg delete "HKCU\Software\Microsoft\Windows\CurrentVersion\Run" /v Kyenote /f >nul 2>&1
if not errorlevel 1 echo   removed Start with Windows registry entry

for /f "usebackq tokens=1,* delims==" %%A in ("%PLAN%") do (
  if /i "%%A"=="SHORTCUT" if exist "%%B" (
    del /f /q "%%B" >nul 2>&1
    echo   removed shortcut: %%B
  )
)
if exist "%APPDATA%\Microsoft\Windows\Start Menu\Programs\Kyenote.lnk" (
  del /f /q "%APPDATA%\Microsoft\Windows\Start Menu\Programs\Kyenote.lnk" >nul 2>&1
  echo   removed Start menu shortcut
)
if exist "%USERPROFILE%\Desktop\Kyenote.lnk" (
  del /f /q "%USERPROFILE%\Desktop\Kyenote.lnk" >nul 2>&1
  echo   removed desktop shortcut
)
rem Setup puts the desktop shortcut in the real Desktop folder, which OneDrive can move.
powershell -NoProfile -NonInteractive -ExecutionPolicy Bypass -Command "try { $d = [Environment]::GetFolderPath('Desktop'); if ($d) { $l = Join-Path $d 'Kyenote.lnk'; if (Test-Path -LiteralPath $l) { Remove-Item -LiteralPath $l -Force; '  removed desktop shortcut' } } } catch {}" <nul 2>nul
if exist "%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\Kyenote.lnk" (
  del /f /q "%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\Kyenote.lnk" >nul 2>&1
  echo   removed Startup folder shortcut
)

reg delete "HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\Kyenote" /f >nul 2>&1
if not errorlevel 1 echo   removed uninstall registry entry

if /i "%MODE%"=="DELETE" (
  echo Removing user data...
  for /f "usebackq tokens=1,* delims==" %%A in ("%PLAN%") do (
    if /i "%%A"=="DATA" if exist "%%B" (
      rmdir /s /q "%%B" >nul 2>&1
      if exist "%%B" del /f /q "%%B" >nul 2>&1
      if exist "%%B" (echo   could not fully delete %%B) else (echo   removed data: %%B)
    )
    if /i "%%A"=="RECORDINGS" if exist "%%B" (
      rmdir /s /q "%%B" >nul 2>&1
      if exist "%%B" (echo   could not fully delete %%B) else (echo   removed recordings: %%B)
    )
  )
  if /i not "%KEY%"=="KEEP" (
    cmdkey /delete:Kyenote >nul 2>&1
    cmdkey /delete:sarvam_api_key@Kyenote >nul 2>&1
    echo   removed the saved Sarvam key from Credential Manager
  ) else (
    echo   kept the saved Sarvam key
  )
) else (
  echo User data was kept.
  if /i "%KEY%"=="DELETE" (
    cmdkey /delete:Kyenote >nul 2>&1
    cmdkey /delete:sarvam_api_key@Kyenote >nul 2>&1
    echo   removed the saved Sarvam key from Credential Manager
  )
)

echo Removing the install folder...
rmdir /s /q "%INSTALL%" >nul 2>&1
if exist "%INSTALL%" (
  ping -n 3 127.0.0.1 >nul 2>&1
  rmdir /s /q "%INSTALL%" >nul 2>&1
)
if exist "%INSTALL%" (
  echo   Could not delete "%INSTALL%". Close any open files in that folder and delete it yourself.
) else (
  echo   removed install folder: %INSTALL%
)

echo.
echo Kyenote has been uninstalled.
if /i "%MODELS%"=="KEEP" echo Downloaded offline models were kept in %LOCALAPPDATA%\Kyenote\models.
if exist "%PLAN%" del /f /q "%PLAN%" >nul 2>&1
if "%QUIET%"=="0" pause
exit /b 0

:write_fallback_plan
(
  echo INSTALL=%INSTALL%
  echo SHORTCUT=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Kyenote.lnk
  echo SHORTCUT=%USERPROFILE%\Desktop\Kyenote.lnk
  echo SHORTCUT=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\Kyenote.lnk
  echo RUN_VALUE=Kyenote
  echo UNINSTALL_KEY=Software\Microsoft\Windows\CurrentVersion\Uninstall\Kyenote
) > "%PLAN%"
if /i "%MODE%"=="DELETE" if defined LOCALAPPDATA if /i not "%MODELS%"=="KEEP" echo DATA=%LOCALAPPDATA%\Kyenote>> "%PLAN%"
if /i "%MODE%"=="DELETE" if defined LOCALAPPDATA if /i "%MODELS%"=="KEEP" (
  for /f "delims=" %%F in ('dir /b /a "%LOCALAPPDATA%\Kyenote" 2^>nul') do (
    if /i not "%%F"=="models" echo DATA=%LOCALAPPDATA%\Kyenote\%%F>> "%PLAN%"
  )
)
exit /b 0

:kill_fallback
rem Only python.exe / pythonw.exe whose path is under this install's .venv or .python.
if not defined INSTALL exit /b 0
powershell -NoProfile -ExecutionPolicy Bypass -Command "$install=[IO.Path]::GetFullPath($env:INSTALL); $roots=@([IO.Path]::GetFullPath((Join-Path $install '.venv')), [IO.Path]::GetFullPath((Join-Path $install '.python'))); Get-CimInstance Win32_Process | Where-Object { $_.Name -match '^pythonw?\.exe$' -and $_.ExecutablePath } | ForEach-Object { $full=[IO.Path]::GetFullPath($_.ExecutablePath); foreach ($r in $roots) { $prefix=$r.TrimEnd('\')+'\'; if ($full.StartsWith($prefix, [StringComparison]::OrdinalIgnoreCase)) { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue } } }"
exit /b 0
