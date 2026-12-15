"""Envíos a Discord con un webhook (Configuración → Discord).

Solo se envía cuando tú lo pides (botón «Enviar a Discord» en clips, tarjetas y partidas) o, si activas la
opción, un resumen al terminar cada partida reciente. La dirección del webhook es secreta: se guarda solo en la
base de datos de la app (nunca en Git ni en las exportaciones) y la interfaz solo enseña sus últimas letras.
Discord admite archivos de hasta 10 MB en servidores sin mejoras: los vídeos más grandes se recomprimen con
ffmpeg (si está) a 720p con la tasa justa para caber.
"""
import json
import re
import subprocess
import threading
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime
from pathlib import Path

from . import db

URL_RE = re.compile(r"^https://(?:(?:ptb|canary)\.)?discord(?:app)?\.com/api/webhooks/(\d{5,25})/([\w-]{20,120})/?$")
MAX_BYTES = 10 * 1024 * 1024
KEY_URL, KEY_AUTO, KEY_POSTED = "discord_webhook", "discord_auto", "discord_posted"
_lock = threading.Lock()


class DiscordError(Exception):
    pass


def url():
    return db.get_setting(KEY_URL) or ""


def status():
    u = url()
    return {"ready": bool(u), "hint": ("…" + u.rstrip("/")[-6:]) if u else "", "auto": db.get_setting(KEY_AUTO) == "1",
            "max_mb": MAX_BYTES // 1048576, "ffmpeg": bool(_ffmpeg())}


def configure(webhook=None, auto=None):
    if webhook is not None:
        w = webhook.strip()
        if w and not URL_RE.match(w):
            raise DiscordError("Esa dirección no es un webhook de Discord (empieza por https://discord.com/api/webhooks/…)")
        db.set_setting(KEY_URL, w)
        if not w:
            db.set_setting(KEY_AUTO, "0")
    if auto is not None:
        db.set_setting(KEY_AUTO, "1" if auto else "0")
    return status()


def _ffmpeg():
    try:
        from . import clipenc
        return clipenc.ffmpeg_path()
    except Exception:
        return None


def _post(payload, files=(), target=None):
    """POST multipart al webhook: payload_json + files[n]. Devuelve el mensaje creado (wait=true)."""
    u = target or url()
    if not u:
        raise DiscordError("Aún no has puesto el webhook de Discord (Configuración → Discord)")
    b = uuid.uuid4().hex
    parts = [f'--{b}\r\nContent-Disposition: form-data; name="payload_json"\r\nContent-Type: application/json\r\n\r\n'.encode()
             + json.dumps(payload).encode() + b"\r\n"]
    for i, (name, data, mime) in enumerate(files):
        safe = re.sub(r'[^\w.\- ]', "_", name)[:90] or f"archivo{i}"
        parts.append(f'--{b}\r\nContent-Disposition: form-data; name="files[{i}]"; filename="{safe}"\r\n'
                     f"Content-Type: {mime}\r\n\r\n".encode() + data + b"\r\n")
    body = b"".join(parts) + f"--{b}--\r\n".encode()
    req = urllib.request.Request(u.rstrip("/") + "?wait=true", data=body, method="POST",
                                 headers={"Content-Type": f"multipart/form-data; boundary={b}", "User-Agent": "CS2STATS-App"})
    for attempt in range(2):
        try:
            with _lock, urllib.request.urlopen(req, timeout=120) as r:
                return json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            if e.code == 429 and attempt == 0:   # demasiados envíos seguidos: Discord dice cuánto esperar
                try:
                    wait = float(json.loads(e.read()).get("retry_after", 2))
                except Exception:
                    wait = 2
                time.sleep(min(wait, 10))
                continue
            raise DiscordError({401: "Discord rechazó el webhook (¿lo borraron?). Ponlo otra vez en Configuración → Discord.",
                                403: "Ese webhook no tiene permiso para publicar en el canal.",
                                404: "Ese webhook ya no existe en Discord. Crea otro y pégalo en Configuración → Discord.",
                                413: f"El archivo es demasiado grande para Discord (máximo {MAX_BYTES // 1048576} MB)."}
                               .get(e.code, f"Discord respondió con un error {e.code}")) from None
        except urllib.error.URLError as e:
            raise DiscordError(f"No se pudo conectar con Discord: {e.reason}") from None
    raise DiscordError("Discord está recibiendo demasiados envíos; prueba dentro de un momento")


def _payload(text="", embeds=None):
    p = {"content": (text or "")[:1900], "allowed_mentions": {"parse": []}}   # nunca @everyone ni menciones
    if embeds:
        p["embeds"] = embeds[:10]
    return p


def _t(s):
    try:
        from . import i18n
        return i18n.t(s)
    except Exception:
        return s


def _en():
    try:
        from . import i18n
        return i18n.lang() == "en"
    except Exception:
        return False


def _dec(v, nd=2):    # 1,02 en español; 1.02 en inglés
    s = f"{v:.{nd}f}"
    return s if _en() else s.replace(".", ",")


def _thou(v):         # 18.883 / 18,883
    s = f"{v:,}"
    return s if _en() else s.replace(",", ".")


def test():
    return _post(_payload(_t("✅ **CS2 STATS** ya puede enviar a este canal: clips, tarjetas y resúmenes de tus partidas.")))


def send_bytes(data, name, mime, text=""):
    if len(data) > MAX_BYTES:
        raise DiscordError(f"La imagen pesa {len(data) / 1048576:.1f} MB y Discord admite {MAX_BYTES // 1048576} MB")
    return _post(_payload(text), [(name, data, mime)])


def _duration(ff, path):
    r = subprocess.run([ff, "-hide_banner", "-i", str(path)], capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    m = re.search(rb"Duration: (\d+):(\d+):([\d.]+)", r.stderr)
    return int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3]) if m else None


def shrink(path, limit=MAX_BYTES):
    """Recomprime un vídeo para que quepa en Discord (720p, H.264, tasa calculada por duración)."""
    ff = _ffmpeg()
    if not ff:
        raise DiscordError(f"El vídeo pasa de {limit // 1048576} MB y no hay ffmpeg para comprimirlo "
                           "(instálalo desde Configuración → Clips o crea el clip a 720p)")
    dur = _duration(ff, path)
    if not dur:
        raise DiscordError("No se pudo leer la duración del vídeo para comprimirlo")
    from . import config
    out = Path(config.DATA_DIR) / "tmp" / f"discord-{uuid.uuid4().hex[:8]}.mp4"
    out.parent.mkdir(parents=True, exist_ok=True)
    for factor in (0.9, 0.7, 0.5):
        kbps = max(250, int(limit * 8 * factor / dur / 1000) - 96)
        cmd = [ff, "-hide_banner", "-y", "-i", str(path), "-vf", "scale=-2:'min(720,ih)'", "-c:v", "libx264", "-preset", "veryfast",
               "-b:v", f"{kbps}k", "-maxrate", f"{int(kbps * 1.2)}k", "-bufsize", f"{kbps * 2}k", "-pix_fmt", "yuv420p",
               "-c:a", "aac", "-b:a", "96k", "-movflags", "+faststart", str(out)]
        r = subprocess.run(cmd, capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if r.returncode != 0:
            out.unlink(missing_ok=True)
            raise DiscordError("ffmpeg no pudo comprimir el vídeo: " + r.stderr.decode("utf-8", "replace")[-200:])
        if out.stat().st_size <= limit:
            return out
    out.unlink(missing_ok=True)
    raise DiscordError("El vídeo es demasiado largo para caber en Discord aun comprimido; prueba con menos jugadas")


def send_file(path, text=""):
    """Un vídeo o imagen ya guardado por la app (Clips, tarjetas…)."""
    from . import saves
    p = Path(path)
    if not saves.allowed(p):
        raise DiscordError("Ese archivo no es de la app")
    tmp = None
    try:
        if p.stat().st_size > MAX_BYTES:
            if p.suffix.lower() == ".png":
                raise DiscordError("La imagen es demasiado grande para Discord")
            tmp = p = shrink(p)
        mime = {".mp4": "video/mp4", ".webm": "video/webm", ".mkv": "video/x-matroska", ".mov": "video/quicktime",
                ".png": "image/png"}.get(p.suffix.lower(), "application/octet-stream")
        name = Path(path).stem + p.suffix
        return {"msg": _post(_payload(text), [(name, p.read_bytes(), mime)]), "compressed": tmp is not None}
    finally:
        if tmp:
            Path(tmp).unlink(missing_ok=True)


MAP = lambda m: (m or "").replace("de_", "").replace("cs_", "").title()


def match_embed(mid):
    m = db.q_all("""SELECT id, map, mode, played_at, result, my_score, enemy_score, kills, deaths, assists, rating, mvps,
                           premier_old, premier_new, CASE WHEN rounds > 0 AND damage IS NOT NULL THEN 1.0 * damage / rounds END AS adr,
                           CASE WHEN kills > 0 AND hs_kills IS NOT NULL THEN 100.0 * hs_kills / kills END AS hs_pct
                    FROM matches WHERE id=?""", (int(mid),))
    if not m:
        raise DiscordError("Esa partida no existe")
    m = m[0]
    res = {"W": ("Victoria", 0x2ecc71), "L": ("Derrota", 0xe74c3c), "T": ("Empate", 0xf1c40f)}.get(m["result"], ("Partida", 0x9b59b6))
    res = (_t(res[0]), res[1])
    fields = [{"name": "K / D / A", "value": f"{m['kills'] or 0} / {m['deaths'] or 0} / {m['assists'] or 0}", "inline": True}]
    if m.get("adr") is not None:
        fields.append({"name": "ADR", "value": f"{m['adr']:.0f}", "inline": True})
    if m.get("hs_pct") is not None:
        fields.append({"name": "HS", "value": f"{m['hs_pct']:.0f} %", "inline": True})
    if m.get("rating") is not None:
        fields.append({"name": "Rating", "value": _dec(m['rating']), "inline": True})
    if m.get("mvps"):
        fields.append({"name": "MVP", "value": str(m["mvps"]), "inline": True})
    if m.get("premier_new"):
        d = (m["premier_new"] or 0) - (m["premier_old"] or m["premier_new"])
        fields.append({"name": "Premier", "value": _thou(m['premier_new']) + (f" ({'+' if d >= 0 else ''}{d})" if d else ""), "inline": True})
    try:
        from . import jugadas
        best = jugadas.search(f"m.id = {int(mid)}", (), {"who": "me", "limit": 1}).get("items") or []
        if best and best[0]["score"] >= 3:
            fields.append({"name": _t("Mejor jugada"), "value": _t(f"{best[0]['big']} en la ronda {best[0]['round']}"), "inline": False})
    except Exception:
        pass
    return {"title": _t(f"{res[0]} en {MAP(m['map'])} · {m['my_score']}–{m['enemy_score']}"), "color": res[1], "fields": fields,
            "footer": {"text": "CS2 STATS"}, "timestamp": (m["played_at"] or datetime.now().isoformat())[:19]}


def send_match(mid, text=""):
    return _post(_payload(text, [match_embed(mid)]))


def _posted():
    try:
        return set(json.loads(db.get_setting(KEY_POSTED) or "[]"))
    except Exception:
        return set()


def auto_post(mid, played_at):
    """Tras importar una partida: si lo activaste y es reciente (menos de 6 h), su resumen, una sola vez."""
    if db.get_setting(KEY_AUTO) != "1" or not url():
        return
    try:
        if (datetime.now() - datetime.fromisoformat(played_at)).total_seconds() > 6 * 3600:
            return
    except Exception:
        return
    done = _posted()
    if int(mid) in done:
        return
    db.set_setting(KEY_POSTED, json.dumps(sorted(done | {int(mid)})[-200:]))

    def run():
        try:
            send_match(mid)
        except Exception as e:
            print("Discord (resumen automático):", e)
    threading.Thread(target=run, daemon=True).start()
