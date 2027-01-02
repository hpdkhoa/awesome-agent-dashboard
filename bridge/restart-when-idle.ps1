# Restart the bridge on new code only when a restart cuts nothing (restartsafe.py). The owner (2027-01-02): "why
# stopped and why need restart all the time? why not run straight when it is inside my box only?": a waiter that
# counted only open run rows restarted the bridge at 01:53 and ended a live session with 3 sub agents at work.
# `python -m agent_bridge busy` also counts live session processes with background jobs (sub agents, commands).
# Usage: powershell -NoProfile -File bridge\restart-when-idle.ps1 [-Pull] [-MaxHours 12]
param([switch]$Pull, [double]$MaxHours = 12)
$ErrorActionPreference = "Continue"
$bridge = $PSScriptRoot
$repo = Split-Path $bridge -Parent
$log = Join-Path $env:USERPROFILE ".awesome-agent-dashboard\restarts.log"
function Say($m) { "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') restart-when-idle: $m" | Out-File -Append -Encoding utf8 $log }
Push-Location $bridge
$until = (Get-Date).AddHours($MaxHours)
Say "waiting until no run is open and no live session has background jobs"
while ($true) {
  $line = (& python -m agent_bridge busy | Select-Object -First 1)
  if ($LASTEXITCODE -eq 0) { Say $line; break }
  if ((Get-Date) -gt $until) { Say "still $line after $MaxHours h: no restart"; Pop-Location; exit 1 }
  Start-Sleep 30
}
if ($Pull) { Say "pull: $((& git -C $repo pull --ff-only 2>&1) -join ' | ')" }
Say "bridge code: $(& git -C $repo log --oneline -1)"
Stop-ScheduledTask AgentDashboardBridge
Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*agent_bridge watch*' -and $_.Name -like 'python*' } |
  ForEach-Object { Stop-Process -Id $_.ProcessId -Force; Say "stopped watch $($_.ProcessId)" }
Start-Sleep 2
Start-ScheduledTask AgentDashboardBridge
Start-Sleep 12
$w = Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*agent_bridge watch*' -and $_.Name -like 'python*' }
Say "bridge running: $($w.ProcessId -join ',')"
Pop-Location
