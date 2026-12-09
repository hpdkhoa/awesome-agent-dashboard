// plan c5cb9485 s14: SET UP BRIDGE in CONFIG. The owner's words (2026-11-16): "I want to add the bridge install inside
// hayaku setting node, make it as I come to windows, linux, mac still can setup the bridge up, the other setting can
// show interactive panel to ask for the configuration or start login?"; preview "Approve" (2026-11-22); Linux "both
// ways" (this box, or a Linux box over ssh from here); repo missing "CLONE button".
// The only commands this file runs: git clone of the dashboard repo, the repo's own setup-box script for the target's
// OS (with checked values), and writing a new .env (only when none exists) from a signed-in box's shared settings. Over ssh
// the same three run on the remote box. Nothing else.
use std::io::{BufRead, BufReader, Write};
use std::process::{Command, Stdio};
use tauri::{AppHandle, Emitter};

pub const REPO: &str = "https://github.com/hpdkhoa/awesome-agent-dashboard";
pub const SIGNIN_PORT: u16 = 8794; // the sign-in page's port on a box set up over ssh (setup-box.sh --signin-port)

pub fn ok_url(s: &str) -> bool {
    let rest = s.strip_prefix("https://").unwrap_or("");
    !rest.is_empty() && s.len() <= 200 && rest.chars().all(|c| c.is_ascii_alphanumeric() || "-._:/".contains(c))
}
pub fn ok_name(s: &str) -> bool {
    (1..=40).contains(&s.len()) && s.chars().all(|c| c.is_ascii_alphanumeric() || c == '-' || c == '_')
}
pub fn ok_port(p: u32) -> bool { (1024..=65535).contains(&p) }
fn ok_path_chars(s: &str) -> bool {
    !s.is_empty() && s.len() <= 260 && !s.chars().any(|c| c.is_control() || "\"'`$;&|<>*?%!\n".contains(c))
}
/// an absolute folder path: C:\x or C:/x on Windows, /x on Linux and macOS
pub fn ok_dir(s: &str, posix: bool) -> bool {
    let abs = if posix { s.starts_with('/') } else {
        let b = s.as_bytes();
        b.len() >= 3 && b[0].is_ascii_alphabetic() && b[1] == b':' && (b[2] == b'\\' || b[2] == b'/')
    };
    abs && ok_path_chars(s) && !s.contains("..")
}
/// WORK_ROOTS: "name=path;name=path", each path absolute
pub fn ok_roots(s: &str, posix: bool) -> bool {
    !s.is_empty() && s.len() <= 650 && s.split(';').all(|part| match part.split_once('=') {
        Some((n, p)) => ok_name(n) && ok_dir(p.trim(), posix),
        None => false,
    })
}
/// an ssh target: host, user@host or an ssh config alias
pub fn ok_host(s: &str) -> bool {
    (1..=80).contains(&s.len()) && !s.starts_with('-') && s.chars().all(|c| c.is_ascii_alphanumeric() || "._@-".contains(c))
}

fn hidden(cmd: &mut Command) -> &mut Command {
    #[cfg(target_os = "windows")]
    {
        use std::os::windows::process::CommandExt;
        cmd.creation_flags(0x0800_0000); // CREATE_NO_WINDOW
    }
    cmd
}
fn ssh(host: &str) -> Command {
    let mut c = Command::new("ssh");
    c.args(["-o", "BatchMode=yes", "-o", "ConnectTimeout=10", host]);
    c
}
fn this_os() -> &'static str {
    if cfg!(target_os = "windows") { "windows" } else if cfg!(target_os = "macos") { "macos" } else { "linux" }
}

/// what CONFIG needs to choose: this box's OS, whether its bridge answers, whether git and ssh are here
#[tauri::command]
pub async fn setup_probe() -> Result<serde_json::Value, String> {
    tauri::async_runtime::spawn_blocking(|| {
        let has = |p: &str, a: &str| hidden(&mut Command::new(p)).arg(a).stdout(Stdio::null()).stderr(Stdio::null()).status().is_ok();
        let home = std::env::var("USERPROFILE").or_else(|_| std::env::var("HOME")).unwrap_or_default();
        serde_json::json!({"os": this_os(), "bridge": crate::bridge_up(), "git": has("git", "--version"),
            "ssh": has("ssh", "-V"), "home": home, "signedIn": crate::auth::config().is_some()})
    }).await.map_err(|e| e.to_string())
}

/// the folder's state: is the repo there (its setup script), is there a .env; host = over ssh
#[tauri::command]
pub async fn setup_repo(dir: String, host: Option<String>) -> Result<serde_json::Value, String> {
    let posix = host.is_some() || this_os() != "windows";
    if !ok_dir(&dir, posix) { return Err("not an absolute folder path".into()) }
    tauri::async_runtime::spawn_blocking(move || -> Result<serde_json::Value, String> {
        match host {
            Some(h) => {
                if !ok_host(&h) { return Err("not an ssh host".into()) }
                let out = hidden(&mut ssh(&h)).arg(format!(
                    "test -f '{dir}/bridge/setup-box.sh' && echo S; test -f '{dir}/.env' && echo E; test -e '{dir}' && echo X; uname -s"))
                    .output().map_err(|e| e.to_string())?;
                if !out.status.success() && out.stdout.is_empty() {
                    return Err(format!("ssh {h}: {}", String::from_utf8_lossy(&out.stderr).trim().chars().take(120).collect::<String>()));
                }
                let t = String::from_utf8_lossy(&out.stdout).to_string();
                let has = |k: &str| t.lines().any(|l| l.trim() == k);
                let os = if t.contains("Darwin") { "macos" } else { "linux" };
                Ok(serde_json::json!({"script": has("S"), "env": has("E"), "exists": has("X"), "os": os}))
            }
            None => {
                let p = std::path::Path::new(&dir);
                let script = p.join("bridge").join(if this_os() == "windows" { "setup-box.ps1" } else { "setup-box.sh" });
                Ok(serde_json::json!({"script": script.is_file(), "env": p.join(".env").is_file(), "exists": p.exists(), "os": this_os()}))
            }
        }
    }).await.map_err(|e| e.to_string())?
}

/// CLONE: git clone the dashboard repo into a folder that does not exist yet (or is empty)
#[tauri::command]
pub async fn setup_clone(app: AppHandle, dir: String, host: Option<String>) -> Result<i32, String> {
    let posix = host.is_some() || this_os() != "windows";
    if !ok_dir(&dir, posix) { return Err("not an absolute folder path".into()) }
    let mut cmd = match &host {
        Some(h) => {
            if !ok_host(h) { return Err("not an ssh host".into()) }
            let mut c = ssh(h);
            c.arg(format!("git clone {REPO} '{dir}' 2>&1"));
            c
        }
        None => {
            let p = std::path::Path::new(&dir);
            if p.exists() && p.read_dir().map(|mut d| d.next().is_some()).unwrap_or(true) {
                return Err("the folder exists and is not empty".into());
            }
            let mut c = Command::new("git");
            c.args(["clone", "--progress", REPO, &dir]);
            c
        }
    };
    stream(app, &mut cmd).await
}

/// a new .env for a box that has none (the owner's picks, 2026-11-30: "Copy from a box", then "Copy 5, key from hayaku"):
/// five shared lines as a signed-in box gives them, each checked here; the Firebase page key, which a box shows masked
/// (rule 9), from hayaku's own sign-in file, written only when its last 4 are the box's. Refused when a .env is there.
const SHARED: [&str; 5] = ["FIREBASE_PROJECT_ID", "VITE_FIREBASE_PROJECT_ID", "VITE_FIREBASE_AUTH_DOMAIN", "OWNER_EMAIL", "SITE_ORIGINS"];
fn ok_shared(k: &str, v: &str) -> bool {
    let set = |extra: &str| !v.is_empty() && v.len() <= 400 && v.chars().all(|c| c.is_ascii_alphanumeric() || extra.contains(c));
    match k {
        "OWNER_EMAIL" => set("._%+-@") && v.matches('@').count() == 1,
        "SITE_ORIGINS" => set(".:/-;") && v.split(';').all(|o| o.starts_with("https://") || o.starts_with("http://localhost:")),
        _ => set(".-"),
    }
}
pub fn env_lines(shared: &serde_json::Value, last4: &str, key: &str) -> Result<String, String> {
    let o = shared.as_object().ok_or("no shared settings")?;
    if o.len() != SHARED.len() { return Err("shared settings: exactly the 5 lines".into()) }
    if last4.len() != 4 || key.len() < 20 || !key.chars().all(|c| c.is_ascii_alphanumeric() || c == '-' || c == '_') || !key.ends_with(last4) {
        return Err("hayaku's page key is not the box's (last 4 differ): nothing written".into());
    }
    let mut t = String::from("# written by hayaku SET UP BRIDGE (s14): 5 lines from a signed-in box, the page key from hayaku's sign-in\n");
    for k in SHARED {
        let v = o.get(k).and_then(|x| x.as_str()).unwrap_or("");
        if !ok_shared(k, v) { return Err(format!("{k} from the box is missing or not a plain value: nothing written")) }
        t.push_str(&format!("{k}={v}\n"));
    }
    t.push_str(&format!("VITE_FIREBASE_API_KEY={key}\n"));
    Ok(t)
}
#[tauri::command]
pub async fn setup_env(dir: String, host: Option<String>, shared: serde_json::Value, last4: String) -> Result<String, String> {
    let posix = host.is_some() || this_os() != "windows";
    if !ok_dir(&dir, posix) { return Err("not an absolute folder path".into()) }
    let key = crate::auth::config().and_then(|c| c.get("apiKey").and_then(|x| x.as_str()).map(str::to_string))
        .ok_or("hayaku has no sign-in file here (firebase.json)")?;
    let text = env_lines(&shared, &last4, &key)?;
    tauri::async_runtime::spawn_blocking(move || -> Result<String, String> {
        match host {
            Some(h) => {
                if !ok_host(&h) { return Err("not an ssh host".into()) }
                let mut ch = hidden(&mut ssh(&h)).arg(format!("test -e '{dir}/.env' && echo EXISTS || cat > '{dir}/.env'"))
                    .stdin(Stdio::piped()).stdout(Stdio::piped()).spawn().map_err(|e| e.to_string())?;
                ch.stdin.take().ok_or("no stdin")?.write_all(text.as_bytes()).map_err(|e| e.to_string())?;
                let out = ch.wait_with_output().map_err(|e| e.to_string())?;
                if String::from_utf8_lossy(&out.stdout).contains("EXISTS") { return Err(".env is already there: kept".into()) }
                if !out.status.success() { return Err("ssh could not write .env".into()) }
            }
            None => {
                let f = std::path::Path::new(&dir).join(".env");
                if f.exists() { return Err(".env is already there: kept".into()) }
                std::fs::write(&f, text).map_err(|e| e.to_string())?;
            }
        }
        Ok("written: 5 shared lines from the box, page key from hayaku (last 4 match)".into())
    }).await.map_err(|e| e.to_string())?
}

/// the exact setup-box command for the target, shown in REVIEW and run by RUN / DRY RUN
pub fn setup_args(dir: &str, url: &str, roots: &str, name: &str, port: u32, dry: bool, host: Option<&str>)
    -> Result<(String, Vec<String>), String> {
    let posix = host.is_some() || this_os() != "windows";
    if !ok_dir(dir, posix) { return Err("BRIDGE FOLDER: not an absolute folder path".into()) }
    if !ok_url(url) { return Err("ADDRESS URL: must start with https:// (letters, digits, - . : / only)".into()) }
    if !ok_roots(roots, posix) { return Err("WORK FOLDERS: name=absolute path, ; between them".into()) }
    if !ok_name(name) { return Err("BOX NAME: 1 to 40 letters, digits, - or _".into()) }
    if !ok_port(port) { return Err("PORT: 1024 to 65535".into()) }
    if let Some(h) = host {
        if !ok_host(h) { return Err("SSH HOST: host or user@host".into()) }
        let mut line = format!("sh '{dir}/bridge/setup-box.sh' --url '{url}' --roots '{roots}' --name '{name}' --port {port} --signin-port {SIGNIN_PORT}");
        if dry { line.push_str(" --dry-run"); }
        return Ok(("ssh".into(), vec!["-o".into(), "BatchMode=yes".into(), "-o".into(), "ConnectTimeout=10".into(),
            "-L".into(), format!("{SIGNIN_PORT}:localhost:{SIGNIN_PORT}"), h.to_string(), format!("{line} 2>&1")]));
    }
    if this_os() == "windows" {
        let script = format!("{}\\bridge\\setup-box.ps1", dir.trim_end_matches(['\\', '/']));
        let mut a: Vec<String> = ["-NoProfile", "-ExecutionPolicy", "Bypass", "-File", &script, "-Url", url, "-Roots", roots, "-Name", name, "-Port"]
            .iter().map(|s| s.to_string()).collect();
        a.push(port.to_string());
        if dry { a.push("-DryRun".into()); }
        Ok(("powershell".into(), a))
    } else {
        let script = format!("{}/bridge/setup-box.sh", dir.trim_end_matches('/'));
        let mut a: Vec<String> = vec![script, "--url".into(), url.into(), "--roots".into(), roots.into(), "--name".into(), name.into(),
            "--port".into(), port.to_string()];
        if dry { a.push("--dry-run".into()); }
        Ok(("sh".into(), a))
    }
}
#[tauri::command]
pub fn setup_command(dir: String, url: String, roots: String, name: String, port: u32, dry: bool, host: Option<String>) -> Result<String, String> {
    let (p, a) = setup_args(&dir, &url, &roots, &name, port, dry, host.as_deref())?;
    Ok(std::iter::once(p).chain(a.into_iter().map(|x| if x.contains(' ') { format!("\"{x}\"") } else { x })).collect::<Vec<_>>().join(" "))
}
#[tauri::command]
pub async fn setup_run(app: AppHandle, dir: String, url: String, roots: String, name: String, port: u32, dry: bool,
    host: Option<String>) -> Result<i32, String> {
    let (p, a) = setup_args(&dir, &url, &roots, &name, port, dry, host.as_deref())?;
    let mut cmd = Command::new(p);
    cmd.args(a);
    if host.is_none() { cmd.current_dir(&dir); }
    stream(app, &mut cmd).await
}

// REMOVE THIS BOX (the owner, 2026-12-09: "remove hayaku, every files, every installation expect python, remove tunnel,
// credentials, plug out everything when I leave, this remove button I'll need it stay inside hayaku config page with
// double confim before execute"; answers "List, then type the box name", "Linux and WSL only"). The only command: the
// repo's own bridge/remove-box.sh, the one next to this hayaku, with --list, then --yes and the typed box name.

/// the dashboard repo this hayaku runs from (its program sits in <repo>/avatar/target/<profile>/)
fn own_remove_script() -> Result<std::path::PathBuf, String> {
    if this_os() != "linux" { return Err("REMOVE THIS BOX: Linux and WSL only".into()) }
    let exe = std::env::current_exe().map_err(|e| e.to_string())?;
    exe.ancestors().map(|d| d.join("bridge").join("remove-box.sh")).find(|p| p.is_file())
        .ok_or_else(|| "no bridge/remove-box.sh in the repo this hayaku runs from".to_string())
}
/// the box name the script prints: the dashboard's box names, or a host name
pub fn ok_box(s: &str) -> bool {
    (1..=64).contains(&s.len()) && s.chars().all(|c| c.is_ascii_alphanumeric() || "-_.".contains(c))
}
/// the script's --list: NAME first, then one line per thing that goes ("- ...") or a warning ("! ...")
pub fn parse_list(out: &str) -> serde_json::Value {
    let name = out.lines().find_map(|l| l.strip_prefix("NAME ")).unwrap_or("").trim().to_string();
    let lines: Vec<&str> = out.lines().filter(|l| l.starts_with("- ") || l.starts_with("! ")).collect();
    serde_json::json!({"name": if ok_box(&name) { name } else { String::new() }, "lines": lines})
}
#[tauri::command]
pub async fn remove_list() -> Result<serde_json::Value, String> {
    let script = own_remove_script()?;
    tauri::async_runtime::spawn_blocking(move || -> Result<serde_json::Value, String> {
        let out = Command::new("bash").arg(&script).arg("--list").stdin(Stdio::null()).output().map_err(|e| e.to_string())?;
        if !out.status.success() { return Err(String::from_utf8_lossy(&out.stderr).trim().chars().take(200).collect()) }
        Ok(parse_list(&String::from_utf8_lossy(&out.stdout)))
    }).await.map_err(|e| e.to_string())?
}
/// the second press: the typed name must be the box's own (the script checks it again); the script runs as its own
/// systemd user unit (else a new session), so stopping hayaku does not stop it. Returns the log file.
#[tauri::command]
pub async fn remove_run(name: String) -> Result<String, String> {
    let script = own_remove_script()?;
    if !ok_box(&name) { return Err("not a box name".into()) }
    tauri::async_runtime::spawn_blocking(move || -> Result<String, String> {
        let out = Command::new("bash").arg(&script).arg("--list").stdin(Stdio::null()).output().map_err(|e| e.to_string())?;
        let want = parse_list(&String::from_utf8_lossy(&out.stdout))["name"].as_str().unwrap_or("").to_string();
        if want.is_empty() || want != name { return Err(format!("'{name}' is not this box's name: nothing removed")) }
        let secs = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map(|d| d.as_secs()).unwrap_or(0);
        let log = format!("/tmp/hayaku-remove-{secs}.log");
        let body = r#"exec bash "$0" --yes "$1" >"$2" 2>&1"#;
        let s = script.display().to_string();
        let unit = format!("--unit=hayaku-remove-{secs}");
        let ok = Command::new("systemd-run").args(["--user", "--collect", "--quiet", &unit, "bash", "-c", body, &s, &name, &log])
            .stdin(Stdio::null()).status().map(|st| st.success()).unwrap_or(false)
            || Command::new("setsid").args(["-f", "bash", "-c", body, &s, &name, &log])
                .stdin(Stdio::null()).stdout(Stdio::null()).stderr(Stdio::null()).status().map(|st| st.success()).unwrap_or(false);
        if ok { Ok(log) } else { Err("could not start bridge/remove-box.sh (no systemd-run, no setsid)".into()) }
    }).await.map_err(|e| e.to_string())?
}

/// START LOGIN: the bridge's sign-in page on this box (localhost only; over ssh the tunnel brings it here)
#[tauri::command]
pub fn setup_login(port: u32) -> Result<(), String> {
    if !ok_port(port) { return Err("not a port".into()) }
    crate::open_url(&format!("http://localhost:{port}/"))
}

/// runs the command, sends each output line to the page as a "setup-line" event, returns the exit code
async fn stream(app: AppHandle, cmd: &mut Command) -> Result<i32, String> {
    hidden(cmd).stdin(Stdio::null()).stdout(Stdio::piped()).stderr(Stdio::piped()).env("PYTHONUNBUFFERED", "1");
    let mut child = cmd.spawn().map_err(|e| e.to_string())?;
    let out = child.stdout.take().ok_or("no output")?;
    let err = child.stderr.take().ok_or("no output")?;
    let a2 = app.clone();
    let t = std::thread::spawn(move || for l in BufReader::new(err).lines().map_while(Result::ok) { let _ = a2.emit("setup-line", l); });
    tauri::async_runtime::spawn_blocking(move || -> Result<i32, String> {
        for l in BufReader::new(out).lines().map_while(Result::ok) { let _ = app.emit("setup-line", l); }
        let _ = t.join();
        Ok(child.wait().map_err(|e| e.to_string())?.code().unwrap_or(-1))
    }).await.map_err(|e| e.to_string())?
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn values_are_checked() {
        assert!(ok_url("https://box2-files.example.com") && !ok_url("http://x.example") && !ok_url("https://x\"; rm -rf /")
            && !ok_url("https://a b"));
        assert!(ok_name("Mac-Studio") && !ok_name("a b") && !ok_name("") && !ok_name("x;y"));
        assert!(ok_port(8793) && !ok_port(80) && !ok_port(70000));
        assert!(ok_dir("C:\\Users\\me\\repo", false) && ok_dir("D:/a", false) && !ok_dir("repo", false) && !ok_dir("C:\\a\\..\\b", false)
            && ok_dir("/home/me/repo", true) && !ok_dir("/home/$(x)", true) && !ok_dir("/a'b", true));
        assert!(ok_roots("projects=K:\\Projects;work=D:\\Work", false) && ok_roots("labs=/home/me/labs", true)
            && !ok_roots("projects", false) && !ok_roots("p=relative", false) && !ok_roots("a b=C:\\x", false));
        assert!(ok_host("linux") && ok_host("me@192.168.1.222") && !ok_host("-oProxyCommand=x") && !ok_host("a b"));
    }
    #[test]
    fn the_new_env_holds_five_shared_lines_and_the_matching_key() {
        let k = "ExampleExampleExample_wxyz";
        let ok = serde_json::json!({"FIREBASE_PROJECT_ID": "my-p", "VITE_FIREBASE_PROJECT_ID": "my-p", "VITE_FIREBASE_AUTH_DOMAIN": "my-p.example.com",
            "OWNER_EMAIL": "me@example.com", "SITE_ORIGINS": "https://a.example;http://localhost:8792"});
        let t = env_lines(&ok, "wxyz", k).unwrap();
        assert!(t.lines().filter(|l| l.contains('=')).count() == 6 && t.contains("SITE_ORIGINS=https://a.example;http://localhost:8792\n"));
        assert!(env_lines(&ok, "abcd", k).is_err() && env_lines(&ok, "", k).is_err());
        for (n, v) in [("OWNER_EMAIL", "a@b\nX=1"), ("SITE_ORIGINS", "http://evil.example"), ("FIREBASE_PROJECT_ID", ""), ("VITE_FIREBASE_AUTH_DOMAIN", "x'y")] {
            let mut b = ok.clone(); b[n] = serde_json::json!(v);
            assert!(env_lines(&b, "wxyz", k).is_err(), "{n}");
        }
        let mut more = ok.clone(); more["WORK_ROOTS"] = serde_json::json!("a=/x");
        assert!(env_lines(&more, "wxyz", k).is_err());
    }
    #[test]
    fn the_remove_list_keeps_only_its_own_lines() {
        let v = parse_list("NAME kai-wsl\n- services: hayaku\n! the repo has 2 changed file(s)\nnoise\n");
        assert_eq!(v["name"], "kai-wsl");
        assert_eq!(v["lines"].as_array().unwrap().len(), 2);
        assert_eq!(parse_list("NAME a b;rm\n- x\n")["name"], "");
        assert!(ok_box("kai-wsl") && ok_box("DESKTOP-1.local") && !ok_box("a b") && !ok_box("") && !ok_box("x;y") && !ok_box("$(x)"));
    }
    #[test]
    fn only_the_setup_script_runs() {
        let (p, a) = setup_args("/home/me/aad", "https://b.example", "labs=/home/me/labs", "linux", 8793, true, Some("linux")).unwrap();
        assert_eq!(p, "ssh");
        assert!(a.last().unwrap().starts_with("sh '/home/me/aad/bridge/setup-box.sh'") && a.last().unwrap().contains("--dry-run"));
        assert!(setup_args("/home/me/aad", "http://b.example", "labs=/x", "n", 8793, true, Some("linux")).is_err());
        assert!(setup_args("/home/me/aad", "https://b.example", "labs=/x", "n", 8793, true, Some("-oProxyCommand=calc")).is_err());
        assert!(setup_args("/home/me/aad", "https://b.example", "labs=/x;$(reboot)", "n", 8793, true, Some("linux")).is_err());
    }
}
