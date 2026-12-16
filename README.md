# CS2 STATS 1.3

🇬🇧 **[English version](README.en.md)**

App de escritorio para Windows con tus estadísticas de Counter-Strike 2 calculadas **en tu propio PC**:
datos en vivo mientras juegas, análisis de demos, repetición 2D, clips de vídeo, lineups, historial de
csstats.gg, visor 3D de skins y minijuegos. Interfaz en **español o inglés**.

### Novedades de la 1.3
- **Informe post-partida nuevo**, al estilo de Leetify, Scope.gg y HLTV: intercambios, muertes aisladas,
  flashes que acaban en baja, granadas sin usar… comparados con tu media, con la partida y con tu franja
  de Premier, con consejos y las rondas para verlos en la Replay.
- **Rating 3.0 revisado** con el reequilibrio de HLTV y **rating estimado sin demo** (≈) para csstats,
  FACEIT y en vivo. Previsión de Premier con margen de error, vetos por rondas y puntería tipo Leetify
  (counter-strafe, tiempo hasta el daño, mira al aparecer).
- **Buscador de jugadas:** cualquier jugada de tus demos (tuya, de un compañero o de un rival) por tipo
  (ACE, clutch, defusa ninja, a través del humo, eco ganada…), arma, lado y economía; ábrela en la Replay
  o haz su clip 2D o 3D, o elige varias para un montaje.
- **Estilo de juego y profesionales:** 14 rasgos medidos igual para ti y para los pros de las demos de
  HLTV que añadas, tu rol (AWPer, entry, lurker, soporte…) y los profesionales que más se te parecen.
- **Mapas con callouts:** las zonas de 13 mapas sacadas del propio CS2, tu rendimiento en cada una, un
  modo para aprenderlas y **«Dónde te matan»**, con la línea de consola para practicar esa muerte contra
  un bot.
- **Binds:** tu teclado y tu ratón con los binds que tienes en CS2, compras con precios, aviso de lo que
  Valve bloquea en oficiales y la línea lista para pegar en la consola.
- **Miras de las demos:** tu mira y cómo te fue con cada una, las de compañeros, rivales y pros, y un
  probador de códigos.
- **En vivo:** loadout sugerido con los iconos del menú de compra y el dinero que tendrás si ganáis o
  perdéis; estado en Discord mientras juegas.
- **Rastreador de baneos:** avisa si banean después a alguien con quien jugaste. **Scouting de vetos:**
  los mapas de tus rivales de FACEIT antes del veto y el plan de Premier con tu grupo.
- **Ver en el móvil** sin QR (dirección corta y PIN), fuera de casa con Tailscale y con el PC apagado:
  el móvil guarda lo último que viste.
- **Tu año en CS2:** resumen tipo «Wrapped» en diapositivas (partidas, horas, Premier, mapas, rachas,
  némesis, mejor jugada…) con tarjeta para compartir y montaje del año.
- **Replay 2D:** pizarra con flechas, círculos, trazos y notas por ronda (salen en los clips 2D),
  probabilidad de victoria en directo y nombre de la zona de cada jugador.
- **Montajes automáticos** de la última partida, la semana, el mes o el año, y **envío a Discord** de
  clips, tarjetas y resúmenes de partida con un webhook (solo cuando tú lo pides).
- **Apariencia a tu gusto:** 9 temas y temas propios, colores, letra, fondo, colores para daltonismo y
  **modo streamer** (alias para los demás jugadores). Animaciones en cifras, gráficas y tarjetas.
- **Clips 3D** con la misma lista que los 2D (la demo se vuelve a bajar de Valve si ya no está), cortes
  automáticos entre bajas y sin rayos X. **Visor 3D:** las skins nuevas salen con sus colores reales.
- **Exportar** partidas, marcadores, rondas, armas, jugadas e inventario a Excel, CSV o JSON.

### Novedades de la 1.2
- **Visor 3D de skins** con el shader real de CS2: todas las armas, cuchillos y guantes, con float,
  patrón, pegatinas, llavero, StatTrak, tu inventario de Steam, precio orientativo y primera persona.
- **FACEIT:** tus partidas y perfil, y los rivales con su nivel e historial.
- **Niveles, prestigios y logros** con la XP de cada partida.
- **Análisis:** tu nivel frente a cada rango, mira y rapidez, zonas de impacto, ventaja numérica, errores
  por ronda, plan de entrenamiento y economía ronda a ronda.
- **Cuentas de Steam por separado**, cada una con sus estadísticas.
- **Clips:** clips 3D en vertical 9:16, aviso de jugadas al acabar la partida, textos y música de fondo.
- **Vista para OBS**, retos semanales y «Tu mes en CS2».
- **Instalador mucho más ligero:** el lector de demos va en Rust, las capturas de lineups se descargan por
  mapa y el traductor de las noticias se baja la primera vez que lo usas.

Tus datos se quedan en tu PC (`%LOCALAPPDATA%\CS2 STATS (datos)`): no se suben a ningún servidor y no
se borran al actualizar ni al desinstalar.

> **Versión oficial:** la única fuente oficial de CS2 STATS es
> [github.com/ferniplayer3d/cs2-stats](https://github.com/ferniplayer3d/cs2-stats). Descárgala solo de
> aquí: cualquier copia publicada en otro sitio o por otra persona no es oficial, y solo esta recibe las
> actualizaciones firmadas por el autor.

![Estadísticas de CS2 STATS](https://raw.githubusercontent.com/ferniplayer3d/cs2-stats/main/docs/capturas/01-estadisticas.png)

![Clip 2D de un multikill creado por la app](https://raw.githubusercontent.com/ferniplayer3d/cs2-stats/main/docs/capturas/clip-2d.gif)

---

## Capturas

| | |
|---|---|
| ![Replay 2D](https://raw.githubusercontent.com/ferniplayer3d/cs2-stats/main/docs/capturas/04-replay-2d.png) **Replay 2D** de cada ronda | ![Probabilidad de victoria](https://raw.githubusercontent.com/ferniplayer3d/cs2-stats/main/docs/capturas/06-probabilidad-de-victoria.png) **Probabilidad de victoria** por ronda |
| ![Análisis post-partida](https://raw.githubusercontent.com/ferniplayer3d/cs2-stats/main/docs/capturas/05-analisis-post-partida.png) **Análisis post-partida** | ![Mejores momentos](https://raw.githubusercontent.com/ferniplayer3d/cs2-stats/main/docs/capturas/07-mejores-momentos.png) **Mejores momentos** |
| ![Mapa de calor](https://raw.githubusercontent.com/ferniplayer3d/cs2-stats/main/docs/capturas/02-mapa-de-calor.png) **Mapas de calor** | ![Zonas débiles](https://raw.githubusercontent.com/ferniplayer3d/cs2-stats/main/docs/capturas/08-zonas-debiles.png) **Zonas débiles** por mapa |
| ![Lineups](https://raw.githubusercontent.com/ferniplayer3d/cs2-stats/main/docs/capturas/09-lineups.png) **Lineups** de profesionales | ![Clips](https://raw.githubusercontent.com/ferniplayer3d/cs2-stats/main/docs/capturas/10-clips.png) **Clips** de tus jugadas |
| ![Mapas y vetos](https://raw.githubusercontent.com/ferniplayer3d/cs2-stats/main/docs/capturas/03-mapas-y-vetos.png) **Mapas y vetos** | ![Market cap](https://raw.githubusercontent.com/ferniplayer3d/cs2-stats/main/docs/capturas/12-market-cap.png) **Market cap** de las skins |
| ![Visor 3D](https://raw.githubusercontent.com/ferniplayer3d/cs2-stats/main/docs/capturas/13-visor-3d.png) **Visor 3D** de skins con el shader de CS2 | ![Buscador de skins](https://raw.githubusercontent.com/ferniplayer3d/cs2-stats/main/docs/capturas/14-buscador-de-skins.png) **Buscador de skins** con precio orientativo |
| ![FACEIT](https://raw.githubusercontent.com/ferniplayer3d/cs2-stats/main/docs/capturas/15-faceit.png) **FACEIT** | ![Logros](https://raw.githubusercontent.com/ferniplayer3d/cs2-stats/main/docs/capturas/16-logros.png) **Logros** y niveles |
| ![Tu nivel](https://raw.githubusercontent.com/ferniplayer3d/cs2-stats/main/docs/capturas/17-tu-nivel.png) **Tu nivel** frente a cada rango | ![Plan de entrenamiento](https://raw.githubusercontent.com/ferniplayer3d/cs2-stats/main/docs/capturas/18-plan-de-entrenamiento.png) **Plan de entrenamiento** semanal |
| ![Estilo y pros](https://raw.githubusercontent.com/ferniplayer3d/cs2-stats/main/docs/capturas/19-estilo-y-pros.png) **Estilo de juego** frente a los pros | ![Buscador de jugadas](https://raw.githubusercontent.com/ferniplayer3d/cs2-stats/main/docs/capturas/20-buscador-de-jugadas.png) **Buscador de jugadas** |
| ![Tu año en CS2](https://raw.githubusercontent.com/ferniplayer3d/cs2-stats/main/docs/capturas/21-tu-ano-en-cs2.png) **Tu año en CS2** | ![Pizarra en la Replay](https://raw.githubusercontent.com/ferniplayer3d/cs2-stats/main/docs/capturas/22-pizarra-replay.png) **Pizarra** en la Replay 2D |
| ![Mapas con callouts](https://raw.githubusercontent.com/ferniplayer3d/cs2-stats/main/docs/capturas/23-mapas-callouts.png) **Mapas** con los nombres de cada zona | ![Dónde te matan](https://raw.githubusercontent.com/ferniplayer3d/cs2-stats/main/docs/capturas/24-donde-te-matan.png) **Dónde te matan**, para practicarlo contra un bot |
| ![Binds](https://raw.githubusercontent.com/ferniplayer3d/cs2-stats/main/docs/capturas/25-binds.png) **Binds** sobre tu teclado y tu ratón | ![Miras](https://raw.githubusercontent.com/ferniplayer3d/cs2-stats/main/docs/capturas/26-miras.png) **Miras** tuyas, de tus partidas y de los pros |
| ![En vivo](https://raw.githubusercontent.com/ferniplayer3d/cs2-stats/main/docs/capturas/27-en-vivo.png) **En vivo**, con el loadout sugerido | ![Apariencia](https://raw.githubusercontent.com/ferniplayer3d/cs2-stats/main/docs/capturas/28-apariencia.png) **Apariencia**: temas, modo streamer y más |
| ![Ver en el móvil](https://raw.githubusercontent.com/ferniplayer3d/cs2-stats/main/docs/capturas/29-ver-en-el-movil.png) **Ver en el móvil**, también fuera de casa | ![Case Clicker](https://raw.githubusercontent.com/ferniplayer3d/cs2-stats/main/docs/capturas/11-case-clicker.png) **Case Clicker** |

---

## Instalar y actualizar
- **Instalar:** descarga el instalador `CS2-STATS-instalador-….exe` de la
  [última versión](https://github.com/ferniplayer3d/cs2-stats/releases/latest) (en «Assets») y ejecútalo.
  Trae todo lo necesario: no hace falta instalar Python ni nada más.
- **Actualizar:** la app avisa sola cuando hay una versión nueva. Pulsa «Actualizar ahora»: descarga la
  actualización, comprueba su firma digital y se reinicia con la versión nueva.
- La ventana se cierra a la bandeja del sistema (junto al reloj). Para salir del todo: «Salir» en la bandeja.
- **Clips 3D:** necesitan además OBS Studio.

### «Windows protegió su PC» (SmartScreen)
Al abrir el instalador por primera vez, Windows puede mostrar ese aviso azul. Sale con los programas que
todavía tienen pocas descargas o que no llevan un certificado de firma de pago; no significa que tenga
virus. Para seguir: **«Más información» → «Ejecutar de todas formas»**. Si quieres comprobarlo antes:
- Descárgalo solo de [Releases](https://github.com/ferniplayer3d/cs2-stats/releases/latest) en este
  repositorio.
- Súbelo a [VirusTotal](https://www.virustotal.com/) y mira el análisis de decenas de antivirus.
- Las actualizaciones que se instalan desde la app van firmadas por el autor y la app rechaza cualquier
  archivo que no tenga esa firma.

## Seguridad (VAC)
La app **no toca la memoria ni los archivos de CS2**, no simula clics ni teclas en el juego y no pide
tu contraseña de Steam. Usa solo lo que Valve ofrece para esto: Game State Integration (un archivo de
configuración oficial), las demos de tus partidas y las APIs públicas de Steam.

---

## Todo lo que incluye la app

### Primeros pasos: se configura sola
- **Carpeta de CS2:** se encuentra sola en cada PC, aunque Steam no esté en la carpeta de siempre (busca
  en el registro de Steam y en las bibliotecas de Steam de todos los discos). En ⚙ Configuración se ve
  cómo la ha encontrado y hay un botón «Buscar de nuevo».
- **Cuentas de Steam:** detecta las cuentas que han iniciado sesión en Steam en el PC. Si hay varias,
  puedes quitar de la app las que no sean tuyas (y volver a añadirlas).
- **Carpetas de demos:** la de la app y la de `replays` de tu CS2, sin configurar nada.
- **Carpetas de guardado:** empiezan en blanco. La primera vez que guardas un clip 2D, un clip 3D, una
  tarjeta PNG o una copia de seguridad eliges su carpeta, y desde entonces se guarda ahí sola. Se cambian
  en ⚙ Configuración → Archivos guardados, donde también puedes activar que salga «Guardar como» cada vez.
- **Idiomas:** español e inglés (⚙ Configuración → Experiencia → Idioma). Se traduce toda la interfaz,
  los gráficos, los avisos de Windows y los diálogos de guardar.

### De dónde salen los datos
- **En vivo (GSI):** la app instala la configuración de Game State Integration de CS2. Con la app abierta,
  cada partida se guarda sola: K/D/A, MVPs, HS, rondas, tu posición, dónde matas y dónde mueres.
  Avisos de Windows al terminar cada partida.
- **Jugadores en vivo:** durante los primeros minutos de cada partida la app reconoce a los otros
  jugadores (a partir de la lista de «jugado recientemente con» de Steam) y muestra sus perfiles y un
  índice de sospecha de trampas (baneos VAC, antigüedad de la cuenta y datos públicos de Leetify; es una
  orientación, no una prueba), con enlaces a Leetify, csstats y cs2tracker.
- **Demos:** busca demos nuevas en la carpeta `replays` de CS2 y en su propia carpeta, o las importas con
  «Importar .dem». De las demos salen marcador completo, ADR, KAST, rating 3.0, duelos iniciales,
  multikills, daño de utilidad, flashes, kills por arma y tu Premier antes y después.
- **Descarga automática de demos:** con Steam abierto y CS2 cerrado, pide a Valve tus partidas recientes
  (con tu sesión de Steam, sin contraseña) y descarga, importa y analiza las que falten. Con tu clave de
  la Steam Web API y tu código de autenticación (opcionales, se guardan solo en tu PC) no se pierde
  ninguna partida aunque juegues muchas seguidas.
- **Historial de csstats.gg:** guarda tu perfil de csstats.gg desde el navegador e impórtalo; se suman
  todas tus partidas antiguas sin duplicados.
- Si una partida llega por varias vías (en vivo, demo, csstats), se une en una sola.

### Estadísticas
- **Resumen** con tus medias y tendencia, **rating 3.0 por partida** en gráfico (revisado según el
  reequilibrio de HLTV; sin demo se estima con el marcador y sale con «≈»).
- **Previsión de Premier** con su margen de error.
- **Rastreador de baneos:** vigila a los jugadores de tus partidas y avisa si los banean después, con su
  partida y cómo jugó.
- **Mapas:** rendimiento por mapa y lado; **mapas y vetos** recomendados.
- **Bajas por arma.**
- **Comparar periodos** (por ejemplo, este mes contra el anterior).
- **Compañeros frecuentes** y cómo te va con cada uno.
- **Perfil de csstats.gg** con tus totales.
- **Partidas:** lista completa; al abrir una ves el marcador de los 10 jugadores y todo su detalle.
- **Mapas de calor y puntería:** kills, muertes y utilidad sobre el radar oficial, filtrables por
  jugador, lado, ronda y piso; puntería de los 10 (precisión, primera bala, cabeza, TTK, colocación de mira).
- **Inventario de Steam:** valor total en euros con precios de CSFloat, objetos por valor y evolución.
- **Varias cuentas de Steam:** cada una con sus estadísticas; se elige en ⚙ Configuración → Mi cuenta.

### Extras
- Sesiones de juego, duelos, tradeos y clutches, economía por ronda.
- **Zonas débiles por mapa:** dónde mueres, desde dónde te matan y dónde eres fuerte.
- **Objetivos y tendencias** (por ejemplo, ADR ≥ 80 en las últimas 10).
- **Utilidades:** avisos de Windows, copias de seguridad de la base de datos (una automática cada semana
  en la carpeta que elijas) y alertas de precio de las skins de tu inventario.

### Análisis
- **Informe post-partida:** veredicto, seis áreas con nota y foco para la próxima partida. Cada métrica
  (intercambios, muertes aisladas, flashes útiles, granadas sin usar, duelos iniciales, clutches…) se
  compara con tu media, con la partida y con tu franja de Premier, y cada consejo trae sus rondas para
  verlas en la Replay. Con la **probabilidad de victoria por ronda** para ver qué jugadas la cambiaron.
- **Mejores momentos:** detecta tus ACEs, clutches, multikills y jugadas destacadas.
- **Análisis de granadas:** qué tal usas cada humo, flash, HE y molotov.
- **Demos de profesionales.**
- **Jugadores:** quién ha jugado contigo y contra ti, con sus perfiles.
- **Tu nivel:** tus números frente a los de cada rango de Premier.
- **Mira y rapidez, zonas de impacto y ventaja numérica** (cómo juegas los 5 contra 4, 4 contra 5…).
- **Errores por ronda, plan de entrenamiento semanal y economía ronda a ronda.**
- **Buscador de jugadas:** filtra todas las jugadas de tus demos (las tuyas, las de tus compañeros o las de
  los rivales) por tipo, detalle, arma, lado, economía y resultado; cada una se abre en la Replay siguiendo
  a ese jugador o se convierte en clip 2D o 3D, y puedes elegir varias para un montaje.
- **Estilo de juego y profesionales:** primer duelo, AWP, intercambios, flashes, granadas, jugar solo,
  clutch, supervivencia, primera bala, reacción… en percentil frente a los profesionales de las demos de
  HLTV que pongas en `demos\pro`; tu rol y los 5 pros con un estilo más parecido al tuyo.

### FACEIT
Tus partidas y tu perfil de FACEIT con su API oficial, y los rivales de cada partida con su nivel e
historial. **Scouting de vetos:** con la sala abierta, los mapas de cada rival (FACEIT, Leetify o tus
demos) y qué banear; para Premier, un plan con los compañeros que marques.

### Mapas
- **Callouts** de 13 mapas sacados del propio CS2, con sus nombres en español e inglés.
- Tus bajas y muertes por zona, y un modo para aprenderlas (encontrar la zona o decir su nombre).
- **Dónde te matan:** tus muertes por sitio, con la línea de consola para practicarlas contra un bot.

### Binds y miras
- **Binds:** teclado y ratón con tus binds leídos de CS2, acciones por categorías, compras con precios
  reales, aviso de lo que Valve bloquea en oficiales y la línea lista para pegar en la consola (o como
  `autoexec.cfg`). La app solo lee tus archivos de CS2: nunca los cambia.
- **Miras:** los códigos de mira de tus demos, cómo te fue con cada una, las de compañeros, rivales y
  pros, y un probador de códigos.

### Visor 3D de skins
- Cualquier skin de cualquier arma, cuchillo o guante, pintada con el **shader real de CS2** que lee de tu
  juego: float, patrón (seed), desgaste y colores como en la inspección.
- **Buscador** en ventana emergente con el icono y el precio orientativo de cada skin, pegatina y llavero.
- **Pegatinas y llaveros** de todo el juego en su sitio (holográficas, purpurina, doradas…) y
  **contador StatTrak** con el número que quieras.
- **Tu inventario de Steam:** carga tus skins con sus pegatinas, llavero, float y patrón exactos.
- **Precio orientativo** (CSFloat), cielos de los mapas de CS2 para la luz y los reflejos, capturas y
  **primera persona** con la animación de inspeccionar.

### Replay 2D
Repetición ronda a ronda de cada demo, que se conserva aunque borres la demo: posiciones y mirada de los
10 jugadores a 60 fps, vida, armadura, dinero, armas, granadas con trayectoria, humos, fuegos, flashes,
bomba, killfeed, disparos y línea de tiempo. Velocidad de 0,25× a 8×, zoom, seguir a un jugador y atajos
de teclado (espacio, flechas, N/P).

**Pizarra:** lápiz, flecha, círculo y notas de texto en 5 colores (atajos D, F, C, T y Ctrl+Z). Las notas
aparecen en su momento de la ronda y se marcan en la línea de tiempo; todo se guarda por ronda, sale en
los clips 2D y en el Buscador de jugadas con el filtro «Con nota tuya».

### Clips
- **Clips 2D:** vídeos de tus mejores jugadas sobre el radar, en 16:9 o 9:16 (para móvil), hasta 4K,
  codificados con la tarjeta gráfica (NVENC). Intro con tu nombre de jugador, tarjetas de cada jugada,
  cámara lenta en tus bajas y avance rápido en los ratos muertos.
- **Clips 3D:** graba tus jugadas dentro del propio CS2 (modo repetición) con OBS Studio, de forma
  automática, en horizontal o en vertical 9:16. Los cambios en OBS son temporales y se deshacen al terminar.
- **Aviso de jugadas** al acabar la partida, con botones para crear el clip 2D o 3D de cada una; textos
  en los clips y música de fondo (⚙ Configuración → Clips).
- **Montajes automáticos:** tus mejores jugadas de la última partida, la semana, el mes o el año en un
  solo vídeo, en el orden en que se jugaron.
- **Discord:** con el webhook de tu canal (⚙ Configuración → Discord) aparece «Enviar a Discord» en los
  clips, las tarjetas y cada partida; los vídeos de más de 10 MB se comprimen solos. Opcionalmente, el
  resumen de cada partida nueva al terminar. Nunca se envía nada sin que lo actives.
- **Tarjetas PNG** de tus partidas para compartir.

### Lineups
Biblioteca de lineups de granadas por mapa, con capturas desde CS2 (se descargan por mapa la primera vez)
y enlaces a csnades.gg.

### Niveles y logros
Niveles y prestigios con la XP de cada partida, logros, retos semanales, «Tu mes en CS2» y **«Tu año en
CS2»**: un resumen en diapositivas con tus partidas, horas, Premier, mapas, rachas, compañero, némesis,
mejor partida y mejor jugada, con tarjeta para compartir (se avisa en diciembre y enero).

### Exportar tus datos
⚙ Configuración → Exportar datos: partidas, marcador de los 10 jugadores, rondas, armas, jugadas e
inventario en **Excel (.xlsx)**, **CSV** o **JSON**, todo o solo lo que dejan ver los filtros.

### Minijuegos
**Case Clicker:** haz clic para ganar dinero, compra mejoras y abre las 42 cajas de armas reales de CS2,
con sus skins en HD y sus probabilidades por rareza. Las cajas más antiguas (y caras) se desbloquean
más adelante.

### Noticias
- Versión de CS2 instalada y si está al día.
- Notas de parche oficiales de Valve, agrupadas y con los cambios importantes marcados; traducción al
  español en tu PC, sin internet.
- **Market cap de las skins** de CS2 en euros (cs2cap.com y Pricempire).
- Todo se actualiza solo cada 6 horas.

### Ver en el móvil
- Abre la app en el navegador del móvil con una dirección corta y un PIN (o el QR).
- **Fuera de casa** con Tailscale, si lo tienes instalado en el PC.
- **Con el PC apagado:** el móvil guarda lo último que viste. Para eso la app crea su propio certificado,
  que solo vale para tu red de casa.

### Comodidad
- **Arrancar con CS2:** la app se abre sola en segundo plano cuando abres el juego.
- **Paneles movibles:** arrastra cada panel por su cabecera (o Alt + ↑/↓) para ordenarlos a tu gusto;
  en Apariencia hay un botón para volver al orden original.
- **Vista para OBS:** una barra con tus datos (K/D, aim, rating, ADR…) para poner en directo.
- **En vivo:** loadout sugerido con los iconos del menú de compra, cuánto tendrás si ganáis o perdéis y
  estado en Discord mientras juegas.
- **Apariencia:** 9 temas (neón morado por defecto) y temas propios, colores, fondo, letra, esquinas,
  densidad, colores para daltonismo y animaciones. **Modo streamer:** alias para los demás jugadores y
  avatares difuminados (Ctrl+K).
- **Actualizaciones automáticas firmadas:** la app solo acepta actualizaciones firmadas por el autor.

---

## Licencia
© 2026 FerniPlayer. **Todos los derechos reservados.** Puedes descargar CS2 STATS de la fuente oficial
y usarla gratis para uso personal, pero no copiarla, modificarla, redistribuirla ni presentarla como
tuya sin permiso. Condiciones completas en [LICENSE](LICENSE).

Los componentes de terceros (FFmpeg, Python y sus librerías, Tauri, datos de CSGO-API…) siguen sus
propias licencias: ver [AVISOS-DE-TERCEROS.md](AVISOS-DE-TERCEROS.md).

**CS2 STATS es un proyecto no oficial y no tiene relación con Valve Corporation.** Counter-Strike,
Counter-Strike 2, CS2 y Steam son marcas de Valve Corporation.

---

## Feedback
¿Algo falla, tienes una idea o quieres decir qué te parece? Rellena un formulario (necesitas una cuenta
de GitHub, es gratis):
- 🐞 **[Algo no funciona](https://github.com/ferniplayer3d/cs2-stats/issues/new?template=error.yml)**
- 💡 **[Sugerencia o idea](https://github.com/ferniplayer3d/cs2-stats/issues/new?template=sugerencia.yml)**
- 💬 **[Opinión general](https://github.com/ferniplayer3d/cs2-stats/issues/new?template=opinion.yml)**

También puedes ver lo que han propuesto otros en [Issues](https://github.com/ferniplayer3d/cs2-stats/issues).
Lo que escribas es público: no pegues tu clave de la Steam Web API, tu código de autenticación ni contraseñas.
