# Installs the relay on a Windows PC: copies it to C:\SecretStatsRelay and registers two scheduled tasks
# (relay + tunnel) that start at boot and restart on crash. Run from the repo: .\relay\install-windows.ps1
# Needs relay.env and cloudflared.yml already in C:\SecretStatsRelay (see relay/README.md). Safe to re-run.
param([string]$Dir = "C:\SecretStatsRelay")
$ErrorActionPreference = "Stop"
New-Item -ItemType Directory -Force $Dir | Out-Null
foreach ($f in "stratz-relay.mjs", "report_query.json", "supervise.ps1") { Copy-Item (Join-Path $PSScriptRoot $f) $Dir -Force }
foreach ($f in "relay.env", "cloudflared.yml") {
    if (-not (Test-Path (Join-Path $Dir $f))) { throw "$Dir\$f is missing: see relay/README.md" }
}

$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable `
    -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) -MultipleInstances IgnoreNew
foreach ($what in "relay", "tunnel") {
    $name = "SecretStats $what"
    $action = New-ScheduledTaskAction -Execute "powershell.exe" `
        -Argument "-NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$Dir\supervise.ps1`" -What $what" -WorkingDirectory $Dir
    try {
        # At boot, without anyone logged on (S4U: no password stored). Needs an elevated PowerShell.
        $principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType S4U -RunLevel Limited
        Register-ScheduledTask -TaskName $name -Action $action -Trigger (New-ScheduledTaskTrigger -AtStartup) `
            -Settings $settings -Principal $principal -Force | Out-Null
        Write-Host "$name : starts at boot"
    } catch {
        # Not elevated: start when this user logs on instead.
        Register-ScheduledTask -TaskName $name -Action $action -Trigger (New-ScheduledTaskTrigger -AtLogOn -User "$env:USERDOMAIN\$env:USERNAME") `
            -Settings $settings -Force | Out-Null
        Write-Host "$name : starts at logon (run this script as administrator for start-at-boot)"
    }
    Stop-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue
    Start-ScheduledTask -TaskName $name
}
Write-Host "Check: Invoke-RestMethod http://127.0.0.1:8787/health  (should say ok)"
