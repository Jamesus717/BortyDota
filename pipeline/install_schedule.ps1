# Registers the daily DotaWPA job in Windows Task Scheduler.
# Run it yourself, once, from the project folder:
#     powershell -ExecutionPolicy Bypass -File pipeline\install_schedule.ps1
# Remove it again with:
#     Unregister-ScheduledTask -TaskName "DotaWPA daily" -Confirm:$false
#
# What it does: every day at the time in pipeline/schedule.json, runs
# pipeline/run_daily.py (free tier only, no spend). It runs while you're logged
# in, and catches up if the PC was off at that time.

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root ".venv\Scripts\python.exe"
$script = Join-Path $root "pipeline\run_daily.py"
$config = Get-Content (Join-Path $root "pipeline\schedule.json") -Raw | ConvertFrom-Json

if (-not (Test-Path $python)) { throw "No virtual environment at $python. Create it first (see README.md)." }

$action = New-ScheduledTaskAction -Execute $python -Argument "`"$script`"" -WorkingDirectory $root
$trigger = New-ScheduledTaskTrigger -Daily -At $config.run_at
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -RunOnlyIfNetworkAvailable `
    -ExecutionTimeLimit (New-TimeSpan -Hours 8) -MultipleInstances IgnoreNew
$principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive

Register-ScheduledTask -TaskName "DotaWPA daily" -Action $action -Trigger $trigger `
    -Settings $settings -Principal $principal -Description "Pull ranked Dota matches (free tier), rebuild ΔW results, regenerate the site." -Force | Out-Null

Write-Host "Registered 'DotaWPA daily' at $($config.run_at). Logs: data\logs\"
