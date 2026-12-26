use serde::Serialize;
use std::path::PathBuf;
use std::process::{Child, Command};
use std::sync::Mutex;
use tauri::{AppHandle, Emitter, Manager, PhysicalPosition, WebviewWindow};
use tauri_plugin_global_shortcut::{Code, GlobalShortcutExt, Modifiers, Shortcut, ShortcutState};

const ENGINE_URL: &str = "http://127.0.0.1:18420";

struct EngineProcess(Mutex<Option<Child>>);

#[derive(Clone, Serialize)]
struct HotkeyEventPayload {
    action: String,
}

#[tauri::command]
fn get_engine_url() -> String {
    ENGINE_URL.to_string()
}

#[tauri::command]
fn set_hud_click_through(app: AppHandle, ignore: bool) -> Result<(), String> {
    if let Some(hud) = app.get_webview_window("hud") {
        hud.set_ignore_cursor_events(ignore)
            .map_err(|e| e.to_string())?;
        let _ = app.emit_to("hud", "hud:mode", serde_json::json!({ "draggable": !ignore }));
    }
    Ok(())
}

#[tauri::command]
fn show_hud(app: AppHandle) -> Result<(), String> {
    if let Some(hud) = app.get_webview_window("hud") {
        hud.show().map_err(|e| e.to_string())?;
    }
    Ok(())
}

#[tauri::command]
fn show_hud_at(app: AppHandle, x: i32, y: i32) -> Result<(), String> {
    if let Some(hud) = app.get_webview_window("hud") {
        hud.set_position(PhysicalPosition::new(x, y))
            .map_err(|e| e.to_string())?;
        hud.set_ignore_cursor_events(true)
            .map_err(|e| e.to_string())?;
        hud.show().map_err(|e| e.to_string())?;
    }
    Ok(())
}

#[tauri::command]
fn hide_hud(app: AppHandle) -> Result<(), String> {
    if let Some(hud) = app.get_webview_window("hud") {
        hud.hide().map_err(|e| e.to_string())?;
    }
    Ok(())
}

#[tauri::command]
fn toggle_hud(app: AppHandle) -> Result<bool, String> {
    if let Some(hud) = app.get_webview_window("hud") {
        let visible = hud.is_visible().map_err(|e| e.to_string())?;
        if visible {
            hud.hide().map_err(|e| e.to_string())?;
            return Ok(false);
        } else {
            hud.set_ignore_cursor_events(true)
                .map_err(|e| e.to_string())?;
            hud.show().map_err(|e| e.to_string())?;
            return Ok(true);
        }
    }
    Ok(false)
}

#[tauri::command]
fn push_hud_payload(app: AppHandle, payload: serde_json::Value) -> Result<(), String> {
    app.emit_to("hud", "hud:update", payload)
        .map_err(|e| e.to_string())
}

fn spawn_python_engine() -> Option<Child> {
    // Resolve project-local Python venv relative to apps/desktop/src-tauri or repo root
    let candidates = [
        PathBuf::from("../../../services/engine/.venv/Scripts/python.exe"),
        PathBuf::from("../../services/engine/.venv/Scripts/python.exe"),
        PathBuf::from("services/engine/.venv/Scripts/python.exe"),
    ];
    let py = candidates.into_iter().find(|p| p.exists())?;
    let engine_dir = py.parent()?.parent()?.parent()?.to_path_buf();

    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        const CREATE_NO_WINDOW: u32 = 0x08000000;
        Command::new(&py)
            .current_dir(&engine_dir)
            .args([
                "-m",
                "uvicorn",
                "app.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                "18420",
                "--log-level",
                "warning",
            ])
            .creation_flags(CREATE_NO_WINDOW)
            .spawn()
            .ok()
    }
    #[cfg(not(windows))]
    {
        Command::new(&py)
            .current_dir(&engine_dir)
            .args([
                "-m",
                "uvicorn",
                "app.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                "18420",
            ])
            .spawn()
            .ok()
    }
}

fn setup_hud_window(hud: &WebviewWindow) {
    let _ = hud.set_ignore_cursor_events(true);
    let _ = hud.hide();
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    let f8_shortcut = Shortcut::new(None::<Modifiers>, Code::F8);
    let f9_shortcut = Shortcut::new(None::<Modifiers>, Code::F9);
    let f10_shortcut = Shortcut::new(None::<Modifiers>, Code::F10);

    tauri::Builder::default()
        .manage(EngineProcess(Mutex::new(None)))
        .plugin(
            tauri_plugin_global_shortcut::Builder::new()
                .with_handler(move |app, shortcut, event| {
                    if event.state() != ShortcutState::Pressed {
                        return;
                    }
                    if shortcut == &f8_shortcut {
                        let _ = toggle_hud(app.clone());
                    } else if shortcut == &f9_shortcut {
                        let _ = app.emit(
                            "hotkey:scan",
                            HotkeyEventPayload {
                                action: "scan_hover".to_string(),
                            },
                        );
                    } else if shortcut == &f10_shortcut {
                        let _ = app.emit(
                            "hotkey:paragon_next",
                            HotkeyEventPayload {
                                action: "paragon_next".to_string(),
                            },
                        );
                    }
                })
                .build(),
        )
        .setup(move |app| {
            if let Some(hud) = app.get_webview_window("hud") {
                setup_hud_window(&hud);
            }
            if let Some(child) = spawn_python_engine() {
                if let Ok(mut guard) = app.state::<EngineProcess>().0.lock() {
                    *guard = Some(child);
                }
            }
            let _ = app.global_shortcut().register(f8_shortcut);
            let _ = app.global_shortcut().register(f9_shortcut);
            let _ = app.global_shortcut().register(f10_shortcut);
            Ok(())
        })
        .on_window_event(|window, event| {
            if window.label() == "main" {
                if let tauri::WindowEvent::Destroyed = event {
                    let app = window.app_handle();
                    if let Ok(mut guard) = app.state::<EngineProcess>().0.lock() {
                        if let Some(mut child) = guard.take() {
                            let _ = child.kill();
                        }
                    }
                    if let Some(hud) = app.get_webview_window("hud") {
                        let _ = hud.close();
                    }
                }
            }
        })
        .invoke_handler(tauri::generate_handler![
            get_engine_url,
            set_hud_click_through,
            show_hud,
            show_hud_at,
            hide_hud,
            toggle_hud,
            push_hud_payload
        ])
        .run(tauri::generate_context!())
        .expect("error while running D4-AutoCraft application");
}
