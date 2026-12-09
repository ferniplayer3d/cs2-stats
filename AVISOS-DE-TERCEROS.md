# Avisos de terceros de CS2 STATS

CS2 STATS (© 2026 FerniPlayer, ver `LICENSE`) incluye o usa los componentes y datos de terceros que se
indican aquí. Cada uno sigue su propia licencia; la licencia de CS2 STATS no limita los derechos que
esas licencias te dan sobre ellos.

---

## Valve y Counter-Strike 2
CS2 STATS es un **proyecto no oficial y no tiene relación con Valve Corporation**, que no lo patrocina
ni lo respalda. Counter-Strike, Counter-Strike 2, CS2, Steam, sus logotipos y el contenido del juego
(mapas, radares, iconos, armas, skins, cajas y capturas del juego) son marcas y obras de Valve
Corporation, y se usan solo para mostrar tus propias estadísticas, sin fines comerciales.

- Los radares, iconos y archivos del juego se leen de la instalación de CS2 de cada usuario mientras
  la app funciona: no se reparten con la app.
- Las capturas de los lineups que trae el instalador están hechas dentro de CS2 (con el HUD oculto).
- Las imágenes de skins y cajas se cargan desde los servidores de Steam.
- La app no modifica CS2 ni su memoria: usa Game State Integration, las demos y las APIs de Steam.

---

## FFmpeg (incluido en el instalador)
- **Qué es:** `tools\ffmpeg\ffmpeg.exe`, compilación «9.1-essentials_build» de www.gyan.dev, usada para
  codificar los clips de vídeo.
- **Licencia:** GNU General Public License v3 (GPL-3.0). El texto completo va junto al programa, en
  `tools\ffmpeg\LICENSE.txt`, y la lista de componentes de la compilación en `tools\ffmpeg\README.txt`.
- **Código fuente:** FFmpeg https://github.com/FFmpeg/FFmpeg/commit/74e4393595 · compilación y
  librerías incluidas (x264, x265, etc.): https://www.gyan.dev/ffmpeg/builds/
- **Oferta del código fuente:** durante al menos 3 años desde la publicación de cada versión de
  CS2 STATS, cualquiera puede pedir una copia del código fuente correspondiente de esa compilación de
  FFmpeg abriendo un Issue en https://github.com/ferniplayer3d/cs2-stats/issues
- FFmpeg es © los desarrolladores de FFmpeg. CS2 STATS solo lo ejecuta como programa aparte.

---

## Datos de las cajas del Case Clicker: CSGO-API
Los datos de `static/cajas.json` (cajas, skins y rarezas) salen de CSGO-API
(https://github.com/ByMykel/CSGO-API), con esta licencia:

```
MIT License

Copyright (c) 2023 ByMykel

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

---

## Python y sus librerías (incluidos en el instalador)
- **Python 3.12** — Python Software Foundation License. Texto completo en `python\LICENSE.txt`.
- Librerías (su licencia completa va en `python\Lib\site-packages\<librería>.dist-info`):

| Librería | Licencia |
|---|---|
| Flask, Werkzeug, Jinja2, MarkupSafe, itsdangerous, click | BSD-3-Clause |
| blinker | MIT |
| numpy | BSD-3-Clause (y licencias compatibles de sus partes) |
| vpk, PyYAML | MIT |
| Pillow | MIT-CMU (HPND) |
| lz4, colorama | BSD |

## Lector de demos (`tools\demolector\cs2-demo.exe`)
- Hecho con los crates `parser` y `csgoproto` de **demoparser** (LaihoE, https://github.com/LaihoE/demoparser),
  licencia MIT; el texto va en `tools\demolector\LICENSE-demoparser.txt`. Usa además crates de Rust con
  licencia MIT o Apache-2.0.

## Ventana de escritorio
- **Tauri** y sus complementos — MIT o Apache-2.0.
- **Microsoft Edge WebView2** — lo instala Windows; no va dentro de la app.

## Se descargan al usarla (no van en la app)
- **Librerías del traductor** (ctranslate2, MIT; sentencepiece, Apache-2.0): se bajan de PyPI la primera vez
  que se traducen las noticias.
- **Capturas de los lineups:** cada mapa se descarga al abrirlo desde la release «lineups» del repositorio
  de la app.
- **Modelo de traducción inglés → español** de Argos Translate (basado en OPUS-MT), descargado de
  argos-net.com la primera vez que se traducen las noticias, bajo su propia licencia.
- **Datos de servicios externos:** Steam y su Web API (Valve), CSFloat, Leetify, cs2cap.com,
  Pricempire, csstats.gg, HLTV y csnades.gg. Sus datos y marcas pertenecen a cada servicio; la app solo
  los consulta o enlaza para mostrarte tu información.

## Lineups de profesionales
Los lineups que trae el instalador se han calculado a partir de demos públicas de partidas
profesionales. Los nombres de los jugadores y equipos pertenecen a sus titulares.
