"""Extras de los clips (Configuración → Clips):

- Aviso al terminar la partida: al importar la demo de una partida recién jugada se buscan tus mejores
  rondas (las mismas reglas que Mejores momentos) y la app ofrece grabarlas en 2D o 3D.
- Textos en los clips 3D: OBS pone encima tu nombre, el mapa, la ronda y lo que hiciste (fuentes de texto
  en la escena de la app; tus escenas no se tocan).
- Música de fondo: un archivo de audio tuyo que se mezcla bajo el sonido del clip con ffmpeg (el vídeo no
  se vuelve a comprimir).
Cada cosa se puede desactivar.
"""
import json
import os
import subprocess
import time
import uuid
from datetime import datetime
from pathlib import Path

from . import db

NO_WINDOW = 0x08000000
AUDIO_EXT = (".mp3", ".m4a", ".aac", ".wav", ".ogg", ".flac", ".opus")


def settings():
    mus = db.get_setting("clips_musica") or ""
    return {"aviso": db.get_setting("clips_aviso", "1") == "1",
            "textos": db.get_setting("clips_textos", "1") == "1",
            # rayos X de CS2 en los clips 3D (siluetas a través de las paredes): por defecto, quitados
            "rayos_x": db.get_setting("clips_rayos_x", "0") == "1",
            "musica": mus if mus and Path(mus).is_file() else "",
            "musica_on": db.get_setting("clips_musica_on", "0") == "1" and bool(mus) and Path(mus).is_file(),
            "volumen": int(db.get_setting("clips_musica_vol", "30"))}


def save_settings(b):
    for k, key in (("aviso", "clips_aviso"), ("textos", "clips_textos"), ("rayos_x", "clips_rayos_x"),
                   ("musica_on", "clips_musica_on")):
        if k in b:
            db.set_setting(key, "1" if b[k] else "0")
    if "volumen" in b:
        db.set_setting("clips_musica_vol", str(max(5, min(100, int(b["volumen"])))))
    if b.get("quitar_musica"):
        db.set_setting("clips_musica", "")
        db.set_setting("clips_musica_on", "0")
    return settings()


def choose_music():
    """Abrir de Windows para elegir la canción. Devuelve los ajustes (o None si se cancela)."""
    from . import saves
    out = saves._ps(saves._FORM + "$d=New-Object System.Windows.Forms.OpenFileDialog;"
                    "$d.Title='Música de fondo para los clips · CS2 STATS';"
                    "$d.Filter='Audio (*.mp3;*.m4a;*.aac;*.wav;*.ogg;*.flac;*.opus)|*.mp3;*.m4a;*.aac;*.wav;*.ogg;*.flac;*.opus';"
                    "if($d.ShowDialog($o) -eq 'OK'){$d.FileName}", {})
    if not out or Path(out).suffix.lower() not in AUDIO_EXT or not Path(out).is_file():
        return None
    db.set_setting("clips_musica", out)
    db.set_setting("clips_musica_on", "1")
    return settings()


def add_music(video):
    """Mezcla la música elegida bajo el sonido del clip (en el mismo archivo). True si se añadió."""
    from . import clipenc
    st = settings()
    ff = clipenc.ffmpeg_path()
    video = Path(video)
    if not st["musica_on"] or not ff or not video.is_file():
        return False
    vol = st["volumen"] / 100
    tmp = video.with_name(f".{video.stem}-musica-{uuid.uuid4().hex[:6]}{video.suffix}")
    probe = subprocess.run([ff, "-hide_banner", "-i", str(video)], capture_output=True, timeout=60, creationflags=NO_WINDOW)
    info = probe.stderr.decode("utf-8", "replace")
    has_audio = "Audio:" in info
    dur = None
    for ln in info.splitlines():
        if "Duration:" in ln:
            try:
                h, m, s = ln.split("Duration:")[1].split(",")[0].strip().split(":")
                dur = int(h) * 3600 + int(m) * 60 + float(s)
            except ValueError:
                pass
    fade = f",afade=t=out:st={max(0, dur - 2):.2f}:d=2" if dur else ""
    if has_audio:   # música por debajo del sonido del juego
        filt = f"[1:a]volume={vol:.2f}{fade}[m];[0:a][m]amix=inputs=2:duration=first:dropout_transition=0:normalize=0[a]"
    else:           # clip 2D sin sonido: solo la música
        filt = f"[1:a]volume={max(vol, .6):.2f}{fade}[a]"
    args = [ff, "-hide_banner", "-loglevel", "error", "-y", "-i", str(video), "-stream_loop", "-1", "-i", st["musica"],
            "-filter_complex", filt, "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
            "-shortest", "-movflags", "+faststart", str(tmp)]
    r = subprocess.run(args, capture_output=True, timeout=600, creationflags=NO_WINDOW)
    if r.returncode != 0 or not tmp.is_file() or tmp.stat().st_size == 0:
        tmp.unlink(missing_ok=True)
        print("[música]", r.stderr.decode("utf-8", "replace")[-400:])
        return False
    os.replace(tmp, video)
    return True


# ---------------------------------------------------------------- aviso de jugadas al acabar la partida
def notify_highlights(mid):
    """Tras importar una partida reciente: sus mejores rondas, para ofrecer grabarlas."""
    if not settings()["aviso"]:
        return None
    from . import analysis, utils_extra
    h = analysis.highlights("m.id=?", (int(mid),), limit=3)
    items = [x for x in h["items"] if x["score"] >= 55]   # 3 bajas o más, clutch ganado…
    if not items:
        return None
    av = {"match_id": int(mid), "map": items[0]["map"], "items": items, "at": datetime.now().isoformat(timespec="seconds")}
    db.set_setting("aviso_jugadas", json.dumps(av))
    best = items[0]
    big = "ACE" if "ace" in best["kinds"] else "4K" if "4k" in best["kinds"] else \
        (next((t for t in best["tags"] if t.startswith("1v")), "Clutch").split(" ")[0]) if "clutch" in best["kinds"] else "3K"
    utils_extra.notify_async("¡Jugada para clip! · CS2 STATS",
                             f"Has hecho un {big} en la ronda {best['round']} de {best['map'].replace('de_', '').title()}"
                             + (f" (y {len(items) - 1} jugada{'s' if len(items) > 2 else ''} más)" if len(items) > 1 else "")
                             + ". Ábrelo en la app para grabarlo en 2D o 3D.")
    return av


def pending():
    """El aviso de jugadas si aún no se ha cerrado (para la página)."""
    if not settings()["aviso"]:
        return None
    try:
        av = json.loads(db.get_setting("aviso_jugadas") or "null")
    except ValueError:
        return None
    if not av or db.get_setting("aviso_jugadas_visto") == av.get("at"):
        return None
    if time.time() - datetime.fromisoformat(av["at"]).timestamp() > 3 * 24 * 3600:
        return None
    return av


def dismiss():
    av = json.loads(db.get_setting("aviso_jugadas") or "null") or {}
    db.set_setting("aviso_jugadas_visto", av.get("at") or "")
