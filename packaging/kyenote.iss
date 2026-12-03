; Kyenote-Setup.exe: one-file, per-user installer for the frozen Kyenote.exe (Inno Setup 6).
;
;   pyinstaller packaging/kyenote.spec --noconfirm      -> dist\Kyenote\Kyenote.exe
;   iscc packaging\kyenote.iss                          -> Kyenote-Setup.exe (repo root)
;   (Linux: packaging/build_setup.sh does both under wine.)
;
; Installs to %LOCALAPPDATA%\Programs\Kyenote with no admin prompt. The last page has the
; same four choices as setup.bat: Start menu shortcut, desktop shortcut, start when I sign in
; to Windows (Kyenote.exe --startup on|off: the same Run key + settings.json switch the app
; and setup.bat use), Run Kyenote now. Silent installs (/VERYSILENT) apply all of them except
; Run now; /NOSTARTMENU /NODESKTOP /NOSTARTUP untick one.
; The uninstaller (Settings -> Apps, or Kyenote's own Settings -> Uninstall) closes Kyenote,
; removes shortcuts and the sign-in entry, and asks before deleting %LOCALAPPDATA%\Kyenote
; (default: keep). /VERYSILENT uninstalls keep your data unless /DELETEDATA is given.

#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif
#ifndef DistDir
  #define DistDir "..\dist\Kyenote"
#endif
#ifndef OutDir
  #define OutDir ".."
#endif

[Setup]
AppId={{3BCB94FD-FDCA-4DE8-931B-62969ED2E306}
AppName=Kyenote
AppVersion={#AppVersion}
AppVerName=Kyenote {#AppVersion}
AppPublisher=Kyenote
AppComments=Dictate, edit by voice and listen, in any Windows app. Powered by Sarvam AI.
VersionInfoVersion={#AppVersion}
VersionInfoProductName=Kyenote
VersionInfoDescription=Kyenote Setup
DefaultDirName={localappdata}\Programs\Kyenote
DisableDirPage=yes
DisableProgramGroupPage=yes
DisableWelcomePage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
SetupIconFile=..\assets\logo\kyenote.ico
UninstallDisplayIcon={app}\Kyenote.exe
UninstallDisplayName=Kyenote
WizardStyle=modern
WizardImageFile=wizard-164.bmp,wizard-328.bmp
WizardSmallImageFile=wizard-small-55.bmp,wizard-small-110.bmp
OutputDir={#OutDir}
OutputBaseFilename=Kyenote-Setup
Compression=lzma2/max
SolidCompression=yes
CloseApplications=no
RestartApplications=no
SetupLogging=yes

[Messages]
SetupWindowTitle=Install %1
FinishedHeadingLabel=Kyenote is installed
FinishedLabelNoIcons=Choose what you'd like, then click Finish.
FinishedLabel=Choose what you'd like, then click Finish.
ClickFinish=
ConfirmUninstall=Remove Kyenote from this PC?%n%nYou'll be asked next whether to keep your settings, history and saved Sarvam key.

[Files]
Source: "{#DistDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
; Created during the install, then removed on Finish if their box is unticked.
Name: "{userprograms}\Kyenote"; Filename: "{app}\Kyenote.exe"; WorkingDir: "{app}"; IconFilename: "{app}\Kyenote.exe"; Comment: "Dictate, edit by voice and listen"; AppUserModelID: "Kyenote.App"
Name: "{userdesktop}\Kyenote"; Filename: "{app}\Kyenote.exe"; WorkingDir: "{app}"; IconFilename: "{app}\Kyenote.exe"; Comment: "Dictate, edit by voice and listen"; AppUserModelID: "Kyenote.App"

[UninstallDelete]
Type: filesandordirs; Name: "{app}"

[Code]
const
  RunKey = 'Software\Microsoft\Windows\CurrentVersion\Run';
  RunValue = 'Kyenote';

var
  OptStartMenu, OptDesktop, OptLogin, OptRunNow: TNewCheckBox;
  DeleteUserData: Boolean;

function HasParam(Name: String): Boolean;
var
  I: Integer;
begin
  Result := False;
  for I := 1 to ParamCount do
    if CompareText(ParamStr(I), Name) = 0 then
      Result := True;
end;

function MakeOption(Caption: String; Checked: Boolean): TNewCheckBox;
begin
  Result := TNewCheckBox.Create(WizardForm);
  Result.Parent := WizardForm.FinishedPage;
  Result.Caption := Caption;
  Result.Checked := Checked;
  Result.Height := ScaleY(22);
end;

procedure InitializeWizard;
begin
  OptStartMenu := MakeOption('Add Kyenote to the Start menu', not HasParam('/NOSTARTMENU'));
  OptDesktop := MakeOption('Add a desktop shortcut', not HasParam('/NODESKTOP'));
  OptLogin := MakeOption('Start Kyenote when I sign in to Windows', not HasParam('/NOSTARTUP'));
  OptRunNow := MakeOption('Run Kyenote now', True);
end;

procedure CurPageChanged(CurPageID: Integer);
var
  Top, Left, Width: Integer;
begin
  if CurPageID <> wpFinished then
    Exit;
  Left := WizardForm.FinishedLabel.Left;
  Width := WizardForm.FinishedLabel.Width;
  Top := WizardForm.FinishedLabel.Top + WizardForm.FinishedLabel.Height + ScaleY(16);
  OptStartMenu.SetBounds(Left, Top, Width, ScaleY(22));
  OptDesktop.SetBounds(Left, Top + ScaleY(28), Width, ScaleY(22));
  OptLogin.SetBounds(Left, Top + ScaleY(56), Width, ScaleY(22));
  OptRunNow.SetBounds(Left, Top + ScaleY(84), Width, ScaleY(22));
end;

procedure StopKyenote;
var
  ResultCode: Integer;
begin
  { Only processes named Kyenote.exe; a source install runs as pythonw.exe and is left alone. }
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /IM Kyenote.exe', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  StopKyenote;  { an update must be able to replace Kyenote.exe }
  Result := '';
end;

procedure ApplyChoices;
var
  Exe, Mode: String;
  ResultCode: Integer;
begin
  Exe := ExpandConstant('{app}\Kyenote.exe');
  if not OptStartMenu.Checked then
    DeleteFile(ExpandConstant('{userprograms}\Kyenote.lnk'));
  if not OptDesktop.Checked then
    DeleteFile(ExpandConstant('{userdesktop}\Kyenote.lnk'));
  if OptLogin.Checked then Mode := 'on' else Mode := 'off';
  { Same switch as setup.bat and Settings: Run key + settings.json start_with_windows. }
  if Exec(Exe, '--startup ' + Mode, ExpandConstant('{app}'), SW_HIDE, ewWaitUntilTerminated, ResultCode) and (ResultCode = 0) then
    Log('Start when I sign in: ' + Mode)
  else begin
    Log('Kyenote.exe --startup ' + Mode + ' failed (' + IntToStr(ResultCode) + '); writing the Run key directly');
    if OptLogin.Checked then
      RegWriteStringValue(HKEY_CURRENT_USER, RunKey, RunValue, '"' + Exe + '"')
    else
      RegDeleteValue(HKEY_CURRENT_USER, RunKey, RunValue);
  end;
  if OptRunNow.Checked and not WizardSilent then
    ExecAsOriginalUser(Exe, '', ExpandConstant('{app}'), SW_SHOWNORMAL, ewNoWait, ResultCode);
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssDone then
    ApplyChoices;
end;

{ ---------------------------------------------------------------- uninstall }

function InitializeUninstall: Boolean;
begin
  DeleteUserData := False;
  Result := True;
end;

procedure RemoveRunEntry;
var
  Value: String;
begin
  { Only our own entry: a source install's Run value (pythonw ... run_module) is left alone. }
  if RegQueryStringValue(HKEY_CURRENT_USER, RunKey, RunValue, Value) then
    if Pos(Lowercase(ExpandConstant('{app}\Kyenote.exe')), Lowercase(Value)) > 0 then
      RegDeleteValue(HKEY_CURRENT_USER, RunKey, RunValue);
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  DataDir: String;
  ResultCode: Integer;
begin
  DataDir := ExpandConstant('{localappdata}\Kyenote');
  if CurUninstallStep = usUninstall then begin
    StopKyenote;
    RemoveRunEntry;
    if UninstallSilent then
      DeleteUserData := HasParam('/DELETEDATA')
    else
      DeleteUserData := MsgBox('Also delete your Kyenote data?' + #13#10#13#10 +
        'This deletes your settings, history, dictionary, snippets, recordings and downloaded offline models in:' + #13#10 +
        DataDir + #13#10 + 'and the Sarvam API key saved in Windows Credential Manager.' + #13#10#13#10 +
        'Choose No to keep them for the next time you install Kyenote.',
        mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES;
    if DeleteUserData then
      { Same keyring removal as uninstall.bat, while Kyenote.exe is still there. }
      Exec(ExpandConstant('{app}\Kyenote.exe'), '--forget-key', ExpandConstant('{app}'), SW_HIDE, ewWaitUntilTerminated, ResultCode);
  end;
  if CurUninstallStep = usPostUninstall then begin
    if DeleteUserData and DirExists(DataDir) then
      DelTree(DataDir, True, True, True);
  end;
end;
