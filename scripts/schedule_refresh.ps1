<#
PLAN 7.2 (ADR-011): run the daily refresh unattended with Windows Task Scheduler.

  powershell -ExecutionPolicy Bypass -File scripts\schedule_refresh.ps1 -Register    # daily at 18:45
  powershell -ExecutionPolicy Bypass -File scripts\schedule_refresh.ps1 -Status
  powershell -ExecutionPolicy Bypass -File scripts\schedule_refresh.ps1 -Unregister

The task runs as the current user, only while that user is logged on (no stored password),
once a day (scheduled refreshes run at most once a day). Output goes to logs\ in the
project; the run itself is recorded in meta.refresh_runs. Registering creates an entry in
Task Scheduler (outside the project folder), so it is a deliberate, user-approved step.
Check the 7.2 condition with: uv run python scripts/daily_refresh.py --history
#>
param(
    [switch]$Register,
    [switch]$Unregister,
    [switch]$Status,
    [string]$At = "18:45"
)

$ErrorActionPreference = "Stop"
$TaskName = "delhi-stubble-aqi daily refresh"
$Root = Split-Path -Parent $PSScriptRoot

if ($Register) {
    $uv = (Get-Command uv -ErrorAction Stop).Source
    # cmd /c so the output can be redirected into the project's logs folder
    $cmd = "/c `"`"$uv`" run python scripts\daily_refresh.py >> logs\scheduled_refresh.log 2>&1`""
    $action = New-ScheduledTaskAction -Execute "cmd.exe" -Argument $cmd -WorkingDirectory $Root
    $trigger = New-ScheduledTaskTrigger -Daily -At $At
    $settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Hours 2) `
        -MultipleInstances IgnoreNew -DontStopIfGoingOnBatteries -AllowStartIfOnBatteries
    $principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Limited
    Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Settings $settings `
        -Principal $principal -Description "Daily refresh of the Delhi stubble/PM2.5 project (once a day)." -Force | Out-Null
    Write-Output "Registered '$TaskName' daily at $At (working directory $Root)."
}
elseif ($Unregister) {
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
    Write-Output "Removed '$TaskName'."
}
else {
    $t = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
    if (-not $t) { Write-Output "Automatic daily refresh is OFF (task '$TaskName' not registered)."; exit 0 }
    $i = Get-ScheduledTaskInfo -TaskName $TaskName
    # 267011 = SCHED_S_TASK_HAS_NOT_RUN
    if ($i.LastTaskResult -eq 267011) { $last = "not run yet" }
    elseif ($i.LastTaskResult -eq 0) { $last = "$($i.LastRunTime) (success)" }
    else { $last = "$($i.LastRunTime) (failed, code $($i.LastTaskResult); see logs\scheduled_refresh.log)" }
    Write-Output "Automatic daily refresh is ON ($($t.State))."
    Write-Output "  Last run: $last"
    Write-Output "  Next run: $($i.NextRunTime)"
}
