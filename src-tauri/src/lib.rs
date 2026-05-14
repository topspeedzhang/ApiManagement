use std::collections::HashMap;
use std::path::PathBuf;
use std::process::{Child, Command};
use std::sync::{Arc, Mutex};
use std::time::Duration;

use tauri::{AppHandle, Manager};

#[cfg(target_os = "macos")]
mod biometric;

// ---------------------------------------------------------------------------
// Backend process state (Arc so it can be cloned into closures)
// ---------------------------------------------------------------------------

type BackendHandle = Arc<Mutex<Option<Child>>>;

// ---------------------------------------------------------------------------
// Commands exposed to the frontend WebView
// ---------------------------------------------------------------------------

/// Forward an HTTP request to the FastAPI backend via Unix Domain Socket.
#[tauri::command]
async fn api_request(
    method: String,
    path: String,
    body: Option<String>,
    headers: Option<HashMap<String, String>>,
    app: AppHandle,
) -> Result<serde_json::Value, String> {
    let socket_path = get_socket_path(&app)?;
    tokio_uds_request(&method, &path, body.as_deref(), headers.as_ref(), &socket_path)
        .await
        .map_err(|e| e.to_string())
}

/// Return the current backend status (pid, socket path).
#[tauri::command]
fn backend_status(app: AppHandle) -> serde_json::Value {
    get_runtime_json(&app).unwrap_or_else(|_| serde_json::json!({"running": false}))
}

// ---------------------------------------------------------------------------
// Biometric / Keychain commands (macOS only)
// ---------------------------------------------------------------------------

/// Return true if Touch ID (or Face ID) is available and enrolled on this Mac.
#[tauri::command]
async fn biometric_available() -> bool {
    #[cfg(target_os = "macos")]
    {
        biometric::is_available()
    }
    #[cfg(not(target_os = "macos"))]
    {
        false
    }
}

/// Prompt the user for Touch ID.  Resolves on success, rejects with an error
/// string on failure or cancellation.
#[tauri::command]
async fn biometric_authenticate(reason: String) -> Result<(), String> {
    #[cfg(target_os = "macos")]
    {
        tokio::task::spawn_blocking(move || biometric::authenticate(&reason))
            .await
            .map_err(|e| e.to_string())?
    }
    #[cfg(not(target_os = "macos"))]
    {
        let _ = reason;
        Err("Biometric authentication is not supported on this platform.".to_owned())
    }
}

/// Store a secret string in the macOS Keychain under the vault service account.
#[tauri::command]
fn keychain_store(secret: String) -> Result<(), String> {
    #[cfg(target_os = "macos")]
    {
        biometric::keychain_store(&secret)
    }
    #[cfg(not(target_os = "macos"))]
    {
        let _ = secret;
        Err("Keychain not available on this platform.".to_owned())
    }
}

/// Load the stored secret from the macOS Keychain.
/// Returns `None` if no entry exists (biometric not configured).
#[tauri::command]
fn keychain_load() -> Result<Option<String>, String> {
    #[cfg(target_os = "macos")]
    {
        biometric::keychain_load()
    }
    #[cfg(not(target_os = "macos"))]
    {
        Ok(None)
    }
}

/// Remove the vault entry from the macOS Keychain (idempotent).
#[tauri::command]
fn keychain_delete() -> Result<(), String> {
    #[cfg(target_os = "macos")]
    {
        biometric::keychain_delete()
    }
    #[cfg(not(target_os = "macos"))]
    {
        Ok(())
    }
}

// ---------------------------------------------------------------------------
// Unix socket HTTP client
// ---------------------------------------------------------------------------

#[cfg(unix)]
async fn tokio_uds_request(
    method: &str,
    path: &str,
    body: Option<&str>,
    extra_headers: Option<&HashMap<String, String>>,
    socket_path: &str,
) -> Result<serde_json::Value, Box<dyn std::error::Error + Send + Sync>> {
    use tokio::io::{AsyncReadExt, AsyncWriteExt};
    use tokio::net::UnixStream;

    let mut stream = UnixStream::connect(socket_path).await?;

    let body_bytes = body.unwrap_or("").as_bytes();

    // Build extra header lines from the caller-supplied map
    let extra_header_lines: String = extra_headers
        .map(|h| {
            h.iter()
                .map(|(k, v)| format!("{k}: {v}\r\n"))
                .collect::<String>()
        })
        .unwrap_or_default();

    let request = format!(
        "{method} {path} HTTP/1.1\r\n\
         Host: localhost\r\n\
         Content-Type: application/json\r\n\
         Content-Length: {}\r\n\
         Accept: application/json\r\n\
         Connection: close\r\n\
         {extra_header_lines}\r\n",
        body_bytes.len()
    );

    stream.write_all(request.as_bytes()).await?;
    if !body_bytes.is_empty() {
        stream.write_all(body_bytes).await?;
    }

    let mut response = Vec::new();
    stream.read_to_end(&mut response).await?;

    let response_str = String::from_utf8_lossy(&response);
    let (headers_part, raw_body) = response_str
        .split_once("\r\n\r\n")
        .ok_or("Malformed HTTP response")?;

    let status_code: u16 = headers_part
        .lines()
        .next()
        .unwrap_or("")
        .split_whitespace()
        .nth(1)
        .and_then(|s| s.parse().ok())
        .unwrap_or(0);

    // Detect chunked transfer encoding and decode if needed.
    let is_chunked = headers_part
        .lines()
        .any(|l| l.to_ascii_lowercase().starts_with("transfer-encoding:") && l.contains("chunked"));

    let body_part: String = if is_chunked {
        decode_chunked(raw_body)
    } else {
        raw_body.to_string()
    };

    let json_body: serde_json::Value = if body_part.is_empty() || body_part.trim() == "null" {
        serde_json::json!(null)
    } else {
        serde_json::from_str(&body_part)
            .unwrap_or_else(|_| serde_json::json!({"_raw": body_part}))
    };

    Ok(serde_json::json!({
        "status": status_code,
        "body": json_body,
    }))
}

/// Decode an HTTP/1.1 chunked transfer-encoded body into a plain string.
///
/// Format: each chunk is `<hex-size>\r\n<data>\r\n`; terminated by `0\r\n\r\n`.
fn decode_chunked(input: &str) -> String {
    let mut out = String::new();
    let mut remaining = input;
    loop {
        // Read chunk size line
        let Some(crlf) = remaining.find("\r\n") else { break };
        let size_str = remaining[..crlf].split(';').next().unwrap_or("").trim();
        let size = usize::from_str_radix(size_str, 16).unwrap_or(0);
        if size == 0 {
            break;
        }
        remaining = &remaining[crlf + 2..];
        if remaining.len() < size {
            // Truncated chunk — take what we have
            out.push_str(remaining);
            break;
        }
        out.push_str(&remaining[..size]);
        remaining = &remaining[size..];
        // Skip the trailing CRLF after the chunk data
        if remaining.starts_with("\r\n") {
            remaining = &remaining[2..];
        }
    }
    out
}

#[cfg(not(unix))]
async fn tokio_uds_request(
    _method: &str,
    _path: &str,
    _body: Option<&str>,
    _socket_path: &str,
) -> Result<serde_json::Value, Box<dyn std::error::Error + Send + Sync>> {
    Err("Unix Domain Sockets not supported on this platform".into())
}

// ---------------------------------------------------------------------------
// Runtime JSON helpers
// ---------------------------------------------------------------------------

fn runtime_json_path(app: &AppHandle) -> PathBuf {
    app.path()
        .app_data_dir()
        .unwrap_or_else(|_| PathBuf::from("."))
        .join("runtime.json")
}

fn get_runtime_json(app: &AppHandle) -> Result<serde_json::Value, String> {
    let path = runtime_json_path(app);
    let text = std::fs::read_to_string(&path)
        .map_err(|e| format!("Cannot read runtime.json: {e}"))?;
    serde_json::from_str(&text).map_err(|e| format!("Invalid runtime.json: {e}"))
}

fn get_socket_path(app: &AppHandle) -> Result<String, String> {
    let json = get_runtime_json(app)?;
    json["socket"]
        .as_str()
        .map(|s| s.to_owned())
        .ok_or_else(|| "runtime.json missing 'socket' field".to_owned())
}

// ---------------------------------------------------------------------------
// Backend process management
// ---------------------------------------------------------------------------

fn find_backend_binary(app: &AppHandle) -> Option<PathBuf> {
    // Production: bundled sidecar
    if let Ok(resource_dir) = app.path().resource_dir() {
        let bundled = resource_dir.join("accountmgmt-backend");
        if bundled.exists() {
            return Some(bundled);
        }
    }

    // Development: walk up to find backend/.venv
    let mut dir = std::env::current_dir().ok()?;
    for _ in 0..6 {
        let candidate = dir
            .join("backend")
            .join(".venv")
            .join("bin")
            .join("accountmgmt-backend");
        if candidate.exists() {
            return Some(candidate);
        }
        if let Some(parent) = dir.parent() {
            dir = parent.to_owned();
        } else {
            break;
        }
    }
    None
}

fn start_backend(app: &AppHandle) -> Result<Child, String> {
    let binary = find_backend_binary(app)
        .ok_or_else(|| "Backend binary not found".to_owned())?;

    Command::new(&binary)
        .spawn()
        .map_err(|e| format!("Failed to start backend: {e}"))
}

fn wait_for_backend(app: &AppHandle, max_wait_ms: u64) -> bool {
    let start = std::time::Instant::now();
    loop {
        if let Ok(socket) = get_socket_path(app) {
            if std::path::Path::new(&socket).exists() {
                return true;
            }
        }
        if start.elapsed().as_millis() as u64 >= max_wait_ms {
            return false;
        }
        std::thread::sleep(Duration::from_millis(200));
    }
}

// ---------------------------------------------------------------------------
// App entry point
// ---------------------------------------------------------------------------

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    // Use Arc<Mutex<...>> so it can be cloned into multiple closures.
    let backend_handle: BackendHandle = Arc::new(Mutex::new(None));

    // Clone for the setup closure
    let handle_for_setup = backend_handle.clone();
    // Clone for the window-event closure
    let handle_for_events = backend_handle.clone();

    tauri::Builder::default()
        .plugin(tauri_plugin_opener::init())
        .setup(move |app| {
            let app_handle = app.handle().clone();
            match start_backend(&app_handle) {
                Ok(child) => {
                    *handle_for_setup.lock().unwrap() = Some(child);
                    if wait_for_backend(&app_handle, 8000) {
                        eprintln!("[accountmgmt] Backend ready");
                    } else {
                        eprintln!("[accountmgmt] Backend did not start in time");
                    }
                }
                Err(e) => {
                    eprintln!("[accountmgmt] Failed to start backend: {e}");
                }
            }
            Ok(())
        })
        .on_window_event(move |_window, event| {
            if let tauri::WindowEvent::CloseRequested { .. } = event {
                if let Ok(mut guard) = handle_for_events.lock() {
                    if let Some(mut child) = guard.take() {
                        let _ = child.kill();
                    }
                }
            }
        })
        .invoke_handler(tauri::generate_handler![
            api_request,
            backend_status,
            biometric_available,
            biometric_authenticate,
            keychain_store,
            keychain_load,
            keychain_delete,
        ])
        .run(tauri::generate_context!())
        .expect("error while running tauri application");
}
