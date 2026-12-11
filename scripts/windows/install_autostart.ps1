<#
.SYNOPSIS
    Start the DIPT dashboard and resume the schedule whenever you sign in.

.DESCRIPTION
    Registers two Windows scheduled tasks for the current user. No
    administrator rights are needed.

      DIPT Dashboard  - runs the Streamlit dashboard on 127.0.0.1:8501, and
                        restarts it if it stops.
      DIPT Scheduler  - two minutes after sign-in, waits for Ollama and
                        PostgreSQL, then resumes the saved schedule if it is on.

    Both start at sign-in, so after a reboot the machine must be signed in.
    Locking the screen is fine; signing out stops them. See docs/DEPLOYMENT.md.

    Run from the project folder:

        powershell -ExecutionPolicy Bypass -File scripts\windows\install_autostart.ps1

    Re-running it replaces the tasks. Remove them with uninstall_autostart.ps1.
#>

$ErrorActionPreference = 'Stop'

$project = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$python = (Get-Command python -ErrorAction Stop).Source
$runs = Join-Path $project 'runs'
New-Item -ItemType Directory -Force -Path $runs | Out-Null

$user = "$env:USERDOMAIN\$env:USERNAME"
$principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited

$settings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -StartWhenAvailable `
    -ExecutionTimeLimit ([TimeSpan]::Zero) `
    -RestartCount 5 `
    -RestartInterval (New-TimeSpan -Minutes 2) `
    -MultipleInstances IgnoreNew

function New-HiddenAction([string]$pythonArgs, [string]$logName) {
    # PowerShell hosts the process so its output goes to a log file under
    # runs\, and the window stays hidden.
    $log = Join-Path $runs $logName
    $command = "& '$python' $pythonArgs *>> '$log'"
    New-ScheduledTaskAction `
        -Execute 'powershell.exe' `
        -Argument "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -Command `"$command`"" `
        -WorkingDirectory $project
}

$dashboardTrigger = New-ScheduledTaskTrigger -AtLogOn -User $user
$dashboardTrigger.Delay = 'PT1M'
Register-ScheduledTask -TaskName 'DIPT Dashboard' `
    -Description 'DIPT operator dashboard on 127.0.0.1:8501. Remote access is through Tailscale.' `
    -Action (New-HiddenAction '-m streamlit run dashboard\app.py' 'dashboard.log') `
    -Trigger $dashboardTrigger -Principal $principal -Settings $settings -Force | Out-Null

$schedulerTrigger = New-ScheduledTaskTrigger -AtLogOn -User $user
$schedulerTrigger.Delay = 'PT2M'
Register-ScheduledTask -TaskName 'DIPT Scheduler' `
    -Description 'Resumes the saved DIPT schedule after sign-in, once Ollama and PostgreSQL answer.' `
    -Action (New-HiddenAction '-u -m scripts.start_scheduler' 'start_scheduler.log') `
    -Trigger $schedulerTrigger -Principal $principal -Settings $settings -Force | Out-Null

Write-Host "Registered 'DIPT Dashboard' and 'DIPT Scheduler' for $user."
Write-Host "They start at your next sign-in. To start them now:"
Write-Host "    Start-ScheduledTask -TaskName 'DIPT Dashboard'"
Write-Host "    Start-ScheduledTask -TaskName 'DIPT Scheduler'"
