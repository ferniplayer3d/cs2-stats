// CS2 STATS (escritorio): ventana propia con WebView2 que muestra la interfaz de siempre.
// Arranca el servidor Flask como proceso hijo (o usa el que ya esté funcionando, p. ej. el del
// vigilante) y lo cierra al salir. Cerrar la ventana la manda a la bandeja: el servidor sigue
// registrando el GSI de tus partidas. Nada de esto toca CS2.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod clipenc;

use std::net::{SocketAddr, TcpStream};
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::sync::Mutex;
use std::thread;
use std::time::{Duration, Instant};

use tauri::menu::{Menu, MenuItem};
use tauri::tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent};
use tauri::{AppHandle, Manager, RunEvent, Url, WebviewUrl, WebviewWindowBuilder, WindowEvent};
use tauri_plugin_opener::OpenerExt;

const NO_WINDOW: u32 = 0x0800_0000;
const LOCAL_HOSTS: [&str; 3] = ["127.0.0.1", "localhost", "tauri.localhost"];

/// Servidor que hemos lanzado nosotros (None si ya estaba funcionando).
struct Server(Mutex<Option<Child>>);

fn port() -> u16 {
    std::env::var("CS2STATS_PORT").ok().and_then(|p| p.parse().ok()).unwrap_or(3030)
}

fn server_up(port: u16) -> bool {
    TcpStream::connect_timeout(&SocketAddr::from(([127, 0, 0, 1], port)), Duration::from_millis(300)).is_ok()
}

fn is_root(d: &Path) -> bool {
    d.join("app.py").is_file() && d.join("cs2stats").is_dir()
}

/// Carpeta de la app (la que tiene app.py y el .venv): CS2STATS_ROOT, una carpeta por encima del .exe
/// (al compilar) o, en la versión instalada, la carpeta del proyecto donde se compiló el instalador.
fn find_root() -> Option<PathBuf> {
    if let Ok(r) = std::env::var("CS2STATS_ROOT") {
        let p = PathBuf::from(r);
        if is_root(&p) {
            return Some(p);
        }
    }
    let exe = std::env::current_exe().ok()?;
    // Versión instalada con todo dentro: el código va en «app» junto al .exe (recursos de Tauri)
    if let Some(d) = exe.parent().map(|d| d.join("app")).filter(|d| is_root(d)) {
        return Some(d);
    }
    if let Some(d) = exe.ancestors().find(|d| is_root(d)) {
        return Some(d.to_path_buf());
    }
    // Solo en el .exe de este PC: el instalador (feature «instalador») no lleva la ruta del proyecto dentro
    #[cfg(not(feature = "instalador"))]
    {
        let built = Path::new(env!("CARGO_MANIFEST_DIR")).parent()?;
        if is_root(built) {
            return Some(built.to_path_buf());
        }
    }
    None
}

/// Carpeta de datos del usuario. Igual que cs2stats/config.py: CS2STATS_HOME; en la versión instalada
/// (lleva instalada.txt) %LOCALAPPDATA%\CS2 STATS (datos); si no, la del proyecto.
pub fn data_dir(root: &Path) -> PathBuf {
    let home = if let Some(h) = std::env::var_os("CS2STATS_HOME") {
        PathBuf::from(h)
    } else if root.join("instalada.txt").is_file() {
        let base = std::env::var_os("LOCALAPPDATA").map(PathBuf::from).unwrap_or_else(|| root.to_path_buf());
        base.join("CS2 STATS (datos)")
    } else {
        root.to_path_buf()
    };
    home.join("data")
}

/// Python: el del .venv (proyecto) o el que lleva la versión instalada (carpeta «python»)
fn python_exe(root: &Path) -> Option<PathBuf> {
    [root.join(".venv").join("Scripts").join("python.exe"), root.join("python").join("python.exe")]
        .into_iter()
        .find(|p| p.is_file())
}

/// Deja anotado dónde está este .exe (data\desktop_app.json): el vigilante lo lee para abrir la app
/// de escritorio en vez de la página en Chrome.
fn register_exe(root: &Path, clip_ws_port: Option<u16>) {
    if let Ok(exe) = std::env::current_exe() {
        let info = serde_json::json!({ "exe": exe, "version": env!("CARGO_PKG_VERSION"), "clip_ws_port": clip_ws_port });
        let d = data_dir(root);
        let _ = std::fs::create_dir_all(&d);
        let _ = std::fs::write(d.join("desktop_app.json"), info.to_string());
    }
}

fn spawn_server(root: &Path, port: u16) -> Result<Child, String> {
    use std::os::windows::process::CommandExt;
    let python = python_exe(root).ok_or_else(|| {
        format!("No encuentro Python en {}.\nAbre iniciar.bat una vez para crear el entorno.", root.display())
    })?;
    let data = data_dir(root);
    let _ = std::fs::create_dir_all(&data);
    let log = std::fs::File::create(data.join("servidor-escritorio.log")).map_err(|e| e.to_string())?;
    let log2 = log.try_clone().map_err(|e| e.to_string())?;
    let child = Command::new(python)
        .arg("app.py")
        .current_dir(root)
        .env("CS2STATS_NO_BROWSER", "1")
        .env("CS2STATS_PORT", port.to_string())
        .env("PYTHONUNBUFFERED", "1")
        .env("PYTHONIOENCODING", "utf-8")
        .stdin(Stdio::null())
        .stdout(Stdio::from(log))
        .stderr(Stdio::from(log2))
        .creation_flags(NO_WINDOW)
        .spawn()
        .map_err(|e| format!("No se pudo arrancar el servidor: {e}"))?;
    close_with_app(&child);
    Ok(child)
}

/// Mete el servidor en un «job» de Windows que se cierra con la app: aunque la app se cuelgue o
/// la cierren desde el Administrador de tareas, el servidor no se queda ocupando el puerto.
/// El vigilante se lanza «fuera del job» (BREAKAWAY) y no le afecta.
fn close_with_app(child: &Child) {
    use std::os::windows::io::AsRawHandle;
    use windows_sys::Win32::System::JobObjects::*;
    unsafe {
        let job = CreateJobObjectW(std::ptr::null(), std::ptr::null());
        if job.is_null() {
            return;
        }
        let mut info: JOBOBJECT_EXTENDED_LIMIT_INFORMATION = std::mem::zeroed();
        info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE | JOB_OBJECT_LIMIT_BREAKAWAY_OK;
        SetInformationJobObject(
            job,
            JobObjectExtendedLimitInformation,
            &info as *const _ as *const _,
            std::mem::size_of_val(&info) as u32,
        );
        AssignProcessToJobObject(job, child.as_raw_handle() as _);
        // El handle del job se queda abierto a propósito: Windows lo cierra al terminar la app.
    }
}

fn show_main(app: &AppHandle) {
    if let Some(w) = app.get_webview_window("main") {
        let _ = w.show();
        let _ = w.unminimize();
        let _ = w.set_focus();
    }
}

fn show_error(app: &AppHandle, msg: &str) {
    if let Some(w) = app.get_webview_window("main") {
        let js = format!(
            "(function(){{var m=document.getElementById('msg');m.className='err';m.textContent={};\
             document.getElementById('ring').style.display='none';}})()",
            serde_json::to_string(msg).unwrap_or_default()
        );
        let _ = w.eval(&js);
    }
}

fn is_local(url: &Url) -> bool {
    !matches!(url.scheme(), "http" | "https") || url.host_str().is_some_and(|h| LOCAL_HOSTS.contains(&h))
}

/// Los enlaces externos (Steam, Pricempire…) se abren en tu navegador, no dentro de la app.
const EXTERNAL_LINKS_JS: &str = r#"
(function () {
  const LOCAL = ["127.0.0.1", "localhost", "tauri.localhost"];
  const ext = (u) => {
    try { const x = new URL(u, location.href);
      return /^https?:$/.test(x.protocol) && !LOCAL.includes(x.hostname) ? x.href : null; }
    catch (e) { return null; }
  };
  const go = (u) => { location.href = u; };  // la app frena esta navegación y la abre fuera
  const open0 = window.open;
  window.open = function (u, ...r) { const e = ext(u); if (e) { go(e); return null; } return open0.call(window, u, ...r); };
  document.addEventListener("click", (ev) => {
    const a = ev.target && ev.target.closest && ev.target.closest("a[href]");
    if (!a || a.hasAttribute("download")) return;
    const e = ext(a.href);
    if (e) { ev.preventDefault(); go(e); }
  }, true);
})();
"#;

fn start_server(app: AppHandle) {
    thread::spawn(move || {
        let port = port();
        if !server_up(port) {
            let child = find_root()
                .ok_or_else(|| "No encuentro la carpeta de la app (la que tiene app.py).".to_string())
                .and_then(|root| spawn_server(&root, port));
            match child {
                Ok(c) => *app.state::<Server>().0.lock().unwrap() = Some(c),
                Err(e) => return show_error(&app, &e),
            }
            let t0 = Instant::now();
            while !server_up(port) {
                if let Some(c) = app.state::<Server>().0.lock().unwrap().as_mut() {
                    if let Ok(Some(st)) = c.try_wait() {
                        return show_error(&app, &format!(
                            "El servidor se cerró al arrancar ({st}).\nMira data\\servidor-escritorio.log"));
                    }
                }
                if t0.elapsed() > Duration::from_secs(90) {
                    return show_error(&app, "El servidor tarda demasiado en arrancar.\nMira data\\servidor-escritorio.log");
                }
                thread::sleep(Duration::from_millis(200));
            }
        }
        if let Some(w) = app.get_webview_window("main") {
            let _ = w.navigate(Url::parse(&format!("http://127.0.0.1:{port}/")).unwrap());
        }
    });
}

/// «--oculta»: arranca solo en la bandeja (lo usa el vigilante al abrir CS2, para no tapar el juego)
fn hidden_arg<S: AsRef<str>>(args: &[S]) -> bool {
    args.iter().any(|a| a.as_ref() == "--oculta")
}

/// «--salir»: cierra la app que ya está abierta (lo usa el actualizador antes de cambiar los archivos)
fn quit_arg<S: AsRef<str>>(args: &[S]) -> bool {
    args.iter().any(|a| a.as_ref() == "--salir")
}

fn main() {
    let start_hidden = hidden_arg(&std::env::args().collect::<Vec<_>>());
    if quit_arg(&std::env::args().collect::<Vec<_>>()) && !server_up(port()) {
        return; // no había ninguna abierta: no hay nada que cerrar
    }
    tauri::Builder::default()
        // Una sola instancia: abrirla otra vez trae al frente la que ya está (salvo que la pidan oculta)
        .plugin(tauri_plugin_single_instance::init(|app, args, _cwd| {
            if quit_arg(&args) {
                app.exit(0) // el servidor se cierra con ella (job de Windows)
            } else if !hidden_arg(&args) {
                show_main(app)
            }
        }))
        .plugin(tauri_plugin_opener::init())
        .manage(Server(Mutex::new(None)))
        .setup(move |app| {
            if quit_arg(&std::env::args().collect::<Vec<_>>()) {
                std::process::exit(0); // «--salir» sin otra ventana abierta: nada que cerrar
            }
            let handle = app.handle().clone();
            if let Some(root) = find_root() {
                // Codificador de clips en Rust (fase 5): la página lo encuentra a través del servidor
                let clip_port = clipenc::start(root.clone(), port());
                register_exe(&root, clip_port);
            }
            WebviewWindowBuilder::new(app, "main", WebviewUrl::App("index.html".into()))
                .title("CS2 STATS")
                .visible(!start_hidden)
                .inner_size(1440.0, 900.0)
                .min_inner_size(960.0, 600.0)
                .center()
                .background_color(tauri::window::Color(16, 11, 26, 255))
                .initialization_script(EXTERNAL_LINKS_JS)
                .on_navigation(move |url| {
                    if is_local(url) {
                        return true;
                    }
                    let _ = handle.opener().open_url(url.as_str(), None::<&str>);
                    false
                })
                .build()?;

            let abrir = MenuItem::with_id(app, "abrir", "Abrir CS2 STATS", true, None::<&str>)?;
            let salir = MenuItem::with_id(app, "salir", "Salir (deja de registrar partidas)", true, None::<&str>)?;
            let menu = Menu::with_items(app, &[&abrir, &salir])?;
            TrayIconBuilder::with_id("bandeja")
                .icon(app.default_window_icon().unwrap().clone())
                .tooltip("CS2 STATS")
                .menu(&menu)
                .show_menu_on_left_click(false)
                .on_menu_event(|app, e| match e.id.as_ref() {
                    "abrir" => show_main(app),
                    "salir" => app.exit(0),
                    _ => {}
                })
                .on_tray_icon_event(|tray, e| {
                    if let TrayIconEvent::Click { button: MouseButton::Left, button_state: MouseButtonState::Up, .. } = e {
                        show_main(tray.app_handle());
                    }
                })
                .build(app)?;

            start_server(app.handle().clone());
            Ok(())
        })
        .on_window_event(|w, e| {
            // Cerrar la ventana = a la bandeja; el servidor sigue registrando tus partidas
            if let WindowEvent::CloseRequested { api, .. } = e {
                api.prevent_close();
                let _ = w.hide();
            }
        })
        .build(tauri::generate_context!())
        .expect("no se pudo crear la app")
        .run(|app, ev| {
            if let RunEvent::Exit = ev {
                if let Some(mut c) = app.state::<Server>().0.lock().unwrap().take() {
                    let _ = c.kill();
                    let _ = c.wait();
                }
            }
        });
}
