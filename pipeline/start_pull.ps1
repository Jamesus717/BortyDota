# Start the pull detached, so it keeps running after Claude or the terminal closes.
# Safe to run again (e.g. after a restart): pull_until.py refuses to start a second copy.
#   powershell -ExecutionPolicy Bypass -File pipeline\start_pull.ps1                     # free, 30k
#   powershell -ExecutionPolicy Bypass -File pipeline\start_pull.ps1 -OpenDotaFallback    # free, +OpenDota free calls
#   ... -OpenDotaFallback -OpenDotaFirst 1000   # free, OpenDota calls spent early (new-item games), 1,000 kept for finding games
#   powershell -ExecutionPolicy Bypass -File pipeline\start_pull.ps1 -Hybrid -MaxPaidCalls 60000   # PAID, $6 cap
# Python comes from the main checkout's venv and keys from its .env (worktrees have neither).
param([int]$Target = 30000, [double]$MinStartAgeHours = 8, [switch]$Hybrid, [int]$MaxPaidCalls = 0, [switch]$OpenDotaFallback, [int]$OpenDotaFirst = -1, [double]$SpreadPerHour = 0,
      [string]$MainCheckout = (Split-Path -Parent $PSScriptRoot))
$root = Split-Path -Parent $PSScriptRoot
$py = Join-Path $MainCheckout ".venv\Scripts\python.exe"
$envFile = Join-Path $MainCheckout ".env"
New-Item -ItemType Directory -Force (Join-Path $root "data\logs") | Out-Null
$argList = @("-u", "pipeline\pull_until.py", "$Target", "--min-start-age-hours", "$MinStartAgeHours",
             "--env-file", $envFile)
if ($Hybrid) {
    if ($MaxPaidCalls -le 0) { throw "-Hybrid needs -MaxPaidCalls (the spend cap)" }
    $argList += @("--hybrid", "--max-paid-calls", "$MaxPaidCalls")
} elseif ($OpenDotaFallback) {
    $argList += @("--opendota-fallback")
    if ($OpenDotaFirst -ge 0) { $argList += @("--opendota-first", "$OpenDotaFirst") }
}
if ($SpreadPerHour -gt 0) { $argList += @("--spread-per-hour", "$SpreadPerHour") }
$p = Start-Process -FilePath $py -ArgumentList $argList -WorkingDirectory $root -WindowStyle Hidden -PassThru `
    -RedirectStandardOutput (Join-Path $root "data\logs\pull_runner.out") `
    -RedirectStandardError (Join-Path $root "data\logs\pull_runner.err")
"Started pull_until.py (pid $($p.Id)), target $Target, hybrid=$Hybrid cap=$MaxPaidCalls opendota_fallback=$OpenDotaFallback. Progress: data\logs\pull_status.json and data\logs\pull.log"
