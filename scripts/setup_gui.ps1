# Kyenote graphical installer (Windows PowerShell 5.1 + WinForms, both built into Windows 10/11).
#
# setup.bat starts this window first. It runs "setup.bat /console" hidden in the
# background (the same, tested install steps), follows its log, and shows progress.
# The last screen has four checkboxes, all ticked by default: Add to the Start menu, Add a
# desktop shortcut, Start Kyenote when I sign in to Windows, Run Kyenote now. Finish (or
# closing the window) applies them; "Run Kyenote now" only applies on Finish.
# Exit codes: 0 = installed (or the user closed after seeing the result),
#             1 = the install failed and the user saw why,
#             10 = this window could not open, so setup.bat carries on in the console.
param([string]$Root = (Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)))

$ErrorActionPreference = 'Stop'
try {
    Add-Type -AssemblyName System.Windows.Forms
    Add-Type -AssemblyName System.Drawing
    [System.Windows.Forms.Application]::EnableVisualStyles()
} catch {
    exit 10
}

# Hide the black console behind this window while it is open (shown again on exit).
$script:ConsoleHidden = $false
try {
    Add-Type -Namespace KyenoteSetup -Name Win -MemberDefinition @'
[DllImport("kernel32.dll")] public static extern System.IntPtr GetConsoleWindow();
[DllImport("user32.dll")] public static extern bool ShowWindow(System.IntPtr hWnd, int nCmdShow);
[DllImport("shell32.dll", CharSet = CharSet.Unicode)] public static extern int SetCurrentProcessExplicitAppUserModelID(string AppID);
'@
} catch { }
try { [void][KyenoteSetup.Win]::SetCurrentProcessExplicitAppUserModelID('Rohith.Kyenote.Setup') } catch { }
function Set-ConsoleVisible([bool]$visible) {
    try {
        $h = [KyenoteSetup.Win]::GetConsoleWindow()
        if ($h -ne [System.IntPtr]::Zero) {
            if ($visible) { [void][KyenoteSetup.Win]::ShowWindow($h, 5) } else { [void][KyenoteSetup.Win]::ShowWindow($h, 0) }
        }
    } catch { }
}

$Root = [IO.Path]::GetFullPath($Root)
$Bat = Join-Path $Root 'setup.bat'
$Log = Join-Path $env:TEMP 'kyenote-setup.log'
$PyZip = Join-Path $env:TEMP 'kyenote-python-3.12.8.zip'
$PyZipBytes = 14465481.0

$Ink = [System.Drawing.Color]::FromArgb(18, 20, 43)
$Muted = [System.Drawing.Color]::FromArgb(91, 96, 120)
$Accent = [System.Drawing.Color]::FromArgb(91, 76, 240)
$Ok = [System.Drawing.Color]::FromArgb(31, 122, 77)
$Bad = [System.Drawing.Color]::FromArgb(192, 53, 43)
$Paper = [System.Drawing.Color]::White
$Mist = [System.Drawing.Color]::FromArgb(238, 240, 248)

function New-Font([float]$size, [System.Drawing.FontStyle]$style = [System.Drawing.FontStyle]::Regular) {
    return New-Object System.Drawing.Font('Segoe UI', $size, $style)
}

try {
    $form = New-Object System.Windows.Forms.Form
    $form.Text = 'Install Kyenote'
    $form.StartPosition = 'CenterScreen'
    $form.FormBorderStyle = 'FixedSingle'
    $form.MaximizeBox = $false
    $form.ClientSize = New-Object System.Drawing.Size(560, 420)
    $form.BackColor = $Paper
    $form.Font = New-Font 9.5
    $ico = Join-Path $Root 'assets\logo\kyenote.ico'
    if (Test-Path -LiteralPath $ico) { try { $form.Icon = New-Object System.Drawing.Icon($ico) } catch { } }

    $header = New-Object System.Windows.Forms.Panel
    $header.SetBounds(0, 0, 560, 92)
    $header.BackColor = $Mist
    $form.Controls.Add($header)
    $logoPath = Join-Path $Root 'assets\logo\kyenote-logo-ink.png'
    if (Test-Path -LiteralPath $logoPath) {
        try {
            $logo = New-Object System.Windows.Forms.PictureBox
            $logo.Image = [System.Drawing.Image]::FromFile($logoPath)
            $logo.SizeMode = 'Zoom'
            $logo.SetBounds(28, 18, 150, 32)
            $logo.BackColor = $Mist
            $header.Controls.Add($logo)
        } catch { }
    }
    $sub = New-Object System.Windows.Forms.Label
    $sub.Text = 'Dictate, edit by voice and listen, in any Windows app.'
    $sub.ForeColor = $Muted
    $sub.BackColor = $Mist
    $sub.SetBounds(30, 58, 500, 22)
    $header.Controls.Add($sub)

    $title = New-Object System.Windows.Forms.Label
    $title.Text = 'Installing Kyenote'
    $title.Font = New-Font 14 ([System.Drawing.FontStyle]::Bold)
    $title.ForeColor = $Ink
    $title.SetBounds(28, 108, 500, 30)
    $form.Controls.Add($title)

    $steps = @('Download Python (private copy, no admin needed)', 'Create Kyenote''s environment',
               'Install components', 'Check the install', 'Register Kyenote with Windows')
    $stepLabels = @()
    for ($i = 0; $i -lt $steps.Count; $i++) {
        $l = New-Object System.Windows.Forms.Label
        $l.Text = '      ' + $steps[$i]
        $l.ForeColor = $Muted
        $l.SetBounds(28, 146 + $i * 24, 500, 22)
        $form.Controls.Add($l)
        $stepLabels += $l
    }

    $status = New-Object System.Windows.Forms.Label
    $status.Text = 'Starting...'
    $status.ForeColor = $Ink
    $status.SetBounds(28, 276, 500, 20)
    $form.Controls.Add($status)

    $stepBar = New-Object System.Windows.Forms.ProgressBar
    $stepBar.SetBounds(28, 298, 504, 10)
    $stepBar.Style = 'Marquee'
    $stepBar.MarqueeAnimationSpeed = 30
    $form.Controls.Add($stepBar)

    $overallLabel = New-Object System.Windows.Forms.Label
    $overallLabel.Text = 'Overall  0%'
    $overallLabel.ForeColor = $Muted
    $overallLabel.SetBounds(28, 316, 500, 18)
    $form.Controls.Add($overallLabel)

    $bar = New-Object System.Windows.Forms.ProgressBar
    $bar.SetBounds(28, 336, 504, 16)
    $bar.Minimum = 0
    $bar.Maximum = 100
    $form.Controls.Add($bar)

    $details = New-Object System.Windows.Forms.TextBox
    $details.Multiline = $true
    $details.ReadOnly = $true
    $details.ScrollBars = 'Vertical'
    $details.SetBounds(28, 146, 504, 120)
    $details.Visible = $false
    $form.Controls.Add($details)

    # Final step: what setup should do (all ticked by default; the user can untick any).
    $optLabels = @('Add Kyenote to the Start menu', 'Add a desktop shortcut',
                   'Start Kyenote when I sign in to Windows', 'Run Kyenote now')
    $opts = @()
    for ($i = 0; $i -lt $optLabels.Count; $i++) {
        $cb = New-Object System.Windows.Forms.CheckBox
        $cb.Text = $optLabels[$i]
        $cb.Checked = $true
        $cb.ForeColor = $Ink
        $cb.SetBounds(30, 150 + $i * 30, 480, 26)
        $cb.Visible = $false
        $form.Controls.Add($cb)
        $opts += $cb
    }
    $optStart = $opts[0]; $optDesk = $opts[1]; $optLogin = $opts[2]; $optRun = $opts[3]

    $primary = New-Object System.Windows.Forms.Button
    $primary.Text = 'Run Kyenote'
    $primary.SetBounds(316, 372, 120, 34)
    $primary.BackColor = $Accent
    $primary.ForeColor = $Paper
    $primary.FlatStyle = 'Flat'
    $primary.FlatAppearance.BorderSize = 0
    $primary.Visible = $false
    $form.Controls.Add($primary)

    $close = New-Object System.Windows.Forms.Button
    $close.Text = 'Cancel'
    $close.SetBounds(444, 372, 88, 34)
    $close.FlatStyle = 'Flat'
    $form.Controls.Add($close)

    $openLog = New-Object System.Windows.Forms.LinkLabel
    $openLog.Text = 'Open the full log'
    $openLog.SetBounds(28, 380, 200, 20)
    $openLog.Visible = $false
    $form.Controls.Add($openLog)
} catch {
    exit 10
}

$script:Proc = $null
$script:Step = -1
$script:Pct = 0
$script:Finished = $false
$script:ExitCode = 0
$script:LogPos = 0
$script:Tail = ''
$script:CoreVerified = $false
$script:RegisterSince = $null
$script:RegisterTimedOut = $false
$script:Applied = $false
$script:TickError = $false

function Set-Step([int]$index) {
    if ($index -le $script:Step) { return }
    $script:Step = $index
    for ($i = 0; $i -lt $stepLabels.Count; $i++) {
        if ($i -lt $index) {
            $stepLabels[$i].Text = ([char]0x2713) + '    ' + $steps[$i]
            $stepLabels[$i].ForeColor = $Ok
            $stepLabels[$i].Font = New-Font 9.5
        } elseif ($i -eq $index) {
            $stepLabels[$i].Text = ([char]0x25B8) + '    ' + $steps[$i]
            $stepLabels[$i].ForeColor = $Ink
            $stepLabels[$i].Font = New-Font 9.5 ([System.Drawing.FontStyle]::Bold)
        }
    }
}

function Set-Overall([int]$pct) {
    if ($pct -lt $script:Pct) { return }
    $script:Pct = [Math]::Min(100, $pct)
    $bar.Value = $script:Pct
    $overallLabel.Text = "Overall  $($script:Pct)%"
}

function Set-StepBar([int]$pct) {
    if ($pct -lt 0) {
        if ($stepBar.Style -ne 'Marquee') { $stepBar.Style = 'Marquee' }
        return
    }
    if ($stepBar.Style -ne 'Continuous') { $stepBar.Style = 'Continuous' }
    $stepBar.Value = [Math]::Max(0, [Math]::Min(100, $pct))
}

function Read-NewLog {
    if (-not (Test-Path -LiteralPath $Log)) { return @() }
    try {
        $fs = [IO.File]::Open($Log, 'Open', 'Read', 'ReadWrite')
        try {
            if ($fs.Length -lt $script:LogPos) { $script:LogPos = 0 }
            [void]$fs.Seek($script:LogPos, 'Begin')
            $reader = New-Object IO.StreamReader($fs, [Text.Encoding]::Default)
            $text = $reader.ReadToEnd()
            $script:LogPos = $fs.Length
        } finally { $fs.Close() }
    } catch { return @() }
    $script:Tail = ($script:Tail + $text)
    if ($script:Tail.Length -gt 6000) { $script:Tail = $script:Tail.Substring($script:Tail.Length - 6000) }
    return ($text -split "`r?`n|`r")
}

function Handle-Line([string]$line) {
    $l = $line.Trim()
    if (-not $l) { return }
    if ($l -like 'Downloading Python*') { Set-Step 0; $status.Text = 'Downloading Python 3.12...'; Set-Overall 3 }
    elseif ($l -like 'Unpacking Python*') { Set-Step 0; $status.Text = 'Unpacking Python...'; Set-StepBar -1; Set-Overall 18 }
    elseif ($l -like 'Creating virtual environment*') { Set-Step 1; $status.Text = 'Creating Kyenote''s environment...'; Set-StepBar -1; Set-Overall 22 }
    elseif ($l -like 'Updating pip*') { Set-Step 1; $status.Text = 'Preparing the package installer...'; Set-StepBar -1; Set-Overall 26 }
    elseif ($l -match '^@@\s+(\d+)\s+(\d+)\s+(.*)$') {
        Set-Step 2
        $done = [int]$Matches[1]; $total = [Math]::Max(1, [int]$Matches[2]); $name = $Matches[3]
        $status.Text = "Installing $name  ($done of $total)"
        Set-StepBar ([int](100 * $done / $total))
        Set-Overall (30 + [int](60 * $done / $total))
    }
    elseif ($l -like 'Installing *components*') { Set-Step 2; $status.Text = 'Installing components...'; Set-Overall 30 }
    elseif ($l -like 'Checking the install*') { Set-Step 3; $status.Text = 'Checking that everything loads...'; Set-StepBar -1; Set-Overall 91 }
    elseif ($l -like 'Some components did not load*') { $status.Text = 'Repairing a component that did not load...' }
    elseif ($l -like '*All Kyenote components load*') { $script:CoreVerified = $true }
    elseif ($l -like 'Registering Kyenote*') {
        Set-Step 4
        $status.Text = 'Registering Kyenote with Windows...'
        Set-Overall 95
        if ($null -eq $script:RegisterSince) { $script:RegisterSince = [Environment]::TickCount }
    }
    elseif ($l -like 'Done. Double-click run.bat*' -and -not $script:Finished) {
        # Install finished: show Finish right away, don't wait on the hidden console to exit.
        Show-Done $true
    }
}

# The parameter must not be called $ok: PowerShell names ignore case and functions see their
# caller's variables, so Set-Step/Show-Done would read it as the $Ok colour, fail on
# ForeColor = True, and leave the window at 95% (Rohith's "stuck at Registering").
function Show-Done([bool]$installed, [string]$note = '') {
    $script:Finished = $true
    $timer.Stop()
    $stepBar.Visible = $false
    if ($installed) {
        Set-Step 5
        Set-Overall 100
        $title.Text = 'Kyenote is installed'
        foreach ($l in $stepLabels) { $l.Visible = $false }
        $overallLabel.Visible = $false
        $bar.Visible = $false
        foreach ($cb in $opts) { $cb.Visible = $true }
        if ($note) { $status.Text = $note } else { $status.Text = 'Untick anything you don''t want, then click Finish.' }
        $status.SetBounds(28, 276, 504, 40)
        $status.ForeColor = $Ok
        $primary.Text = 'Finish'
        $primary.Visible = $true
        $close.Visible = $false
        $script:ExitCode = 0
        $primary.Focus()
    } else {
        $title.Text = 'Kyenote could not be installed'
        $title.ForeColor = $Bad
        foreach ($l in $stepLabels) { $l.Visible = $false }
        $details.Visible = $true
        $lines = ($script:Tail -split "`r?`n|`r") | Where-Object { $_.Trim() -and ($_ -notmatch '^@@') }
        $details.Lines = @($lines | Select-Object -Last 14)
        $status.Text = 'Nothing was changed outside this folder. Fix the problem above and run setup.bat again.'
        $status.ForeColor = $Bad
        $openLog.Visible = $true
        $close.Text = 'Close'
        $script:ExitCode = 1
    }
}

$timer = New-Object System.Windows.Forms.Timer
$timer.Interval = 300
$timer.Add_Tick({
    try {
        foreach ($line in (Read-NewLog)) { Handle-Line $line }
        if ($script:Step -le 0 -and (Test-Path -LiteralPath $PyZip)) {
            $size = (Get-Item -LiteralPath $PyZip).Length
            $p = [int][Math]::Min(100, 100 * $size / $PyZipBytes)
            Set-StepBar $p
            Set-Overall (3 + [int](14 * $p / 100))
        }
        if ($script:Proc -ne $null -and $script:Proc.HasExited -and -not $script:Finished) {
            foreach ($line in (Read-NewLog)) { Handle-Line $line }
            $succeeded = ($script:Proc.ExitCode -eq 0) -and ($script:Tail -match 'Done\. Double-click run\.bat')
            Show-Done $succeeded
        } elseif (-not $script:Finished -and -not $script:RegisterTimedOut -and $script:Step -eq 4 -and $script:RegisterSince -ne $null) {
            # If Start menu registration stalls, do not spin forever: the core
            # install already passed (packages load). Let the user run Kyenote.
            $elapsed = [Environment]::TickCount - $script:RegisterSince
            if ($elapsed -ge 8000) {
                $py = Join-Path $Root '.venv\Scripts\python.exe'
                if (-not (Test-Path -LiteralPath $py)) { $py = Join-Path $Root '.python\tools\python.exe' }
                $core = $script:CoreVerified
                if (-not $core -and $script:Tail -match 'All Kyenote components load') { $core = $true }
                if ($core -and (Test-Path -LiteralPath $py)) {
                    $script:RegisterTimedOut = $true
                    Show-Done $true 'Kyenote is installed. Windows is slow to register it; untick anything you don''t want, then click Finish.'
                }
            }
        }
    } catch {
        # Never fail silently again: note the first error in the setup log.
        if (-not $script:TickError) {
            $script:TickError = $true
            try { Add-Content -LiteralPath $Log -Value ('Setup window error: ' + $_.Exception.Message) } catch { }
        }
    }
})

# Runs a helper with a time limit (no inherited stdin, output read in the background so a
# chatty child can't block). Returns its output, or $null if it failed or timed out.
function Invoke-Timed([string]$file, [string]$arguments, [int]$ms, [bool]$pump = $true) {
    try {
        $psi = New-Object System.Diagnostics.ProcessStartInfo
        $psi.FileName = $file
        $psi.Arguments = $arguments
        $psi.UseShellExecute = $false
        $psi.CreateNoWindow = $true
        $psi.RedirectStandardInput = $true
        $psi.RedirectStandardOutput = $true
        $psi.RedirectStandardError = $true
        $psi.WorkingDirectory = $Root
        $p = [System.Diagnostics.Process]::Start($psi)
        $p.StandardInput.Close()
        $outTask = $p.StandardOutput.ReadToEndAsync()
        $errTask = $p.StandardError.ReadToEndAsync()
        $sw = [System.Diagnostics.Stopwatch]::StartNew()
        while (-not $p.HasExited -and $sw.ElapsedMilliseconds -lt $ms) {
            if ($pump) { [System.Windows.Forms.Application]::DoEvents() }
            Start-Sleep -Milliseconds 50
        }
        if (-not $p.HasExited) {
            try { $p.Kill() } catch { }
            return $null
        }
        $text = ''
        try { $text = [string]$outTask.Result + [string]$errTask.Result } catch { }
        if ($p.ExitCode -ne 0) { return $null }
        return $text
    } catch { return $null }
}

function Write-SetupLog([string]$line) {
    try { Add-Content -LiteralPath $Log -Value $line } catch { }
}

# Applies the four checkboxes. Shortcuts: 8 s limit (as in setup.bat). Startup uses the
# app's own mechanism (the current-user Run key) and keeps the Settings switch in step.
function Apply-Options([bool]$runNow, [bool]$pump = $true) {
    if ($script:Applied) { return }
    $script:Applied = $true
    $primary.Enabled = $false
    foreach ($cb in $opts) { $cb.Enabled = $false }
    $status.ForeColor = $Ink
    $problems = @()
    $rootArg = $Root.TrimEnd('\')
    if ($rootArg.EndsWith(':')) { $rootArg += '\.' }
    $sm = 0; if ($optStart.Checked) { $sm = 1 }
    $dt = 0; if ($optDesk.Checked) { $dt = 1 }
    if ($sm -eq 1 -or $dt -eq 1) {
        $status.Text = 'Adding shortcuts...'
        $ps = Join-Path $PSHOME 'powershell.exe'
        $helper = Join-Path $Root 'scripts\install_shortcuts.ps1'
        $out = Invoke-Timed $ps ('-NoProfile -NonInteractive -ExecutionPolicy Bypass -STA -File "' + $helper + '" -Root "' + $rootArg + '" -StartMenu ' + $sm + ' -Desktop ' + $dt) 8000 $pump
        Write-SetupLog ("Shortcuts (start menu=$sm, desktop=$dt): " + $(if ($null -eq $out) { 'failed or timed out' } else { $out.Trim() }))
        if ($null -eq $out) { $problems += 'a shortcut' }
    }
    $py = Join-Path $Root '.venv\Scripts\python.exe'
    if (-not (Test-Path -LiteralPath $py)) { $py = Join-Path $Root '.python\tools\python.exe' }
    $mode = 'off'; if ($optLogin.Checked) { $mode = 'on' }
    if (Test-Path -LiteralPath $py) {
        $status.Text = 'Saving the sign-in choice...'
        $out2 = Invoke-Timed $py ('-m kyenote.install_options --startup ' + $mode) 15000 $pump
        Write-SetupLog ("Start when I sign in ($mode): " + $(if ($null -eq $out2) { 'failed or timed out' } else { $out2.Trim() }))
        if ($null -eq $out2 -and $mode -eq 'on') { $problems += 'start when you sign in' }
    }
    if ($problems.Count -gt 0) {
        Write-SetupLog ('Could not finish: ' + ($problems -join ', '))
    }
    if (-not $runNow) { return }
    try {
        $psi = New-Object System.Diagnostics.ProcessStartInfo
        $psi.FileName = Join-Path $Root 'run.bat'
        $psi.WorkingDirectory = $Root
        $psi.WindowStyle = 'Hidden'
        [void][System.Diagnostics.Process]::Start($psi)
    } catch {
        [void][System.Windows.Forms.MessageBox]::Show("Couldn't start Kyenote. Double-click run.bat in $Root.", 'Kyenote')
        return
    }
    # Kyenote takes a second or two to show its own "Starting Kyenote" window. Say so here
    # meanwhile, so it never looks like nothing happened.
    foreach ($cb in $opts) { $cb.Visible = $false }
    $title.Text = 'Opening Kyenote...'
    $status.Text = 'Kyenote is starting. This window closes in a moment.'
    $stepBar.Style = 'Marquee'
    $stepBar.Visible = $true
    $sw = [System.Diagnostics.Stopwatch]::StartNew()
    while ($sw.ElapsedMilliseconds -lt 3500) {
        [System.Windows.Forms.Application]::DoEvents()
        Start-Sleep -Milliseconds 50
    }
}

$primary.Add_Click({
    if (-not $script:Finished -or $script:ExitCode -ne 0) { $form.Close(); return }
    Apply-Options ($optRun.Checked) $true
    $form.Close()
})
$close.Add_Click({ $form.Close() })
$openLog.Add_LinkClicked({ try { Start-Process notepad.exe -ArgumentList "`"$Log`"" } catch { } })
$form.Add_FormClosing({
    param($sender, $e)
    # Closed with the window's X after a good install: still apply the ticked shortcuts and
    # the sign-in choice (not "Run Kyenote now").
    if ($script:Finished -and $script:ExitCode -eq 0 -and -not $script:Applied) {
        try { Apply-Options $false $false } catch { }
        return
    }
    if (-not $script:Finished -and $script:Proc -ne $null -and -not $script:Proc.HasExited) {
        $answer = [System.Windows.Forms.MessageBox]::Show(
            'Kyenote is still installing. Stop the install?', 'Install Kyenote', 'YesNo', 'Question')
        if ($answer -ne 'Yes') { $e.Cancel = $true; return }
        try { & taskkill.exe /PID $script:Proc.Id /T /F | Out-Null } catch { }
        $script:ExitCode = 1
    }
})
$form.Add_Shown({
    try {
        if (Test-Path -LiteralPath $Log) { Remove-Item -LiteralPath $Log -Force -ErrorAction SilentlyContinue }
        $psi = New-Object System.Diagnostics.ProcessStartInfo
        $psi.FileName = $env:ComSpec
        $psi.Arguments = '/d /c ""' + $Bat + '" /console <nul >"' + $Log + '" 2>&1"'
        $psi.WorkingDirectory = $Root
        $psi.UseShellExecute = $false
        $psi.CreateNoWindow = $true
        $psi.EnvironmentVariables['KYENOTE_PROGRESS_LINES'] = '1'
        # This window does the shortcuts and the sign-in choice itself (the four checkboxes).
        $psi.EnvironmentVariables['KYENOTE_SKIP_SHORTCUTS'] = '1'
        $script:Proc = [System.Diagnostics.Process]::Start($psi)
        Set-Step 0
        $timer.Start()
    } catch {
        $script:Tail = "Couldn't start the installer: $($_.Exception.Message)"
        Show-Done $false
    }
})

Set-ConsoleVisible $false
try {
    try { if ($env:KYENOTE_GUI_MARKER) { Set-Content -LiteralPath $env:KYENOTE_GUI_MARKER -Value 'shown' } } catch { }
    [void]$form.ShowDialog()
} finally {
    Set-ConsoleVisible $true
}
exit $script:ExitCode
