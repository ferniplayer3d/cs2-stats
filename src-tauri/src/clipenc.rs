//! Codificador de clips en Rust (fase 5): mismo trabajo que cs2stats/clipenc.py, pero dentro de la app de
//! escritorio y sin el límite de Python al recibir los fotogramas.
//!
//! Protocolo (un WebSocket por vídeo, en ws://127.0.0.1:<puerto>/clip):
//!   1. la página manda un texto JSON con la configuración (tamaño, códec, color, calidad, nombre)
//!   2. responde {"ready":true,"name":…}
//!   3. la página manda cada fotograma RGBA como mensaje binario; tras cada uno responde "ok"
//!   4. la página manda el texto "fin"; se cierra ffmpeg y responde {"done":true,…} con el archivo guardado
//!   Si la conexión se corta antes de "fin" (Cancelar), se para ffmpeg y se borra el archivo a medias.
//! Solo escucha en 127.0.0.1 y solo acepta la página de la propia app (cabecera Origin).

use std::io::{self, BufReader, Read, Write};
use std::net::{TcpListener, TcpStream};
use std::os::windows::process::CommandExt;
use std::path::{Path, PathBuf};
use std::process::{Child, ChildStdin, Command, Stdio};
use std::sync::mpsc::sync_channel;
use std::thread;
use std::time::{Duration, Instant};

use base64::Engine;
use serde_json::{json, Value};
use sha1::{Digest, Sha1};

const NO_WINDOW: u32 = 0x0800_0000;
const FPS: u32 = 60;
const WS_GUID: &[u8] = b"258EAFA5-E914-47DA-95CA-C5AB0DC85B11";

/// Pone en marcha el receptor en un puerto libre y devuelve el puerto.
pub fn start(root: PathBuf, server_port: u16) -> Option<u16> {
    let l = TcpListener::bind(("127.0.0.1", 0)).ok()?;
    let port = l.local_addr().ok()?.port();
    thread::spawn(move || {
        for s in l.incoming().flatten() {
            let root = root.clone();
            thread::spawn(move || {
                let _ = handle(s, &root, server_port);
            });
        }
    });
    Some(port)
}

fn handle(mut s: TcpStream, root: &Path, server_port: u16) -> io::Result<()> {
    s.set_read_timeout(Some(Duration::from_secs(30)))?;
    let mut head = Vec::new();
    let mut b = [0u8; 1024];
    while !head.windows(4).any(|w| w == b"\r\n\r\n") {
        let n = s.read(&mut b)?;
        if n == 0 || head.len() > 16384 {
            return Ok(());
        }
        head.extend_from_slice(&b[..n]);
    }
    let head = String::from_utf8_lossy(&head);
    let mut lines = head.split("\r\n");
    let path = lines.next().and_then(|l| l.split(' ').nth(1)).unwrap_or("");
    let (mut origin, mut key) = ("", "");
    for l in lines {
        if let Some((k, v)) = l.split_once(':') {
            match k.trim().to_ascii_lowercase().as_str() {
                "origin" => origin = v.trim(),
                "sec-websocket-key" => key = v.trim(),
                _ => {}
            }
        }
    }
    let ok_origin = origin == format!("http://127.0.0.1:{server_port}") || origin == format!("http://localhost:{server_port}");
    if path != "/clip" || !ok_origin || key.is_empty() {
        s.write_all(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\n\r\n")?;
        return Ok(());
    }
    let mut h = Sha1::new();
    h.update(key.as_bytes());
    h.update(WS_GUID);
    let acc = base64::engine::general_purpose::STANDARD.encode(h.finalize());
    write!(s, "HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: {acc}\r\n\r\n")?;
    s.set_read_timeout(Some(Duration::from_secs(120)))?;
    let _ = s.set_nodelay(true);
    if let Err(e) = session(&mut s, root) {
        let _ = send_text(&mut s, &format!("err:{e}"));
    }
    let _ = s.write_all(&[0x88, 0x00]); // cierre
    Ok(())
}

// ------------------------------------------------------------------ marcos WebSocket
struct Head {
    fin: bool,
    op: u8,
    len: usize,
    mask: [u8; 4],
}

fn read_head(r: &mut impl Read) -> io::Result<Head> {
    let mut b = [0u8; 2];
    r.read_exact(&mut b)?;
    let mut len = (b[1] & 0x7f) as u64;
    if len == 126 {
        let mut e = [0u8; 2];
        r.read_exact(&mut e)?;
        len = u16::from_be_bytes(e) as u64;
    } else if len == 127 {
        let mut e = [0u8; 8];
        r.read_exact(&mut e)?;
        len = u64::from_be_bytes(e);
    }
    if b[1] & 0x80 == 0 {
        return Err(io::Error::new(io::ErrorKind::InvalidData, "mensaje sin máscara"));
    }
    let mut mask = [0u8; 4];
    r.read_exact(&mut mask)?;
    Ok(Head { fin: b[0] & 0x80 != 0, op: b[0] & 0x0f, len: len as usize, mask })
}

fn unmask(buf: &mut [u8], m: [u8; 4]) {
    let w = u32::from_ne_bytes(m);
    let mut it = buf.chunks_exact_mut(4);
    for c in &mut it {
        let v = u32::from_ne_bytes([c[0], c[1], c[2], c[3]]) ^ w;
        c.copy_from_slice(&v.to_ne_bytes());
    }
    for (i, x) in it.into_remainder().iter_mut().enumerate() {
        *x ^= m[i];
    }
}

fn send_text(s: &mut TcpStream, t: &str) -> io::Result<()> {
    let b = t.as_bytes();
    let mut f = vec![0x81u8];
    if b.len() < 126 {
        f.push(b.len() as u8);
    } else if b.len() < 65536 {
        f.push(126);
        f.extend_from_slice(&(b.len() as u16).to_be_bytes());
    } else {
        f.push(127);
        f.extend_from_slice(&(b.len() as u64).to_be_bytes());
    }
    f.extend_from_slice(b);
    s.write_all(&f)
}

fn read_text(r: &mut impl Read) -> Result<String, String> {
    let mut out = Vec::new();
    loop {
        let h = read_head(r).map_err(|e| e.to_string())?;
        if h.op == 8 {
            return Err("cerrado".into());
        }
        if h.len > 65536 {
            return Err("mensaje demasiado grande".into());
        }
        let mut b = vec![0u8; h.len];
        r.read_exact(&mut b).map_err(|e| e.to_string())?;
        unmask(&mut b, h.mask);
        out.extend_from_slice(&b);
        if h.fin {
            return String::from_utf8(out).map_err(|_| "texto no válido".into());
        }
    }
}

// ------------------------------------------------------------------ el vídeo
struct Job {
    child: Child,
    path: PathBuf,
    log: PathBuf,
    done: bool,
}

impl Drop for Job {
    // Si no se terminó bien (cancelado o error), fuera ffmpeg y el archivo a medias
    fn drop(&mut self) {
        if !self.done {
            let _ = self.child.kill();
            let _ = self.child.wait();
            let _ = std::fs::remove_file(&self.path);
        }
    }
}

impl Job {
    fn log_tail(&self) -> String {
        let t = std::fs::read_to_string(&self.log).unwrap_or_default();
        let t = t.trim();
        t.chars().rev().take(400).collect::<Vec<_>>().into_iter().rev().collect()
    }
}

fn ffmpeg_path() -> Option<PathBuf> {
    if let Some(p) = std::env::var_os("PATH") {
        for d in std::env::split_paths(&p) {
            let f = d.join("ffmpeg.exe");
            if f.is_file() {
                return Some(f);
            }
        }
    }
    let pk = PathBuf::from(std::env::var_os("LOCALAPPDATA")?).join("Microsoft").join("WinGet").join("Packages");
    for e in std::fs::read_dir(pk).ok()?.flatten() {
        if !e.file_name().to_string_lossy().contains("FFmpeg") {
            continue;
        }
        for sub in std::fs::read_dir(e.path()).into_iter().flatten().flatten() {
            let f = sub.path().join("bin").join("ffmpeg.exe");
            if f.is_file() {
                return Some(f);
            }
        }
    }
    None
}

/// La carpeta elegida en la app (el servidor la deja en data\clips_dir.txt); si no, Vídeos\CS2 FerniPlayer
fn clips_dir(root: &Path) -> PathBuf {
    if let Ok(t) = std::fs::read_to_string(crate::data_dir(root).join("clips_dir.txt")) {
        if !t.trim().is_empty() {
            return PathBuf::from(t.trim());
        }
    }
    let home = std::env::var_os("USERPROFILE").map(PathBuf::from).unwrap_or_default();
    home.join("Videos").join("CS2 FerniPlayer")
}

fn safe_name(name: &str) -> String {
    let stem = Path::new(name).file_stem().map(|s| s.to_string_lossy().into_owned()).unwrap_or_default();
    let s: String = stem.chars().filter(|c| c.is_alphanumeric() || " ._-()".contains(*c)).take(100).collect();
    let s = s.trim_matches(|c| c == ' ' || c == '.').to_string();
    if s.is_empty() { "clip".into() } else { s }
}

fn unique_path(dir: &Path, name: &str) -> PathBuf {
    let stem = safe_name(name);
    let mut p = dir.join(format!("{stem}.mp4"));
    let mut i = 2;
    while p.exists() {
        p = dir.join(format!("{stem} ({i}).mp4"));
        i += 1;
    }
    p
}

struct Cfg {
    w: usize,
    h: usize,
    gop: u32,
    chroma444: bool,
}

fn spawn(cfg: &Value, root: &Path) -> Result<(Job, Cfg, ChildStdin), String> {
    let bundled = root.join("tools").join("ffmpeg").join("ffmpeg.exe"); // el de la versión instalada
    let ff = ffmpeg_path().or_else(|| bundled.is_file().then_some(bundled)).ok_or("No encuentro ffmpeg")?;
    let w = cfg["width"].as_u64().unwrap_or(0) as usize;
    let h = cfg["height"].as_u64().unwrap_or(0) as usize;
    if !(16..=4096).contains(&w) || !(16..=4096).contains(&h) || w % 2 == 1 || h % 2 == 1 {
        return Err("Tamaño de vídeo no válido".into());
    }
    let codec = match cfg["codec"].as_str() { Some("hevc") => "hevc", Some("av1") => "av1", _ => "h264" };
    let c444 = cfg["chroma"].as_str() == Some("444") && codec != "av1";
    let chroma = if c444 { "yuv444p" } else { "yuv420p" };
    let gop_s = cfg["gop"].as_f64().unwrap_or(1.0);
    let gop = if gop_s <= 0.0 { 1 } else { ((gop_s * FPS as f64).round() as u32).max(1) };
    let dir = clips_dir(root);
    std::fs::create_dir_all(&dir).map_err(|e| format!("No se pudo crear {}: {e}", dir.display()))?;
    let path = unique_path(&dir, cfg["name"].as_str().unwrap_or("clip"));
    let logdir = crate::data_dir(root).join("clips");
    let _ = std::fs::create_dir_all(&logdir);
    let stamp = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map(|d| d.as_millis()).unwrap_or(0);
    let log = logdir.join(format!("rust-{stamp}.log"));
    let logf = std::fs::File::create(&log).map_err(|e| e.to_string())?;

    let mut a: Vec<String> = vec!["-hide_banner", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgba"]
        .into_iter().map(String::from).collect();
    a.extend([
        "-s".into(), format!("{w}x{h}"), "-framerate".into(), FPS.to_string(), "-i".into(), "pipe:0".into(),
        // RGB → YUV con la matriz BT.709 y rango de vídeo, como el codificador de Python
        "-filter_threads".into(), "16".into(),
        "-vf".into(), format!("scale=out_color_matrix=bt709:out_range=tv:threads=0:flags=accurate_rnd+full_chroma_int,format={chroma}"),
        "-c:v".into(), format!("{codec}_nvenc"), "-preset".into(), "p7".into(), "-tune".into(), "hq".into(),
    ]);
    match codec {
        "h264" => a.extend(["-profile:v".into(), (if c444 { "high444p" } else { "high" }).into()]),
        "hevc" => a.extend(["-profile:v".into(), (if c444 { "rext" } else { "main" }).into()]),
        _ => {}
    }
    if cfg["rc"].as_str() == Some("bitrate") {
        let m = cfg["mbps"].as_f64().unwrap_or(16.0).clamp(1.0, 300.0);
        a.extend(["-rc".into(), "vbr".into(), "-multipass".into(), "fullres".into(), "-b:v".into(), format!("{m}M"),
            "-maxrate".into(), format!("{}M", m * 1.5), "-bufsize".into(), format!("{}M", m * 2.0)]);
    } else {
        let qp = cfg["qp"].as_i64().unwrap_or(16).clamp(0, 51);
        let qi = if gop > 1 { (qp - 2).max(0) } else { qp };
        a.extend(["-rc".into(), "constqp".into(), "-init_qpI".into(), qi.to_string(), "-init_qpP".into(), qp.to_string(),
            "-init_qpB".into(), (qp + 1).min(51).to_string()]);
    }
    if gop == 1 {
        a.extend(["-bf".into(), "0".into()]);
    }
    a.extend(["-g".into(), gop.to_string(), "-forced-idr".into(), "1".into(), "-force_key_frames".into(),
        format!("expr:eq(mod(n,{gop}),0)"), "-colorspace".into(), "bt709".into(), "-color_primaries".into(), "bt709".into(),
        "-color_trc".into(), "bt709".into(), "-color_range".into(), "tv".into(), "-movflags".into(), "+faststart".into()]);
    let mut cmd = Command::new(ff);
    cmd.args(&a).arg(&path).stdin(Stdio::piped()).stdout(Stdio::null()).stderr(Stdio::from(logf)).creation_flags(NO_WINDOW);
    let mut child = cmd.spawn().map_err(|e| format!("No se pudo arrancar ffmpeg: {e}"))?;
    let stdin = child.stdin.take().ok_or("sin entrada de ffmpeg")?;
    Ok((Job { child, path, log, done: false }, Cfg { w, h, gop, chroma444: c444 }, stdin))
}

fn session(s: &mut TcpStream, root: &Path) -> Result<(), String> {
    let t0 = Instant::now();
    let mut r = BufReader::with_capacity(1 << 20, s.try_clone().map_err(|e| e.to_string())?);
    let cfg: Value = serde_json::from_str(&read_text(&mut r)?).map_err(|_| "configuración no válida")?;
    let (mut job, c, mut stdin) = spawn(&cfg, root)?;
    let name = job.path.file_name().map(|n| n.to_string_lossy().into_owned()).unwrap_or_default();
    send_text(s, &json!({ "ready": true, "name": name, "chroma": if c.chroma444 { "444" } else { "420" } }).to_string())
        .map_err(|e| e.to_string())?;

    // Un hilo escribe en ffmpeg mientras este recibe el fotograma siguiente
    let fb = c.w * c.h * 4;
    let (tx, rx) = sync_channel::<Vec<u8>>(2);
    let writer = thread::spawn(move || -> Result<f64, String> {
        let mut wait = 0.0;
        for b in rx {
            let t = Instant::now();
            stdin.write_all(&b).map_err(|e| e.to_string())?;
            wait += t.elapsed().as_secs_f64();
        }
        Ok(wait) // al soltar stdin, ffmpeg ve el final
    });

    let mut frames = 0u64;
    let mut cur: Option<Vec<u8>> = None;
    let mut got = 0usize;
    loop {
        let h = read_head(&mut r).map_err(|e| e.to_string())?;
        match h.op {
            8 => return Err("cancelado".into()), // la página cerró sin "fin"
            9 | 10 => {
                let mut b = vec![0u8; h.len];
                r.read_exact(&mut b).map_err(|e| e.to_string())?;
            }
            1 => {
                let mut b = vec![0u8; h.len.min(1024)];
                r.read_exact(&mut b).map_err(|e| e.to_string())?;
                unmask(&mut b, h.mask);
                if b == b"fin" {
                    break;
                }
            }
            0 | 2 => {
                let buf = cur.get_or_insert_with(|| vec![0u8; fb]);
                if got + h.len > fb {
                    return Err("fotograma no válido".into());
                }
                let part = &mut buf[got..got + h.len];
                r.read_exact(part).map_err(|e| e.to_string())?;
                unmask(part, h.mask);
                got += h.len;
                if h.fin {
                    if got != fb {
                        return Err(format!("El fotograma mide {got} bytes y debería medir {fb}"));
                    }
                    if tx.send(cur.take().unwrap()).is_err() {
                        let e = writer.join().ok().and_then(|r| r.err()).unwrap_or_default();
                        return Err(format!("ffmpeg se detuvo: {} {e}", job.log_tail()));
                    }
                    got = 0;
                    frames += 1;
                    send_text(s, "ok").map_err(|e| e.to_string())?;
                }
            }
            _ => return Err("mensaje no válido".into()),
        }
    }
    drop(tx);
    let wait = writer.join().map_err(|_| "fallo al escribir")?.map_err(|e| format!("ffmpeg se detuvo: {} {e}", job.log_tail()))?;
    let st = job.child.wait().map_err(|e| e.to_string())?;
    if !st.success() || !job.path.is_file() {
        return Err(format!("ffmpeg terminó con error: {}", job.log_tail()));
    }
    job.done = true;
    let _ = std::fs::remove_file(&job.log);
    let size = std::fs::metadata(&job.path).map(|m| m.len()).unwrap_or(0);
    send_text(s, &json!({
        "done": true, "name": name, "path": job.path, "size": size, "frames": frames,
        "keys": frames.div_ceil(c.gop as u64), "seconds": (t0.elapsed().as_secs_f64() * 10.0).round() / 10.0,
        "ffmpeg_wait": (wait * 10.0).round() / 10.0, "encoder": "rust",
    }).to_string()).map_err(|e| e.to_string())
}
