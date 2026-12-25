//! Claude Sessions for the Mac: an icon in the menu bar that runs the bridge, and one window to set it up in.

mod bridge;

use bridge::Bridge;
use serde_json::{json, Value};
use std::path::PathBuf;
use std::sync::mpsc::{channel, Sender};
use std::sync::Mutex;
use std::time::Duration;
use tauri::menu::{CheckMenuItem, Menu, MenuItem, PredefinedMenuItem};
use tauri::tray::TrayIconBuilder;
use tauri::ActivationPolicy::{Accessory, Regular};
use tauri::{AppHandle, Emitter, Manager, RunEvent, WebviewUrl, WebviewWindowBuilder, WindowEvent, Wry};
use tauri_plugin_autostart::ManagerExt;
use tauri_plugin_opener::OpenerExt;

const PAGE: &str = "https://github.com/BananaAficionado/pebble-claude-sessions";

struct Shell {
    bridge: Bridge,
    awake: Sender<bool>,
    /// The last thing the bridge said about itself, for a window that has just opened.
    now: Mutex<Value>,
    items: Mutex<Vec<(&'static str, MenuItem<Wry>)>>,
    checks: Mutex<Vec<(&'static str, CheckMenuItem<Wry>)>>,
}

fn shell(app: &AppHandle) -> tauri::State<'_, Shell> {
    app.state::<Shell>()
}

/// The same folder as the bridge's, which tests move.
fn folder() -> PathBuf {
    let home = || PathBuf::from(std::env::var_os("HOME").unwrap_or_default()).join("Library/Application Support/claude-sessions");
    std::env::var_os("CLAUDE_SESSIONS_HOME").map(PathBuf::from).unwrap_or_else(home)
}

fn testing() -> bool {
    std::env::var_os("CLAUDE_SESSIONS_HOME").is_some()
}

/// Run from the disk image or from where macOS puts a new download, it would be gone at the next login.
fn misplaced() -> bool {
    let here = std::env::current_exe().unwrap_or_default().to_string_lossy().into_owned();
    here.starts_with("/Volumes/") || here.contains("/AppTranslocation/")
}

// Choices about the app itself. Everything else is the bridge's.

fn prefs() -> Value {
    let saved = std::fs::read(folder().join("app.json")).ok().and_then(|b| serde_json::from_slice::<Value>(&b).ok());
    saved.filter(Value::is_object).unwrap_or_else(|| json!({}))
}

fn pref(app: &AppHandle, name: &str) -> bool {
    if name == "login" {
        return !testing() && app.autolaunch().is_enabled().unwrap_or(false);
    }
    prefs()[name].as_bool().unwrap_or(false)
}

fn set_pref(app: &AppHandle, name: &str, on: bool) {
    let mut all = prefs();
    all[name] = json!(on);
    let _ = std::fs::write(folder().join("app.json"), all.to_string());
    if name == "login" && !testing() {
        let auto = app.autolaunch();
        let _ = if on { auto.enable() } else { auto.disable() };
    }
    apply_prefs(app);
}

fn apply_prefs(app: &AppHandle) {
    let _ = shell(app).awake.send(pref(app, "awake"));
    for (name, item) in shell(app).checks.lock().unwrap().iter() {
        let _ = item.set_checked(pref(app, name));
    }
}

/// Holds the Mac awake from a thread of its own.
fn keeper() -> Sender<bool> {
    let (tell, told) = channel::<bool>();
    std::thread::spawn(move || {
        let mut held = None;
        while let Ok(on) = told.recv() {
            if on && held.is_none() {
                held = keepawake::Builder::default()
                    .idle(true)
                    .display(false)
                    .reason("So your watch can reach it")
                    .app_name("Claude Sessions")
                    .app_reverse_domain("io.github.bananaaficionado.claudesessions")
                    .create()
                    .ok();
            } else if !on {
                held = None;
            }
        }
    });
    tell
}

fn show(app: &AppHandle) {
    let window = match app.get_webview_window("main") {
        Some(w) => w,
        None => {
            let made = WebviewWindowBuilder::new(app, "main", WebviewUrl::App("index.html".into()))
                .title("Claude Sessions")
                .inner_size(560.0, 740.0)
                .min_inner_size(440.0, 480.0)
                .on_navigation(|url| url.scheme() == "tauri")
                .build();
            let Ok(w) = made else { return };
            w
        }
    };
    let _ = app.set_activation_policy(Regular);
    let _ = window.show();
    let _ = window.unminimize();
    let _ = window.set_focus();
}

// What the window can ask for.

fn look(app: &AppHandle) -> Value {
    let state = shell(app).bridge.ask("state", json!({}));
    json!({
        "version": app.package_info().version.to_string(),
        "error": shell(app).bridge.error(),
        "misplaced": misplaced(),
        "prefs": {"login": pref(app, "login"), "awake": pref(app, "awake")},
        "state": state.unwrap_or(Value::Null),
    })
}

#[tauri::command(async)]
fn now(app: AppHandle) -> Value {
    let now = shell(&app).now.lock().unwrap().clone();
    if now["state"].is_null() { look(&app) } else { now }
}

#[tauri::command(async)]
fn ask(app: AppHandle, what: String, fields: Value) -> Result<Value, String> {
    if !["on", "off", "pair", "new_code", "sign_in", "summaries", "updates"].contains(&what.as_str()) {
        return Err("That isn't something it can do.".into());
    }
    if what == "on" && misplaced() {
        return Err("Move Claude Sessions to your Applications folder first, and open it from there.".into());
    }
    let mut fields = fields;
    if what == "updates" {
        fields = json!({"version": app.package_info().version.to_string()});
    }
    let answer = shell(&app).bridge.ask(&what, fields)?;
    if what == "on" && prefs()["login"].is_null() {
        set_pref(&app, "login", true);
    }
    refresh(&app);
    Ok(answer)
}

#[tauri::command(async)]
fn choose(app: AppHandle, what: String, on: bool) {
    if ["login", "awake"].contains(&what.as_str()) {
        set_pref(&app, &what, on);
        refresh(&app);
    }
}

#[tauri::command(async)]
fn visit(app: AppHandle, what: String) -> Result<(), String> {
    let opener = app.opener();
    let done = match what.as_str() {
        "claude" => opener.open_url("https://claude.com/product/claude-code", None::<&str>),
        "tailscale" => opener.open_url("https://tailscale.com/download", None::<&str>),
        "tailscale_app" => opener.open_path("/Applications/Tailscale.app", None::<&str>),
        "guide" => opener.open_url(format!("{PAGE}/blob/main/docs/setup.md"), None::<&str>),
        "release" => opener.open_url(format!("{PAGE}/releases/latest"), None::<&str>),
        "watch" => match app.path().resource_dir() {
            Ok(inside) => opener.reveal_item_in_dir(inside.join("watch/Claude Sessions.pbw")),
            Err(e) => return Err(e.to_string()),
        },
        _ => return Err("There's nothing there.".into()),
    };
    done.map_err(|e| e.to_string())
}

// The menu bar

/// One line about everything, for the top of the menu.
fn sentence(state: &Value) -> String {
    if state.is_null() {
        return "Starting…".into();
    }
    if state["on"] != true {
        return "Not set up yet".into();
    }
    let count = |names: &[&str]| state["sessions"].as_array().map(|a| a.iter().filter(|s| names.contains(&s["state"].as_str().unwrap_or(""))).count()).unwrap_or(0);
    let (needs, working) = (count(&["needs", "asks", "waiting"]), count(&["working"]));
    match (needs, working) {
        (0, 0) => "Nothing is running".into(),
        (0, w) => format!("{w} working"),
        (n, 0) => format!("{n} waiting for you"),
        (n, w) => format!("{n} waiting for you, {w} working"),
    }
}

fn phone(state: &Value) -> &'static str {
    match (state["on"] == true, state["paired"] == true, state["near"] == true, state["tailscale"] == "on") {
        (false, ..) => "",
        (_, _, _, false) => "Tailscale is off, so the phone can't connect",
        (_, false, ..) => "No phone paired yet",
        (_, _, true, _) => "Phone connected",
        _ => "Phone not connected right now",
    }
}

fn refresh(app: &AppHandle) {
    let now = look(app);
    *shell(app).now.lock().unwrap() = now.clone();
    let _ = app.emit("now", &now);
    let state = &now["state"];
    let needs = state["sessions"].as_array().map(|a| a.iter().filter(|s| s["state"] == "needs").count()).unwrap_or(0);
    let (top, second) = (sentence(state), phone(state));
    let on = state["on"] == true;
    let app2 = app.clone();
    let _ = app.run_on_main_thread(move || {
        for (name, item) in shell(&app2).items.lock().unwrap().iter() {
            let _ = match *name {
                "top" => item.set_text(&top),
                "second" => item.set_text(if second.is_empty() { "Open it to connect your watch" } else { second }),
                _ => item.set_enabled(on),
            };
        }
        if let Some(tray) = app2.tray_by_id("tray") {
            let _ = tray.set_title(if needs > 0 { Some(needs.to_string()) } else { None });
            let _ = tray.set_tooltip(Some(format!("Claude Sessions: {top}")));
        }
    });
}

fn build_tray(app: &AppHandle) -> tauri::Result<()> {
    let item = |id: &str, text: &str, on: bool| MenuItem::with_id(app, id, text, on, None::<&str>);
    let check = |id: &str, text: &str| CheckMenuItem::with_id(app, id, text, true, pref(app, id), None::<&str>);
    let line = || PredefinedMenuItem::separator(app);
    let (top, second, pair) = (item("top", "Starting…", false)?, item("second", " ", false)?, item("pair", "Copy Pairing Code", false)?);
    let (login, awake) = (check("login", "Open at Login")?, check("awake", "Keep This Mac Awake")?);
    let menu = Menu::with_items(
        app,
        &[&top, &second, &line()?, &item("open", "Open Claude Sessions", true)?, &pair, &line()?, &login, &awake, &line()?, &item("quit", "Quit Claude Sessions", true)?],
    )?;
    *shell(app).items.lock().unwrap() = vec![("top", top), ("second", second), ("pair", pair)];
    *shell(app).checks.lock().unwrap() = vec![("login", login), ("awake", awake)];
    TrayIconBuilder::with_id("tray")
        .icon(tauri::include_image!("icons/tray.png"))
        .icon_as_template(true)
        .tooltip("Claude Sessions")
        .menu(&menu)
        .show_menu_on_left_click(true)
        .on_menu_event(|app, event| match event.id().as_ref() {
            "open" => show(app),
            "quit" => app.exit(0),
            "pair" => {
                let app = app.clone();
                std::thread::spawn(move || {
                    // Anything that goes wrong is explained in the window.
                    if shell(&app).bridge.ask("pair", json!({})).is_err() {
                        let inner = app.clone();
                        let _ = app.run_on_main_thread(move || show(&inner));
                    }
                });
            }
            what @ ("login" | "awake") => set_pref(app, what, !pref(app, what)),
            _ => {}
        })
        .build(app)?;
    Ok(())
}

fn main() {
    // Started at login, it keeps to its icon.
    let quiet = std::env::args().any(|a| a == "--hidden");
    let mut builder = tauri::Builder::default();
    if !testing() {
        builder = builder.plugin(tauri_plugin_single_instance::init(|app, _, _| show(app)));
    }
    let app = builder
        .plugin(tauri_plugin_opener::init())
        .plugin(tauri_plugin_autostart::init(tauri_plugin_autostart::MacosLauncher::LaunchAgent, Some(vec!["--hidden"])))
        .invoke_handler(tauri::generate_handler![now, ask, choose, visit])
        .manage(Shell { bridge: Bridge::default(), awake: keeper(), now: Mutex::new(json!({})), items: Mutex::default(), checks: Mutex::default() })
        .setup(move |app| {
            let app = app.handle();
            let program = app.path().resource_dir()?.join("bridge/claude-sessions-bridge");
            shell(app).bridge.keep(program, folder());
            build_tray(app)?;
            apply_prefs(app);
            if quiet {
                let _ = app.set_activation_policy(Accessory);
            } else {
                show(app);
            }
            let app = app.clone();
            std::thread::spawn(move || loop {
                refresh(&app);
                let watched = app.get_webview_window("main").map(|w| w.is_visible().unwrap_or(false)).unwrap_or(false);
                let starting = shell(&app).now.lock().unwrap()["state"].is_null();
                std::thread::sleep(Duration::from_millis(if starting { 300 } else if watched { 1500 } else { 5000 }));
            });
            Ok(())
        })
        .on_window_event(|window, event| {
            // Closing the window leaves it running. Quitting is in the menu.
            if let WindowEvent::CloseRequested { api, .. } = event {
                api.prevent_close();
                let _ = window.hide();
                let _ = window.app_handle().set_activation_policy(Accessory);
            }
        })
        .build(tauri::generate_context!())
        .expect("Claude Sessions couldn't start");
    app.run(|app, event| match event {
        RunEvent::Exit => shell(app).bridge.stop(),
        RunEvent::Reopen { .. } => show(app),
        _ => {}
    });
}
