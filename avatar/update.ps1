# hayaku update (MENU > UPDATE > UPDATE starts it; it also runs by hand). The owner's words (2026-12-09):
# "Rust changes rebuild: an update.ps1 runs git pull --ff-only, then cargo build --release --target-dir target-next
# (so the running exe isn't locked), then stops the AgentAvatar task, copies the new exe over and starts the task"
# "UI changes (css/js/html) refresh live: hayaku reads ui/ from disk and watches it ... A git pull then shows in about 1 s"
# So: pull; when no Rust file changed since the running exe's build, stop there (the UI reloads live); else build,
# stop hayaku, copy the exe, start it. A failed pull or build leaves the running hayaku as it is.
#   Run:   powershell -ExecutionPolicy Bypass -File avatar\update.ps1
$ErrorActionPreference = "Continue"
$Here = $PSScriptRoot
$Root = Split-Path $Here
$Next = Join-Path $Here "target-next"
New-Item -ItemType Directory -Force $Next | Out-Null
$Log = Join-Path $Next "update.log"
$Status = Join-Path $Next "update-status.txt"
$Exe = Join-Path $Here "target\release\agent-avatar.exe"
$CommitFile = Join-Path $Here "target\release\agent-avatar.commit"
# the same list as RUST_PATHS in src/update.rs
$RustPaths = @("avatar/src", "avatar/capabilities", "avatar/icons", "avatar/Cargo.toml", "avatar/Cargo.lock",
    "avatar/build.rs", "avatar/tauri.conf.json", "avatar/tauri.macos.conf.json")

function Say($t) { "$(Get-Date -Format s) $t" | Add-Content -Encoding utf8 $Log }
function Done($t) { Say $t; Set-Content -Encoding utf8 $Status "$(Get-Date -Format s) $t"; exit }
function Native($label, [scriptblock]$cmd) {
    # cmd /c keeps native stderr as plain text in Windows PowerShell 5.1
    & $cmd 2>&1 | ForEach-Object { Say "${label}: $_" }
    return $LASTEXITCODE
}

Set-Content -Encoding utf8 $Status "$(Get-Date -Format s) RUNNING"
Say "---- update start"
$env:GIT_TERMINAL_PROMPT = "0"
$before = (git -C $Root rev-parse HEAD).Trim()
$code = Native "git" { cmd /c "git -C `"$Root`" pull --no-rebase --ff-only 2>&1" }
if ($code) { Done "FAIL git pull --ff-only (exit $code): hayaku unchanged; see update.log" }
$head = (git -C $Root rev-parse HEAD).Trim()

$base = $before
if (Test-Path $CommitFile) {
    $c = (Get-Content $CommitFile -Raw).Trim()
    if ($c -match '^[0-9a-f]{40}$') { $base = $c }
}
$rust = @(git -C $Root diff --name-only $base $head -- @RustPaths | Where-Object { $_ })
if ($rust.Count -eq 0 -and $before -eq $head) { Done "OK up to date at $($head.Substring(0,7)), no build" }
if ($rust.Count -eq 0) { Done "OK pulled $($head.Substring(0,7)): UI only, reloaded live, no build" }
Say "Rust files changed since $($base.Substring(0,7)): $($rust -join ', ')"

$cargo = (Get-Command cargo -ErrorAction SilentlyContinue).Source
if (-not $cargo) { $cargo = Join-Path $env:USERPROFILE ".cargo\bin\cargo.exe" }
if (-not (Test-Path $cargo)) { Done "FAIL no cargo on this box: hayaku unchanged" }
Push-Location $Here
$code = Native "cargo" { cmd /c "`"$cargo`" build --release --target-dir `"$Next`" 2>&1" }
Pop-Location
if ($code) { Done "FAIL cargo build (exit $code): hayaku keeps the old build; see update.log" }
$New = Join-Path $Next "release\agent-avatar.exe"
if (-not (Test-Path $New)) { Done "FAIL no $New after the build" }

# stop hayaku, swap the exe, start it again (the task when it is installed, else the exe)
Get-Process agent-avatar -ErrorAction SilentlyContinue | Stop-Process -Force
for ($i = 0; $i -lt 20 -and (Get-Process agent-avatar -ErrorAction SilentlyContinue); $i++) { Start-Sleep -Milliseconds 500 }
$copied = $false
for ($i = 0; $i -lt 10 -and -not $copied; $i++) {
    try { Copy-Item $New $Exe -Force -ErrorAction Stop; $copied = $true } catch { Start-Sleep -Milliseconds 500 }
}
if ($copied) { Set-Content -Encoding ascii $CommitFile $head }
if (Get-ScheduledTask -TaskName AgentAvatar -ErrorAction SilentlyContinue) { Start-ScheduledTask -TaskName AgentAvatar }
else { Start-Process $Exe -WorkingDirectory $Here }
if (-not $copied) { Done "FAIL copy to ${Exe}: hayaku started on the old build" }
Done "OK built $($head.Substring(0,7)) and restarted hayaku"
