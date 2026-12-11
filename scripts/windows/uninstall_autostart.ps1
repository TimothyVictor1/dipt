<#
.SYNOPSIS
    Remove the DIPT sign-in tasks created by install_autostart.ps1.

.DESCRIPTION
    Removes only the two DIPT tasks. It does not stop a dashboard or schedule
    that is already running; use the dashboard's Schedule view for that.

        powershell -ExecutionPolicy Bypass -File scripts\windows\uninstall_autostart.ps1
#>

$ErrorActionPreference = 'Stop'

foreach ($name in 'DIPT Dashboard', 'DIPT Scheduler') {
    if (Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue) {
        Unregister-ScheduledTask -TaskName $name -Confirm:$false
        Write-Host "Removed '$name'."
    } else {
        Write-Host "'$name' was not registered."
    }
}
