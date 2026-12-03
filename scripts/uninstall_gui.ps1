# Kyenote graphical uninstaller (Windows PowerShell 5.1 + WinForms).
#
# uninstall.bat copies itself and this file to %TEMP% and opens this window. It offers
# the same choices as the command line, asks once more before anything is removed,
# then runs "kyenote-uninstall.bat /staged ..." hidden and shows its progress.
# Exit codes: 0 = finished or cancelled, 1 = failed (shown), 10 = window could not open.
param(
    [Parameter(Mandatory = $true)][string]$Install,
    [Parameter(Mandatory = $true)][string]$StagedBat
)

$ErrorActionPreference = 'Stop'
try {
    Add-Type -AssemblyName System.Windows.Forms
    Add-Type -AssemblyName System.Drawing
    [System.Windows.Forms.Application]::EnableVisualStyles()
} catch {
    exit 10
}
try { Set-Location -LiteralPath $env:TEMP } catch { }

$script:ConsoleHidden = $false
try {
    Add-Type -Namespace KyenoteUninstall -Name Win -MemberDefinition @'
[DllImport("kernel32.dll")] public static extern System.IntPtr GetConsoleWindow();
[DllImport("user32.dll")] public static extern bool ShowWindow(System.IntPtr hWnd, int nCmdShow);
[DllImport("shell32.dll", CharSet = CharSet.Unicode)] public static extern int SetCurrentProcessExplicitAppUserModelID(string AppID);
'@
} catch { }
try { [void][KyenoteUninstall.Win]::SetCurrentProcessExplicitAppUserModelID('Rohith.Kyenote.Uninstall') } catch { }
function Set-ConsoleVisible([bool]$visible) {
    try {
        $h = [KyenoteUninstall.Win]::GetConsoleWindow()
        if ($h -ne [System.IntPtr]::Zero) {
            if ($visible) { [void][KyenoteUninstall.Win]::ShowWindow($h, 5) } else { [void][KyenoteUninstall.Win]::ShowWindow($h, 0) }
        }
    } catch { }
}

$Install = $Install.TrimEnd('\')
$Log = Join-Path $env:TEMP 'kyenote-uninstall.log'
$DataDir = if ($env:LOCALAPPDATA) { Join-Path $env:LOCALAPPDATA 'Kyenote' } else { '' }
$ModelsDir = if ($DataDir) { Join-Path $DataDir 'models' } else { '' }

$Ink = [System.Drawing.Color]::FromArgb(18, 20, 43)
$Muted = [System.Drawing.Color]::FromArgb(91, 96, 120)
$Ok = [System.Drawing.Color]::FromArgb(31, 122, 77)
$Bad = [System.Drawing.Color]::FromArgb(192, 53, 43)
$Paper = [System.Drawing.Color]::White
$Mist = [System.Drawing.Color]::FromArgb(238, 240, 248)
function New-Font([float]$size, [System.Drawing.FontStyle]$style = [System.Drawing.FontStyle]::Regular) {
    return New-Object System.Drawing.Font('Segoe UI', $size, $style)
}

function Get-FolderMB([string]$path) {
    try {
        if ($path -and (Test-Path -LiteralPath $path)) {
            $sum = (Get-ChildItem -LiteralPath $path -Recurse -File -ErrorAction SilentlyContinue | Measure-Object -Property Length -Sum).Sum
            if ($sum) { return [int]($sum / 1MB) }
        }
    } catch { }
    return 0
}

try {
    $form = New-Object System.Windows.Forms.Form
    $form.Text = 'Uninstall Kyenote'
    $form.StartPosition = 'CenterScreen'
    $form.FormBorderStyle = 'FixedSingle'
    $form.MaximizeBox = $false
    $form.ClientSize = New-Object System.Drawing.Size(560, 430)
    $form.BackColor = $Paper
    $form.Font = New-Font 9.5
    $ico = Join-Path $Install 'assets\logo\kyenote.ico'
    if (Test-Path -LiteralPath $ico) { try { $form.Icon = New-Object System.Drawing.Icon($ico) } catch { } }

    $header = New-Object System.Windows.Forms.Panel
    $header.SetBounds(0, 0, 560, 70)
    $header.BackColor = $Mist
    $form.Controls.Add($header)
    $title = New-Object System.Windows.Forms.Label
    $title.Text = 'Uninstall Kyenote'
    $title.Font = New-Font 14 ([System.Drawing.FontStyle]::Bold)
    $title.ForeColor = $Ink
    $title.BackColor = $Mist
    $title.SetBounds(28, 20, 500, 32)
    $header.Controls.Add($title)

    $intro = New-Object System.Windows.Forms.Label
    $intro.Text = "Kyenote will close and be removed from:`r`n$Install`r`nChoose what else to remove. System Python and other files are not touched."
    $intro.ForeColor = $Ink
    $intro.SetBounds(28, 86, 504, 58)
    $form.Controls.Add($intro)

    $dataBox = New-Object System.Windows.Forms.CheckBox
    $dataBox.Text = 'Delete my Kyenote data'
    $dataBox.Checked = $true
    $dataBox.SetBounds(28, 150, 504, 22)
    $form.Controls.Add($dataBox)
    $dataNote = New-Object System.Windows.Forms.Label
    $dataNote.Text = 'History, recordings, clipboard list, name, settings, dictionary, snippets, Magic Words, style rules.'
    $dataNote.ForeColor = $Muted
    $dataNote.SetBounds(46, 172, 486, 32)
    $form.Controls.Add($dataNote)

    $keyBox = New-Object System.Windows.Forms.CheckBox
    $keyBox.Text = 'Delete the saved Sarvam API key (Windows Credential Manager)'
    $keyBox.Checked = $true
    $keyBox.SetBounds(28, 208, 504, 22)
    $form.Controls.Add($keyBox)

    $mb = Get-FolderMB $ModelsDir
    $modelsBox = New-Object System.Windows.Forms.CheckBox
    $modelsBox.Text = 'Delete downloaded offline models' + $(if ($mb) { " ($mb MB)" } else { '' })
    $modelsBox.Checked = $true
    $modelsBox.SetBounds(28, 236, 504, 22)
    $form.Controls.Add($modelsBox)
    $modelsNote = New-Object System.Windows.Forms.Label
    $modelsNote.Text = 'Faster-Whisper models and Piper voices. Untick to keep them for a future install.'
    $modelsNote.ForeColor = $Muted
    $modelsNote.SetBounds(46, 258, 486, 20)
    $form.Controls.Add($modelsNote)

    $status = New-Object System.Windows.Forms.Label
    $status.Text = 'Kept items stay in ' + $DataDir
    $status.ForeColor = $Muted
    $status.SetBounds(28, 292, 504, 34)
    $form.Controls.Add($status)

    $bar = New-Object System.Windows.Forms.ProgressBar
    $bar.SetBounds(28, 330, 504, 16)
    $bar.Minimum = 0
    $bar.Maximum = 100
    $bar.Visible = $false
    $form.Controls.Add($bar)

    $details = New-Object System.Windows.Forms.TextBox
    $details.Multiline = $true
    $details.ReadOnly = $true
    $details.ScrollBars = 'Vertical'
    $details.SetBounds(28, 150, 504, 136)
    $details.Visible = $false
    $form.Controls.Add($details)

    $go = New-Object System.Windows.Forms.Button
    $go.Text = 'Uninstall'
    $go.SetBounds(316, 376, 120, 34)
    $go.BackColor = $Bad
    $go.ForeColor = $Paper
    $go.FlatStyle = 'Flat'
    $go.FlatAppearance.BorderSize = 0
    $form.Controls.Add($go)

    $cancel = New-Object System.Windows.Forms.Button
    $cancel.Text = 'Cancel'
    $cancel.SetBounds(444, 376, 88, 34)
    $cancel.FlatStyle = 'Flat'
    $form.Controls.Add($cancel)
} catch {
    exit 10
}

$script:Proc = $null
$script:LogPos = 0
$script:Tail = ''
$script:Pct = 0
$script:Running = $false
$script:Finished = $false
$script:ExitCode = 0
$script:DeleteModelsAfter = $false

function Set-Pct([int]$p) { if ($p -gt $script:Pct) { $script:Pct = [Math]::Min(100, $p); $bar.Value = $script:Pct } }

function Read-NewLog {
    if (-not (Test-Path -LiteralPath $Log)) { return @() }
    try {
        $fs = [IO.File]::Open($Log, 'Open', 'Read', 'ReadWrite')
        try {
            if ($fs.Length -lt $script:LogPos) { $script:LogPos = 0 }
            [void]$fs.Seek($script:LogPos, 'Begin')
            $text = (New-Object IO.StreamReader($fs, [Text.Encoding]::Default)).ReadToEnd()
            $script:LogPos = $fs.Length
        } finally { $fs.Close() }
    } catch { return @() }
    $script:Tail = $script:Tail + $text
    return ($text -split "`r?`n|`r")
}

function Handle-Line([string]$line) {
    $l = $line.Trim()
    if ($l -like 'Stopping Kyenote*') { $status.Text = 'Closing Kyenote...'; Set-Pct 15 }
    elseif ($l -like 'Removing shortcuts*') { $status.Text = 'Removing shortcuts and the start-up entry...'; Set-Pct 35 }
    elseif ($l -like 'Removing user data*') { $status.Text = 'Removing your Kyenote data...'; Set-Pct 55 }
    elseif ($l -like 'User data was kept*') { $status.Text = 'Keeping your Kyenote data...'; Set-Pct 55 }
    elseif ($l -like 'Removing the install folder*') { $status.Text = 'Removing the Kyenote folder...'; Set-Pct 80 }
    elseif ($l -like 'Kyenote has been uninstalled*') { Set-Pct 95 }
}

function Show-Result {
    $script:Finished = $true
    $script:Running = $false
    $timer.Stop()
    if ($script:DeleteModelsAfter -and $ModelsDir -and (Test-Path -LiteralPath $ModelsDir)) {
        try { Remove-Item -LiteralPath $ModelsDir -Recurse -Force -ErrorAction Stop } catch { }
    }
    $ok = ($script:Tail -match 'Kyenote has been uninstalled')
    $go.Visible = $false
    $cancel.Text = 'Close'
    $cancel.Enabled = $true
    if ($ok) {
        Set-Pct 100
        $title.Text = 'Kyenote has been uninstalled'
        $status.ForeColor = $Ok
        $msg = 'Done.'
        if ($script:Tail -match 'Could not delete') { $msg = 'Done, but a few files were in use. See the details above.'; $status.ForeColor = $Bad }
        $status.Text = $msg
        $script:ExitCode = 0
    } else {
        $title.Text = 'Uninstall did not finish'
        $status.Text = 'See the details above. You can run uninstall.bat again.'
        $status.ForeColor = $Bad
        $script:ExitCode = 1
    }
    $details.Lines = @(($script:Tail -split "`r?`n|`r") | Where-Object { $_.Trim() } | Select-Object -Last 14)
    $details.Visible = $true
}

$timer = New-Object System.Windows.Forms.Timer
$timer.Interval = 300
$timer.Add_Tick({
    try {
        foreach ($line in (Read-NewLog)) { Handle-Line $line }
        if ($script:Proc -ne $null -and $script:Proc.HasExited -and -not $script:Finished) {
            foreach ($line in (Read-NewLog)) { Handle-Line $line }
            Show-Result
        }
    } catch { }
})

$dataBox.Add_CheckedChanged({
    # The key lives with your data by default; you can still keep or delete it separately.
    if ($dataBox.Checked) { $keyBox.Checked = $true }
})

$go.Add_Click({
    $parts = @()
    if ($dataBox.Checked) { $parts += 'your Kyenote data' }
    if ($keyBox.Checked) { $parts += 'the saved Sarvam key' }
    if ($modelsBox.Checked) { $parts += 'downloaded offline models' }
    $what = 'Kyenote'
    if ($parts.Count) { $what = 'Kyenote and ' + ($parts -join ', ') }
    $answer = [System.Windows.Forms.MessageBox]::Show(
        "Remove $what from this PC?`r`n`r`nThis can't be undone.", 'Uninstall Kyenote', 'YesNo', 'Warning', 'Button2')
    if ($answer -ne 'Yes') { return }
    $mode = if ($dataBox.Checked) { 'DELETE' } else { 'KEEP' }
    $models = if ($modelsBox.Checked) { 'DELETE' } else { 'KEEP' }
    $key = if ($keyBox.Checked) { 'DELETE' } else { 'KEEP' }
    # With data kept, the batch file leaves the whole data folder; remove models ourselves.
    $script:DeleteModelsAfter = ($mode -eq 'KEEP' -and $models -eq 'DELETE')
    foreach ($c in @($dataBox, $dataNote, $keyBox, $modelsBox, $modelsNote, $intro)) { $c.Enabled = $false }
    $go.Enabled = $false
    $cancel.Enabled = $false
    $bar.Visible = $true
    $title.Text = 'Uninstalling Kyenote...'
    $status.ForeColor = $Ink
    $status.Text = 'Starting...'
    Set-Pct 5
    try {
        if (Test-Path -LiteralPath $Log) { Remove-Item -LiteralPath $Log -Force -ErrorAction SilentlyContinue }
        $psi = New-Object System.Diagnostics.ProcessStartInfo
        $psi.FileName = $env:ComSpec
        $psi.Arguments = '/d /c ""' + $StagedBat + '" /staged "' + $Install + '" ' + $mode + ' 1 ' + $models + ' ' + $key + ' <nul >"' + $Log + '" 2>&1"'
        $psi.WorkingDirectory = $env:TEMP
        $psi.UseShellExecute = $false
        $psi.CreateNoWindow = $true
        $script:Proc = [System.Diagnostics.Process]::Start($psi)
        $script:Running = $true
        $timer.Start()
    } catch {
        $script:Tail = "Couldn't start the uninstaller: $($_.Exception.Message)"
        Show-Result
    }
})
$cancel.Add_Click({ $form.Close() })
$form.Add_FormClosing({
    param($sender, $e)
    if ($script:Running) { $e.Cancel = $true }
})

Set-ConsoleVisible $false
try {
    try { if ($env:KYENOTE_GUI_MARKER) { Set-Content -LiteralPath $env:KYENOTE_GUI_MARKER -Value 'shown' } } catch { }
    [void]$form.ShowDialog()
} finally {
    Set-ConsoleVisible $true
}
exit $script:ExitCode
