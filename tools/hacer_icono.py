"""Genera src-tauri/icons/app-icon.png (1024 px): mira neón morada sobre fondo oscuro.
Después: cargo tauri icon src-tauri/icons/app-icon.png  (crea .ico y los demás tamaños)."""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

S = 1024
NEON = (180, 77, 255)
OUT = Path(__file__).resolve().parent.parent / "src-tauri" / "icons" / "app-icon.png"


def mira(d, w, color):
    c = S // 2
    r = 300
    d.ellipse((c - r, c - r, c + r, c + r), outline=color, width=w)
    gap, ln = 90, 250  # trazos de la mira con hueco en el centro
    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        x1, y1 = c + dx * gap, c + dy * gap
        x2, y2 = c + dx * (gap + ln), c + dy * (gap + ln)
        d.line((x1, y1, x2, y2), fill=color, width=w)
    d.ellipse((c - 28, c - 28, c + 28, c + 28), fill=color)


img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
bg = Image.new("RGBA", (S, S), (0, 0, 0, 0))
ImageDraw.Draw(bg).rounded_rectangle((24, 24, S - 24, S - 24), radius=200, fill=(16, 11, 26, 255),
                                     outline=(60, 30, 90, 255), width=8)
img.alpha_composite(bg)

glow = Image.new("RGBA", (S, S), (0, 0, 0, 0))
mira(ImageDraw.Draw(glow), 70, NEON + (255,))
glow = glow.filter(ImageFilter.GaussianBlur(38))
img.alpha_composite(glow)
img.alpha_composite(glow)

line = Image.new("RGBA", (S, S), (0, 0, 0, 0))
mira(ImageDraw.Draw(line), 44, (226, 190, 255, 255))
img.alpha_composite(line)

mask = Image.new("L", (S, S), 0)  # recorta el brillo al cuadrado redondeado
ImageDraw.Draw(mask).rounded_rectangle((24, 24, S - 24, S - 24), radius=200, fill=255)
img.putalpha(mask)

OUT.parent.mkdir(parents=True, exist_ok=True)
img.save(OUT)
print(OUT)
