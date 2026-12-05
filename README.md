# CS2 STATS 1.1.2

App de escritorio para Windows con tus estadísticas de Counter-Strike 2 calculadas **en tu propio PC**:
datos en vivo mientras juegas, análisis de demos, repetición 2D, clips de vídeo, lineups, historial de
csstats.gg y minijuegos. Interfaz en **español o inglés**.

Tus datos se quedan en tu PC (`%LOCALAPPDATA%\CS2 STATS (datos)`): no se suben a ningún servidor y no
se borran al actualizar ni al desinstalar.

---

## Instalar y actualizar
- **Primera vez:** descarga `CS2-STATS-instalador-1.1.2.exe` (en «Assets», más abajo) y ejecútalo.
  Ya trae la última versión y todo lo necesario: no hace falta instalar Python ni nada más.
- **Si ya la tienes:** la app avisa sola de la versión nueva. Pulsa «Actualizar ahora»: descarga la
  actualización, comprueba su firma digital y se reinicia con la versión nueva.
- La ventana se cierra a la bandeja del sistema (junto al reloj). Para salir del todo: «Salir» en la bandeja.
- **Clips 3D:** necesitan además OBS Studio.

## Feedback
¿Algo falla, tienes una idea o quieres decir qué te parece? Rellena un formulario (necesitas una cuenta
de GitHub, es gratis):
- 🐞 **[Algo no funciona](https://github.com/ferniplayer3d/cs2-stats/issues/new?template=error.yml)**
- 💡 **[Sugerencia o idea](https://github.com/ferniplayer3d/cs2-stats/issues/new?template=sugerencia.yml)**
- 💬 **[Opinión general](https://github.com/ferniplayer3d/cs2-stats/issues/new?template=opinion.yml)**

También puedes ver lo que han propuesto otros en [Issues](https://github.com/ferniplayer3d/cs2-stats/issues).
Lo que escribas es público: no pegues tu clave de la Steam Web API, tu código de autenticación ni contraseñas.

## Seguridad (VAC)
La app **no toca la memoria ni los archivos de CS2**, no simula clics ni teclas en el juego y no pide
tu contraseña de Steam. Usa solo lo que Valve ofrece para esto: Game State Integration (un archivo de
configuración oficial), las demos de tus partidas y las APIs públicas de Steam.

---

## Novedades de la 1.1.2
- **Todo en un solo sitio:** el código, las versiones y el feedback están ahora en
  [ferniplayer3d/cs2-stats](https://github.com/ferniplayer3d/cs2-stats). Las actualizaciones se buscan en
  su pestaña Releases.
- **Carpeta de CS2:** se encuentra sola en cada PC, aunque Steam no esté en la carpeta de siempre (busca
  también en las bibliotecas de Steam de todos los discos). En ⚙ Configuración se ve cómo la ha encontrado
  y hay un botón «Buscar de nuevo».
- **Cuentas:** si en el PC hay varias cuentas de Steam, puedes quitar de la app las que no sean tuyas (y
  volver a añadirlas).
- **Copias de seguridad:** ya no hay carpeta por defecto. La eliges tú la primera vez que haces una copia
  (o en ⚙ Configuración → Archivos guardados); sin carpeta no se hacen copias automáticas.
- **Archivos guardados:** las carpetas empiezan en blanco («Sin elegir») hasta que las eliges.

## Novedades de la 1.1.1
- **Carpetas de guardado:** la primera vez que guardas un clip 2D, un clip 3D o una tarjeta PNG eliges su
  carpeta en Windows, y desde entonces se guarda ahí sola, sin más ventanas. Si quieres que salga
  «Guardar como» cada vez, actívalo en ⚙ Configuración → Archivos guardados.

## Novedades de la 1.1
- **Idiomas:** español e inglés (⚙ Configuración → Experiencia → Idioma). Se traduce toda la interfaz,
  los gráficos, los avisos de Windows y los diálogos de guardar.
- **Jugadores en vivo:** durante los primeros minutos de cada partida la app reconoce a los otros
  jugadores (a partir de la lista de «jugado recientemente con» de Steam) y muestra sus perfiles y un
  índice de sospecha de trampas (baneos VAC, antigüedad de la cuenta y datos públicos de Leetify; es una
  orientación, no una prueba), con enlaces a Leetify, csstats y cs2tracker.
- **Rating 3.0** (antes 1.0) en todas las estadísticas.
- **Probabilidad de victoria por ronda** en el análisis post-partida, para ver qué jugadas la cambiaron.
- **Case Clicker:** las 42 cajas de armas reales de CS2 con sus skins e imágenes en HD; las cajas más
  antiguas (y caras) se desbloquean más adelante.
- **Carpetas de guardado:** la primera vez que guardas un clip 2D, un clip 3D o una tarjeta PNG eliges su
  carpeta, y desde entonces se guarda ahí sola. Se cambian en ⚙ Configuración → Archivos guardados, donde
  también puedes activar que salga «Guardar como» de Windows cada vez.
- **Paneles movibles:** arrastra cada panel por su cabecera (o Alt + ↑/↓) para ordenarlos a tu gusto.
  En Apariencia hay un botón para volver al orden original.
- **Replay:** el selector de velocidad aplica de verdad la velocidad elegida.
- **Clips:** la lista de partidas tiene scroll; la intro de «Mejores momentos» muestra tu nombre de jugador.

---

## Todo lo que incluye la app

### De dónde salen los datos
- **En vivo (GSI):** la app instala la configuración de Game State Integration de CS2. Con la app abierta,
  cada partida se guarda sola: K/D/A, MVPs, HS, rondas, tu posición, dónde matas y dónde mueres.
  Avisos de Windows al terminar cada partida.
- **Demos:** busca demos nuevas en la carpeta `replays` de CS2 y en su propia carpeta, o las importas con
  «Importar .dem». De las demos salen marcador completo, ADR, KAST, rating, duelos iniciales, multikills,
  daño de utilidad, flashes, kills por arma y tu Premier antes y después.
- **Descarga automática de demos:** con Steam abierto y CS2 cerrado, pide a Valve tus partidas recientes
  (con tu sesión de Steam, sin contraseña) y descarga, importa y analiza las que falten. Con tu clave de
  la Steam Web API y tu código de autenticación (opcionales, se guardan solo en tu PC) no se pierde
  ninguna partida aunque juegues muchas seguidas.
- **Historial de csstats.gg:** guarda tu perfil de csstats.gg desde el navegador e impórtalo; se suman
  todas tus partidas antiguas sin duplicados.
- Si una partida llega por varias vías (en vivo, demo, csstats), se une en una sola.

### Estadísticas
- **Resumen** con tus medias y tendencia, **rating por partida** en gráfico.
- **Previsión de Premier.**
- **Mapas:** rendimiento por mapa y lado; **mapas y vetos** recomendados.
- **Bajas por arma.**
- **Comparar periodos** (por ejemplo, este mes contra el anterior).
- **Compañeros frecuentes** y cómo te va con cada uno.
- **Perfil de csstats.gg** con tus totales.
- **Partidas:** lista completa; al abrir una ves el marcador de los 10 jugadores y todo su detalle.
- **Mapas de calor y puntería:** kills, muertes y utilidad sobre el radar oficial, filtrables por
  jugador, lado, ronda y piso; puntería de los 10 (precisión, primera bala, cabeza, TTK, colocación de mira).
- **Inventario de Steam:** valor total en euros con precios de CSFloat, objetos por valor y evolución.

### Extras
- Sesiones de juego, duelos, tradeos y clutches, economía por ronda.
- **Zonas débiles por mapa:** dónde mueres, desde dónde te matan y dónde eres fuerte.
- **Objetivos y tendencias** (por ejemplo, ADR ≥ 80 en las últimas 10).
- **Utilidades:** avisos de Windows, copias de seguridad automáticas de la base de datos y alertas de
  precio de las skins de tu inventario.

### Análisis
- **Análisis post-partida:** qué hiciste bien y mal en cada partida, con probabilidad de victoria por ronda.
- **Mejores momentos:** detecta tus ACEs, clutches, multikills y jugadas destacadas.
- **Análisis de granadas:** qué tal usas cada humo, flash, HE y molotov.
- **Demos de profesionales.**
- **Jugadores:** quién ha jugado contigo y contra ti, con sus perfiles.

### Replay 2D
Repetición ronda a ronda de cada demo, que se conserva aunque borres la demo: posiciones y mirada de los
10 jugadores a 60 fps, vida, armadura, dinero, armas, granadas con trayectoria, humos, fuegos, flashes,
bomba, killfeed, disparos y línea de tiempo. Velocidad de 0,25× a 8×, zoom, seguir a un jugador y atajos
de teclado (espacio, flechas, N/P).

### Clips
- **Clips 2D:** vídeos de tus mejores jugadas sobre el radar, en 16:9 o 9:16 (para móvil), hasta 4K,
  codificados con la tarjeta gráfica (NVENC). Intro, tarjetas de cada jugada, cámara lenta en tus bajas
  y avance rápido en los ratos muertos.
- **Clips 3D:** graba tus jugadas dentro del propio CS2 (modo repetición) con OBS Studio, de forma
  automática. Los cambios en OBS son temporales y se deshacen al terminar.
- **Tarjetas PNG** de tus partidas para compartir.

### Lineups
Biblioteca de lineups de granadas por mapa, con capturas desde CS2 y enlaces a csnades.gg.

### Minijuegos
**Case Clicker:** haz clic para ganar dinero, compra mejoras y abre las cajas reales de CS2 con sus
probabilidades por rareza.

### Noticias
- Versión de CS2 instalada y si está al día.
- Notas de parche oficiales de Valve, agrupadas y con los cambios importantes marcados; traducción al
  español en tu PC, sin internet.
- **Market cap de las skins** de CS2 en euros (cs2cap.com y Pricempire).
- Todo se actualiza solo cada 6 horas.

### Comodidad
- **Arrancar con CS2:** la app se abre sola en segundo plano cuando abres el juego.
- Tema neón morado, paneles ordenables, números con punto de millar y precios en euros.
- **Actualizaciones automáticas firmadas:** la app solo acepta actualizaciones firmadas por el autor.
