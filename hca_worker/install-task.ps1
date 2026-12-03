# Registers a per-user Scheduled Task that runs worker.ps1 every minute while you are logged in.
# Remove with: Unregister-ScheduledTask -TaskName 'HCA CV AI Worker' -Confirm:$false
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$worker = Join-Path $root 'worker.ps1'
$action = New-ScheduledTaskAction -Execute 'powershell.exe' `
    -Argument "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$worker`"" -WorkingDirectory $root
$trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) `
    -RepetitionInterval (New-TimeSpan -Minutes 1) -RepetitionDuration (New-TimeSpan -Days 3650)
$settings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -StartWhenAvailable `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 30) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
Register-ScheduledTask -TaskName 'HCA CV AI Worker' -Action $action -Trigger $trigger -Settings $settings `
    -Description 'Scores HCA Recruitment CVs with Claude (queue on devastator via SSH)' -Force | Out-Null
Write-Host "Registered 'HCA CV AI Worker' (every 1 min). Logs: $root\logs\worker.log"
