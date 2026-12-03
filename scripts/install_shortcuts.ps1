# Creates (or removes) Kyenote's Start menu and desktop shortcuts. Called by setup.bat and
# the setup window in a timed child process, so a hung WScript.Shell call can never stall
# the installer. Usage:
#   install_shortcuts.ps1 -Root <folder> -StartMenu 1 -Desktop 1
# 1 = create (or refresh), 0 = leave alone. Prints one line per shortcut.
param(
    [string]$Root = (Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)),
    [int]$StartMenu = 1,
    [int]$Desktop = 1
)
$ErrorActionPreference = 'Stop'
$Root = [IO.Path]::GetFullPath($Root)
$target = Join-Path $Root 'run.bat'
$ico = Join-Path $Root 'assets\logo\kyenote.ico'

function New-KyenoteShortcut([string]$path) {
    $dir = Split-Path -Parent $path
    if (-not (Test-Path -LiteralPath $dir)) { New-Item -ItemType Directory -Path $dir -Force | Out-Null }
    $shell = New-Object -ComObject WScript.Shell
    $s = $shell.CreateShortcut($path)
    $s.TargetPath = $target
    $s.WorkingDirectory = $Root
    if (Test-Path -LiteralPath $ico) { $s.IconLocation = $ico }
    $s.Description = 'Kyenote'
    $s.Save()
}

$failed = 0
if ($StartMenu -eq 1) {
    try {
        $programs = [Environment]::GetFolderPath('Programs')
        if (-not $programs) { $programs = Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs' }
        New-KyenoteShortcut (Join-Path $programs 'Kyenote.lnk')
        Write-Output 'SHORTCUT start_menu ok'
    } catch { $failed = 1; Write-Output "SHORTCUT start_menu failed: $($_.Exception.Message)" }
}
if ($Desktop -eq 1) {
    try {
        # The real Desktop folder (OneDrive can move it away from %USERPROFILE%\Desktop).
        $desk = [Environment]::GetFolderPath('Desktop')
        if (-not $desk) { $desk = Join-Path $env:USERPROFILE 'Desktop' }
        New-KyenoteShortcut (Join-Path $desk 'Kyenote.lnk')
        Write-Output 'SHORTCUT desktop ok'
    } catch { $failed = 1; Write-Output "SHORTCUT desktop failed: $($_.Exception.Message)" }
}
exit $failed
