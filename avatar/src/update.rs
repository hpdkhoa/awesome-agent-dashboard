//! Live UI and manual update. The owner's words (2026-12-09):
//! "UI changes (css/js/html) refresh live: hayaku reads ui/ from disk and watches it, the same way it already watches
//! avatar.json (avatar.rs:233), then reloads the window on a change. A git pull then shows in about 1 s"
//! "Rust changes rebuild: an update.ps1 runs git pull --ff-only, then cargo build --release --target-dir target-next
//! (so the running exe isn't locked), then stops the AgentAvatar task, copies the new exe over and starts the task"
//! "Trigger: ... the polling I'll need to have a manual button to execute the trigger check, and the 5 mins I don't
//! want it so trigger is manually."
//! So: no timer. MENU > UPDATE > CHECK runs `git fetch` once; UPDATE runs update.ps1 (Windows).
use std::borrow::Cow;
use std::path::PathBuf;
use std::process::{Command, Stdio};
use std::sync::Arc;
use std::sync::atomic::{AtomicU64, Ordering};
use std::time::Duration;
use tauri::utils::assets::{AssetKey, AssetsIter, CspHash};
use tauri::{App, AppHandle, Assets, Manager, Runtime};

/// The files whose change needs a new exe (the same list is in update.ps1). Everything else in ui/ reloads live.
pub const RUST_PATHS: [&str; 8] = ["avatar/src", "avatar/capabilities", "avatar/icons", "avatar/Cargo.toml",
    "avatar/Cargo.lock", "avatar/build.rs", "avatar/tauri.conf.json", "avatar/tauri.macos.conf.json"];

/// The avatar folder of the checkout this exe was built from (a copied exe on another box has none: the built-in UI).
pub fn here() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR"))
}
fn ui_dir() -> Option<PathBuf> {
    let d = here().join("ui");
    d.join("index.html").is_file().then_some(d)
}

/// The page's files: from ui/ on disk when the file is there, else the copy built into the exe.
pub struct DiskAssets<R: Runtime> {
    inner: Box<dyn Assets<R>>,
    dir: Option<PathBuf>,
}
pub fn disk_assets<R: Runtime>(ctx: &mut tauri::Context<R>) {
    let dir = ui_dir();
    let inner = ctx.set_assets(Box::new(Blank));
    ctx.set_assets(Box::new(DiskAssets { inner, dir }));
}
struct Blank;
impl<R: Runtime> Assets<R> for Blank {
    fn get(&self, _: &AssetKey) -> Option<Cow<'_, [u8]>> { None }
    fn iter(&self) -> Box<AssetsIter<'_>> { Box::new(std::iter::empty()) }
    fn csp_hashes(&self, _: &AssetKey) -> Box<dyn Iterator<Item = CspHash<'_>> + '_> { Box::new(std::iter::empty()) }
}
/// a file name inside ui/ only: no "..", no drive, no back slash
fn ok_rel(rel: &str) -> bool {
    !rel.is_empty() && rel.len() <= 120 && !rel.contains("..") && !rel.contains(':') && !rel.contains('\\')
}
impl<R: Runtime> Assets<R> for DiskAssets<R> {
    fn setup(&self, app: &App<R>) {
        self.inner.setup(app)
    }
    fn get(&self, key: &AssetKey) -> Option<Cow<'_, [u8]>> {
        if let Some(d) = &self.dir {
            let rel = key.as_ref().trim_start_matches('/');
            if ok_rel(rel) {
                if let Ok(b) = std::fs::read(d.join(rel)) {
                    return Some(Cow::Owned(b));
                }
            }
        }
        self.inner.get(key)
    }
    fn iter(&self) -> Box<AssetsIter<'_>> {
        self.inner.iter()
    }
    // the page has no inline script, so the built-in hashes stay right for the disk copy too
    fn csp_hashes(&self, p: &AssetKey) -> Box<dyn Iterator<Item = CspHash<'_>> + '_> {
        self.inner.csp_hashes(p)
    }
}

/// the ui/ watcher, kept as app state (avatar.rs keeps its own as Mutex<Option<..>> already)
#[allow(dead_code)] // held only to keep the watcher alive
pub struct Ui(pub std::sync::Mutex<Option<notify::RecommendedWatcher>>);

/// Watches ui/: 600 ms after the last change (a git pull writes many files) the window reloads.
pub fn watch_ui(app: AppHandle) -> Option<notify::RecommendedWatcher> {
    use notify::{RecursiveMode, Watcher};
    let dir = ui_dir()?;
    let seq = Arc::new(AtomicU64::new(0));
    let mut w = notify::recommended_watcher(move |res: notify::Result<notify::Event>| {
        let Ok(ev) = res else { return };
        if ev.kind.is_access() {
            return;
        }
        let n = seq.fetch_add(1, Ordering::SeqCst) + 1;
        let (seq, app) = (seq.clone(), app.clone());
        std::thread::spawn(move || {
            std::thread::sleep(Duration::from_millis(600));
            if seq.load(Ordering::SeqCst) == n {
                if let Some(w) = app.get_webview_window("main") {
                    let _ = w.reload();
                }
            }
        });
    })
    .ok()?;
    w.watch(&dir, RecursiveMode::NonRecursive).ok()?;
    Some(w)
}

fn git(args: &[&str]) -> Result<String, String> {
    let root = here().join("..");
    let mut c = Command::new("git");
    c.arg("-C").arg(&root).args(args).env("GIT_TERMINAL_PROMPT", "0").stdin(Stdio::null());
    #[cfg(target_os = "windows")]
    {
        use std::os::windows::process::CommandExt;
        c.creation_flags(0x0800_0000); // CREATE_NO_WINDOW
    }
    let out = c.output().map_err(|e| format!("git: {e}"))?;
    if !out.status.success() {
        return Err(format!("git {}: {}", args.join(" "), String::from_utf8_lossy(&out.stderr).trim()));
    }
    Ok(String::from_utf8_lossy(&out.stdout).trim().to_string())
}
fn lines(s: &str) -> Vec<String> {
    s.lines().map(str::trim).filter(|l| !l.is_empty()).map(String::from).collect()
}
fn next_dir() -> PathBuf {
    here().join("target-next")
}
/// the commit the running exe was built from: update.ps1 writes it beside the exe after a build
fn built() -> Option<String> {
    let s = std::fs::read_to_string(here().join("target").join("release").join("agent-avatar.commit")).ok()?;
    let s = s.trim().to_string();
    (s.len() == 40 && s.chars().all(|c| c.is_ascii_hexdigit())).then_some(s)
}
fn last_status() -> String {
    std::fs::read_to_string(next_dir().join("update-status.txt")).map(|s| s.trim().trim_start_matches('\u{feff}').to_string()).unwrap_or_default()
}
fn running() -> bool {
    let p = next_dir().join("update-status.txt");
    let fresh = std::fs::metadata(&p).and_then(|m| m.modified()).ok()
        .and_then(|t| t.elapsed().ok()).is_some_and(|e| e < Duration::from_secs(3600));
    fresh && last_status().contains("RUNNING")
}

fn check() -> Result<serde_json::Value, String> {
    if ui_dir().is_none() {
        return Err("no source checkout on this box: hayaku shows its built-in UI".into());
    }
    git(&["fetch", "--quiet"])?;
    let up = git(&["rev-parse", "--abbrev-ref", "@{u}"])?;
    let head = git(&["rev-parse", "HEAD"])?;
    let behind: u32 = git(&["rev-list", "--count", "HEAD..@{u}"])?.parse().unwrap_or(0);
    let ahead: u32 = git(&["rev-list", "--count", "@{u}..HEAD"])?.parse().unwrap_or(0);
    let base = built().unwrap_or_else(|| head.clone());
    let mut d = vec!["diff", "--name-only", base.as_str(), "@{u}", "--"];
    d.extend(RUST_PATHS);
    let rust = lines(&git(&d)?);
    let ui = lines(&git(&["diff", "--name-only", "HEAD", "@{u}", "--", "avatar/ui"])?);
    let log = lines(&git(&["log", "--format=%h %s", "-8", "HEAD..@{u}"])?);
    let dirty = lines(&git(&["status", "--porcelain", "--untracked-files=no"])?);
    Ok(serde_json::json!({
        "upstream": up, "head": &head[..7], "built": built().map(|b| b[..7].to_string()),
        "behind": behind, "ahead": ahead, "rust": rust, "ui": ui, "log": log, "dirty": dirty,
        "running": running(), "last": last_status(), "windows": cfg!(target_os = "windows"),
    }))
}

/// MENU > UPDATE > CHECK: one `git fetch`, then what an update would bring. Never on a timer (the owner's word).
#[tauri::command]
pub async fn update_check() -> Result<serde_json::Value, String> {
    tauri::async_runtime::spawn_blocking(check).await.map_err(|e| e.to_string())?
}

/// MENU > UPDATE > UPDATE: starts update.ps1 (Windows) or update.sh (Linux, WSL, macOS) on its own: it outlives
/// hayaku, which it stops and starts again.
#[tauri::command]
pub async fn update_run() -> Result<String, String> {
    tauri::async_runtime::spawn_blocking(|| {
        if running() {
            return Err("an update is running already: see avatar/target-next/update.log".to_string());
        }
        #[cfg(target_os = "windows")]
        {
            use std::os::windows::process::CommandExt;
            std::fs::create_dir_all(next_dir()).map_err(|e| e.to_string())?;
            let script = here().join("update.ps1");
            Command::new("powershell.exe")
                .args(["-NoProfile", "-ExecutionPolicy", "Bypass", "-File"]).arg(&script)
                .current_dir(here()).stdin(Stdio::null()).stdout(Stdio::null()).stderr(Stdio::null())
                // CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP | CREATE_BREAKAWAY_FROM_JOB: it lives on when hayaku stops
                .creation_flags(0x0800_0000 | 0x0000_0200 | 0x0100_0000)
                .spawn()
                .or_else(|_| Command::new("powershell.exe")
                    .args(["-NoProfile", "-ExecutionPolicy", "Bypass", "-File"]).arg(&script)
                    .current_dir(here()).stdin(Stdio::null()).stdout(Stdio::null()).stderr(Stdio::null())
                    .creation_flags(0x0800_0000 | 0x0000_0200).spawn())
                .map_err(|e| format!("update.ps1: {e}"))?;
            Ok("started: pull, then a build only when Rust files changed (log: avatar/target-next/update.log)".into())
        }
        #[cfg(not(target_os = "windows"))]
        {
            use std::os::unix::process::CommandExt;
            std::fs::create_dir_all(next_dir()).map_err(|e| e.to_string())?;
            let script = here().join("update.sh");
            // Linux: systemd-run puts update.sh outside the hayaku service, so "systemctl --user stop hayaku" does not
            // stop the script too; it gets the display values to start hayaku again when there is no service
            let mut sd = Command::new("systemd-run");
            sd.args(["--user", "--collect", "--quiet"]);
            for v in ["DISPLAY", "WAYLAND_DISPLAY", "XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS", "PATH", "HOME",
                      "BROWSER", "WEBKIT_DISABLE_DMABUF_RENDERER"] {
                if std::env::var_os(v).is_some() {
                    sd.arg(format!("--setenv={v}"));
                }
            }
            sd.arg("bash").arg(&script).current_dir(here()).stdin(Stdio::null()).stdout(Stdio::null()).stderr(Stdio::null());
            let ok = cfg!(target_os = "linux") && sd.status().is_ok_and(|s| s.success());
            if !ok {
                // macOS, or Linux without a systemd user session: its own process group, so it outlives hayaku
                Command::new("bash").arg(&script).current_dir(here())
                    .stdin(Stdio::null()).stdout(Stdio::null()).stderr(Stdio::null())
                    .process_group(0).spawn().map_err(|e| format!("update.sh: {e}"))?;
            }
            Ok("started: pull, then a build only when Rust files changed (log: avatar/target-next/update.log)".into())
        }
    })
    .await
    .map_err(|e| e.to_string())?
}

#[cfg(test)]
mod tests {
    use super::ok_rel;
    #[test]
    fn only_a_file_inside_ui_is_read_from_disk() {
        for ok in ["index.html", "app.js", "img/a.png"] {
            assert!(ok_rel(ok), "{ok}");
        }
        for bad in ["", "../Cargo.toml", "a/../../x", "C:/x", r"a\b"] {
            assert!(!ok_rel(bad), "{bad}");
        }
    }
}
