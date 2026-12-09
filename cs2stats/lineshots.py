"""Capturas de los lineups vistos dentro de CS2 (ficha del apartado «Lineups»).

Cómo funciona: igual que los clips 3D (ver clip3d.py), CS2 se abre por Steam en su modo oficial de
herramientas y se maneja por VConsole con comandos de consola normales. Se abre el mapa en una partida
local (sin conexión, con sv_cheats solo en esa partida), se coloca al jugador en el sitio del lineup con
`setpos`/`setang` (los comandos que se usan para practicar granadas) y OBS hace la foto de la ventana.

Por cada lineup se guardan dos imágenes en data\\lineups\\<mapa>\\:
- <id>_zoom.jpg: a 1080p con zoom (fov_cs_debug) al punto exacto donde hay que apuntar, marcado;
- <id>_wide.jpg: la vista normal, con un recuadro donde está el zoom.

No se toca la memoria ni los archivos de CS2, y si lo abrió la app lo cierra con «quit».
"""
import base64
import hashlib
import io
import math
import threading
import time
import uuid

from . import clip3d, config, gsi

SHOT_DIR = config.DATA_DIR / "lineups"
SIZE = (1920, 1080)
ZOOM_FOV = 30                 # fov_cs_debug con zoom (el normal de CS2 es 90 → unas 3,7 veces más cerca)
NEON = (183, 102, 255)


def shot_id(key):
    return hashlib.sha1(key.encode()).hexdigest()[:16]


SEED_SHOTS = config.SEED_DIR / "lineups"   # instalaciones antiguas: capturas que traía el instalador (JPEG)


def _bases(mp):
    """Dónde buscar las capturas de un mapa, por orden: las del usuario, las descargadas, las del instalador."""
    from . import lineupspack
    return ((SHOT_DIR / mp, ".jpg"), (lineupspack.map_dir(mp), ".webp"), (SEED_SHOTS / mp, ".jpg"))


def shot_path(mp, sid, kind):
    """Dónde se guarda una captura (siempre en los datos del usuario)."""
    return SHOT_DIR / mp / f"{sid}_{kind}.jpg"


def find_shot(mp, sid, kind):
    """La captura para enseñar: la del usuario si la ha hecho o repetido; si no, la descargada o la del instalador."""
    for d, ext in _bases(mp):
        p = d / f"{sid}_{kind}{ext}"
        if p.is_file():
            return p
    return None


def existing(mp):
    out = set()
    for d, ext in _bases(mp):
        if d.is_dir():
            out |= {p.name[:-len("_zoom" + ext)] for p in d.glob(f"*_zoom{ext}")}
    return out


# ================================================================ imágenes
def _mark_zoom(img):
    from PIL import ImageDraw
    d = ImageDraw.Draw(img)
    cx, cy = img.width / 2, img.height / 2
    for r, w, col in ((22, 6, (0, 0, 0)), (22, 3, NEON)):
        d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=col, width=w)
    for a, b in (((cx - 44, cy), (cx - 28, cy)), ((cx + 28, cy), (cx + 44, cy)),
                 ((cx, cy - 44), (cx, cy - 28)), ((cx, cy + 28), (cx, cy + 44))):
        d.line((a, b), fill=(0, 0, 0), width=6)
        d.line((a, b), fill=NEON, width=3)
    d.ellipse((cx - 3, cy - 3, cx + 3, cy + 3), fill=NEON, outline=(0, 0, 0))
    return img


def _mark_wide(img):
    """Recuadro de la zona que sale ampliada. CS2 usa FOV 4:3 «Hor+»: en la imagen panorámica la
    fracción visible con zoom es tan(zoom/2) / tan(90/2)."""
    from PIL import ImageDraw
    d = ImageDraw.Draw(img)
    f = math.tan(math.radians(ZOOM_FOV / 2))
    w = img.width * f
    h = w * 9 / 16          # la ventana es 16:9 aunque la foto venga recortada
    cx, cy = img.width / 2, img.height / 2
    box = (cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2)
    d.rectangle(box, outline=(0, 0, 0), width=5)
    d.rectangle(box, outline=NEON, width=2)
    d.ellipse((cx - 4, cy - 4, cx + 4, cy + 4), fill=NEON, outline=(0, 0, 0))
    return img


def _offscreen():
    """Píxeles de la ventana de CS2 que quedan fuera del monitor (arriba/abajo, izquierda/derecha).

    Con 1920×1080 en un monitor de 1080p la barra de título empuja la imagen 23 px hacia abajo y esa
    franja sale en la captura con restos viejos (3 dic 2026). Se recorta lo mismo por los dos lados para
    que el punto de apuntado siga en el centro."""
    import ctypes
    from ctypes import wintypes as W
    u = ctypes.windll.user32
    h = u.FindWindowW("SDL_app", "Counter-Strike 2")
    if not h:
        return 0, 0

    class MI(ctypes.Structure):
        _fields_ = [("cbSize", W.DWORD), ("rcMonitor", W.RECT), ("rcWork", W.RECT), ("dwFlags", W.DWORD)]

    r, p, mi = W.RECT(), W.POINT(0, 0), MI()
    u.GetClientRect(h, ctypes.byref(r))
    u.ClientToScreen(h, ctypes.byref(p))
    mi.cbSize = ctypes.sizeof(MI)
    if not u.GetMonitorInfoW(u.MonitorFromWindow(h, 2), ctypes.byref(mi)):
        return 0, 0
    m = mi.rcMonitor
    oy = max(0, m.top - p.y, p.y + r.bottom - m.bottom)
    ox = max(0, m.left - p.x, p.x + r.right - m.right)
    return ox, oy


def _grab(obs):
    """Foto de la captura de CS2 en OBS, sin la parte de la ventana que queda fuera de la pantalla."""
    from PIL import Image
    for n in range(4):
        try:
            r = obs.call("GetSourceScreenshot", {"sourceName": clip3d.CAPTURE, "imageFormat": "jpg",
                                                 "imageCompressionQuality": 95})
            break
        except clip3d.ObsError as e:
            # «Failed to render screenshot»: la ventana de CS2 se minimizó (p. ej. al pulsar en otra
            # ventana) y la captura se quedó sin imagen. Se restaura y se espera a que vuelva a llegar
            if n == 3 or "render" not in str(e).lower():
                raise
            _cs2_visible()
            clip3d._sleep(1.5)
    data = r.get("imageData") or ""
    img = Image.open(io.BytesIO(base64.b64decode(data.split(",", 1)[-1]))).convert("RGB")
    ox, oy = _offscreen()
    if (ox or oy) and 2 * ox < img.width // 2 and 2 * oy < img.height // 2:
        img = img.crop((ox, oy, img.width - ox, img.height - oy))
    return img


# ================================================================ el trabajo
def status():
    j = clip3d._job
    if not j or j.get("kind") != "lineups":
        return None
    return {k: j.get(k) for k in ("id", "state", "step", "i", "n", "pct", "error", "map", "done", "seconds")}


def start(items):
    """items: [{"map", "key", "pos": [x, y, z, pitch, yaw], "crouch"}]"""
    with clip3d._job_lock:
        j = clip3d._job
        if j and j.get("state") == "running":
            raise RuntimeError("CS2 ya está ocupado (" + ("capturando lineups" if j.get("kind") == "lineups"
                                                          else "grabando un clip 3D") + ")")
        if not items:
            raise RuntimeError("No hay lineups sin captura")
        if clip3d.in_match():
            raise RuntimeError("Estás en una partida: las capturas se hacen con CS2 en el menú o cerrado")
        clip3d._job = {"id": uuid.uuid4().hex[:10], "kind": "lineups", "state": "running", "step": "Empezando…",
                       "i": 0, "n": len(items), "pct": 0, "error": None, "done": 0, "map": items[0]["map"],
                       "cancel": False, "name": "lineups", "maps": len({it["map"] for it in items})}
        clip3d._log("=== capturas de lineups:", len(items))
        threading.Thread(target=_run, args=(items,), daemon=True, name="lineshots").start()
        return status()


def cancel():
    j = clip3d._job
    if j and j.get("kind") == "lineups" and j.get("state") == "running":
        j["cancel"] = True
    return status()


def _cs2_visible():
    """Si la ventana de CS2 está minimizada, OBS no recibe imagen: se restaura sin quitarte el foco
    (como pulsar en la barra de tareas; no se toca nada del juego)."""
    import ctypes
    u = ctypes.windll.user32
    h = u.FindWindowW("SDL_app", "Counter-Strike 2")
    if h and u.IsIconic(h):
        u.ShowWindow(h, 4)   # SW_SHOWNOACTIVATE
        clip3d._sleep(1.5)


def _load_map(nc, mp, timeout=240):
    """«map» y espera a estar dentro con un jugador vivo.

    Medido el 3 dic 2026: CS2 pasa a INGAME con el menú de elegir equipo; si no se elige, lo hace solo a
    los ~16 s y luego sale la presentación de equipos. Por eso se entra a CT al momento, sin presentación,
    y se espera a «BeginMatch»."""
    nc.send("mp_team_intro_type none")
    i0 = nc.mark()
    nc.send(f"map {mp}")
    t = time.time()
    joined = False
    while time.time() - t < timeout:
        lines = nc.since(i0)
        if not joined and any("-> CSGO_GAME_UI_STATE_INGAME" in ln for ln in lines):
            clip3d._sleep(1)
            nc.send("mp_team_intro_type none", "jointeam 3 1")
            joined = True
        if joined and any("BeginMatch" in ln for ln in lines):
            clip3d._sleep(3)
            return
        bad = next((ln for ln in lines if mp in ln.lower() and any(
            x in ln.lower() for x in ("not found", "failed to load", "couldn't", "invalid map", "missing map"))), None)
        if bad:
            raise RuntimeError(f"CS2 no pudo abrir {mp}: {bad}")
        if not nc.alive:
            raise RuntimeError("Se cerró la conexión con CS2 al abrir el mapa")
        clip3d._sleep(0.5)
    raise RuntimeError(f"CS2 tardó demasiado en abrir {mp}")


# partida local sin bots en la que la ronda no acaba nunca (sin mp_warmup_start: reiniciaba la ronda un
# momento después y devolvía al jugador a su aparición, 3 dic 2026). Todo se va con «disconnect»
LOCAL_SETUP = ("sv_cheats 1", "mp_ignore_round_win_conditions 1", "mp_roundtime 60", "mp_roundtime_defuse 60",
               "mp_freezetime 0", "bot_quota 0", "bot_kick", "mat_colcorrection_forceentitiesclientside 1")


def _fresh_round(nc, timeout=20):
    """Tras cargar: los ajustes y una ronda nueva. Sin esto, al echar a los bots la ronda terminaba
    («CTs won by ELIMINATION»), la siguiente devolvía al jugador a su aparición unos segundos después y
    las primeras fotos salían en gris (3 dic 2026)."""
    nc.send(*LOCAL_SETUP, "fov_cs_debug 0")
    nc.sync(5)
    i0 = nc.mark()
    nc.send("mp_restartgame 1")
    t = time.time()
    while time.time() - t < timeout:
        if any("Using spawn points configuration" in ln for ln in nc.since(i0)):
            break
        clip3d._sleep(0.3)
    clip3d._sleep(2)


def _getpos(nc):
    i = nc.mark()
    nc.send("getpos")
    nc.sync(5)
    for ln in nc.since(i):
        if ln.startswith("setpos "):
            try:
                v = ln.split(";")[0].split()[1:4]
                return float(v[0]), float(v[1])
            except (ValueError, IndexError):
                pass
    return None


def _teleport(nc, x, y, z, ang, timeout=30):
    """setpos y comprueba con getpos que se ha movido. Recién empezada la ronda (tiempo de compra
    congelado) CS2 ignora setpos sin decir nada, y la configuración del modo puede pisar los mp_ que se
    pusieron al cargar (visto el 3 dic 2026): si no se mueve, se repiten y se vuelve a probar."""
    t = time.time()
    while True:
        nc.send(f"setpos {x} {y} {z}", ang)
        nc.sync(5)
        pos = _getpos(nc)
        if pos and math.hypot(pos[0] - x, pos[1] - y) < 4:
            return
        if time.time() - t > timeout:
            raise RuntimeError("CS2 no deja mover al jugador (setpos no responde)")
        nc.send(*LOCAL_SETUP)
        clip3d._sleep(1.5)


def _run(items):
    S = clip3d
    obs = nc = None
    prev_scene = None
    restore = {}
    t_start = time.time()
    # ajustes de CS2 mientras captura (se devuelven al acabar); sv_cheats y los mp_ solo viven en la
    # partida local y desaparecen con «disconnect»
    # mat_colcorrection_forceentitiesclientside: sin él, tras cada setpos la corrección de color del mapa
    # tardaba hasta 7 s en aplicarse y las fotos salían grises (medido el 3 dic 2026). Los tres de
    # telemetría son el contador de FPS/ping, que cl_drawhud 0 no oculta
    tweaks = (("r_always_render_all_windows", "1", "false"), ("cl_drawhud", "0", "true"),
              ("r_drawviewmodel", "0", "true"), ("snd_mute_losefocus", "1", "true"),
              ("cl_hud_telemetry_frametime_show", "0", "1"), ("cl_hud_telemetry_net_misdelivery_show", "0", "1"),
              ("cl_hud_telemetry_ping_show", "0", "1"))
    try:
        gsi.ignore_until(time.time() + 60)
        obs = S._open_obs()
        obs.s.settimeout(20)   # las fotos a 1080p tardan más que las llamadas normales
        S._check_cancel()
        nc = S._open_cs2(SIZE)
        S._set(step="Preparando OBS…")
        S.ensure_scene(obs)
        S.fit_capture(obs)
        cur = obs.call("GetCurrentProgramScene")
        prev_scene = cur.get("currentProgramSceneName") or cur.get("sceneName")
        if prev_scene != S.SCENE:   # la captura solo se dibuja si su escena está activa
            obs.call("SetCurrentProgramScene", {"sceneName": S.SCENE})
        loaded = None
        for i, it in enumerate(items):
            S._check_cancel()
            S._set(i=i, pct=i / len(items), map=it["map"])
            if loaded != it["map"]:
                S._set(step=f"Abriendo {it['map']} en CS2…")
                _cs2_visible()
                for cv, val, default in tweaks:
                    if cv not in restore:
                        restore[cv] = S._cvar(nc, cv) or default
                    nc.send(f"{cv} {val}")
                _load_map(nc, it["map"])
                _fresh_round(nc)
                loaded = it["map"]
            S._set(step=f"{it['map']}: lineup {i + 1} de {len(items)}")
            x, y, z, pitch, yaw = it["pos"]
            ang = f"setang {pitch} {yaw} 0"
            nc.send("+duck" if it.get("crouch") else "-duck")
            for attempt in range(3):
                _teleport(nc, x, y, z, ang)
                _cs2_visible()
                S._sleep(1.5)              # en los de salto cae al suelo; además la exposición se adapta
                nc.send(ang)
                nc.sync(5)
                S._sleep(0.3)
                wide = _grab(obs)
                nc.send("fov_cs_debug %d" % ZOOM_FOV, ang)
                nc.sync(5)
                S._sleep(0.8)
                zoom = _grab(obs)
                nc.send("fov_cs_debug 0")
                # justo después de cargar el mapa CS2 puede reiniciar la ronda y devolver al jugador a su
                # aparición: si ya no está en el sitio, la foto no vale y se repite
                pos = _getpos(nc)
                if pos and math.hypot(pos[0] - x, pos[1] - y) < 4:
                    break
                S._log("lineup", it["key"], "movido a", pos, "- se repite")
                S._sleep(2)
            else:
                raise RuntimeError("CS2 devuelve al jugador a su aparición; vuelve a intentarlo")
            sid = shot_id(it["key"])
            out = shot_path(it["map"], sid, "zoom")
            out.parent.mkdir(parents=True, exist_ok=True)
            _mark_wide(wide.resize((1280, round(1280 * wide.height / wide.width)))).save(
                shot_path(it["map"], sid, "wide"), "JPEG", quality=84)
            _mark_zoom(zoom).save(out, "JPEG", quality=90)
            from . import lineups
            lineups.mark_shot(it["map"], it["key"], list(it["pos"]))
            S._job["done"] = S._job.get("done", 0) + 1
        nc.send("-duck")
        S._set(state="done", step="¡Capturas listas!", pct=1, seconds=round(time.time() - t_start))
    except S._Cancelled:
        S._set(state="cancelled", step="Capturas canceladas")
    except Exception as e:   # noqa: BLE001 — se muestra en la página
        S._log("error lineups", repr(e))
        S._set(state="error", error=str(e), step="No se pudieron hacer las capturas")
    finally:
        try:
            if obs:
                if prev_scene and prev_scene != S.SCENE:
                    try:
                        obs.call("SetCurrentProgramScene", {"sceneName": prev_scene})
                    except S.ObsError:
                        pass
                obs.close()
        except OSError:
            pass
        if S._launched_obs:
            S._close_obs()
        if nc:
            try:
                nc.send("-duck", "fov_cs_debug 0", "mat_colcorrection_forceentitiesclientside 0")
                for cv, val in restore.items():
                    nc.send(f"{cv} {val}")
                i_menu = nc.mark()
                nc.send("disconnect")
                nc.sync(10)
                if S._launched_cs2:
                    t = time.time()
                    while time.time() - t < 30 and nc.alive and not any(
                            "-> CSGO_GAME_UI_STATE_MAINMENU" in ln for ln in nc.since(i_menu)):
                        time.sleep(0.3)
                    time.sleep(5)
                    nc.sync(10)
                    S._quit_cs2(nc)
                    S._launched_cs2 = False
            except (OSError, RuntimeError):
                pass
            nc.close()
        gsi.ignore_until(time.time() + 15)
