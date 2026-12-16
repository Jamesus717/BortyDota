# Keeps one part of the relay running on Windows: restarts it 5 s after it exits or crashes.
# Task Scheduler starts this at boot/logon (install-windows.ps1). -What relay | tunnel
param([Parameter(Mandatory)][ValidateSet("relay", "tunnel")][string]$What)
$ErrorActionPreference = "Continue"
# Out-File -Encoding utf8, not *>>: in Windows PowerShell 5.1 the redirect writes UTF-16 into a UTF-8 log.
$here = $PSScriptRoot
$log = Join-Path $here "$What.log"
while ($true) {
    # Keep the log small: it only holds status lines (never the token, the secret or bodies).
    if ((Test-Path $log) -and (Get-Item $log).Length -gt 5MB) { Move-Item $log "$log.old" -Force }
    "$(Get-Date -Format o) starting $What" | Out-File $log -Append -Encoding utf8
    if ($What -eq "relay") {
        & node (Join-Path $here "stratz-relay.mjs") 2>&1 | Out-File $log -Append -Encoding utf8
    } else {
        & cloudflared tunnel --no-autoupdate --config (Join-Path $here "cloudflared.yml") run 2>&1 | Out-File $log -Append -Encoding utf8
    }
    "$(Get-Date -Format o) $What exited ($LASTEXITCODE), restarting in 5 s" | Out-File $log -Append -Encoding utf8
    Start-Sleep -Seconds 5
}
