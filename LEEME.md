# CS2 Stats

Tus estadísticas de CS2 calculadas en tu PC, sin webs externas.

## Arrancar
Doble clic en `iniciar.bat`. Se abre el navegador en http://127.0.0.1:3030.

## Instalarla en otro PC
Ejecuta el instalador completo (`CS2 STATS - instalador completo.exe`): no hace falta nada más.
Cada usuario de Windows empieza en blanco con su propia cuenta de Steam; sus datos se guardan en
`%LOCALAPPDATA%\CS2 STATS (datos)` y no se borran al desinstalar o actualizar.
Para los clips 3D hace falta además OBS Studio.

## De dónde salen los datos
- **En vivo (GSI):** al arrancar, la app copia `gamestate_integration_cs2stats.cfg` en la carpeta `cfg` de CS2.
  Mientras la app esté abierta y juegues, cada partida se guarda sola (K/D/A, MVPs, HS, rondas ganadas/perdidas).
  Si CS2 ya estaba abierto la primera vez, reinícialo.
- **Demos:** cada minuto la app busca demos nuevas en `csgo\replays` (las que descargas desde *Ver → Tus partidas* en CS2)
  y en la carpeta `demos\` de este proyecto. También puedes usar el botón «Importar .dem».
  Las demos dan: marcador completo, ADR, KAST, rating (aprox. HLTV 1.0), duelos iniciales, multikills,
  daño de utilidad, flashes, kills por arma y tu rating Premier antes/después.
- **csstats.gg (historial antiguo):** abre tu perfil en csstats.gg en tu navegador, pulsa Ctrl+S →
  «Página web, completa» y guarda el `.html` en la carpeta `csstats\` (o usa el botón «Importar csstats»).
  Se importan todas tus partidas de esa página (fecha, mapa, marcador, K/D/A, HS%, ADR, rating, multikills,
  clutches, Premier/rango) y una foto de tus totales (clutches, entradas, armas con precisión, mapas por lado).
  Para actualizar, vuelve a guardar la página encima del mismo archivo: no se duplica nada.
- Si una partida se registró en vivo, vino de csstats y/o tienes su demo, se unen en una sola
  (mismo mapa, marcador, kills y muertes en fechas cercanas).

## Descarga automática de demos
Con Steam abierto y CS2 cerrado, la app pregunta a Valve cada 10 minutos por tus partidas recientes
(lo mismo que la pestaña «Tus partidas» de CS2, usando tu sesión de Steam: no pide contraseña),
descarga las demos que falten en `demos\` y las importa y analiza sola.
- Steam solo da tus ~8 últimas partidas. Para no perder ninguna si juegas muchas seguidas, en ⚙ Configuración
  puedes añadir tu clave de la Steam Web API, tu código de autenticación de partidas y el código de tu
  última partida (enlaces para conseguirlos en la propia pantalla). Se guardan solo en tu PC.
- Valve borra las demos a las pocas semanas: las que ya no están se marcan como «caducada».
- Botón «Buscar ahora» en ⚙ Configuración para no esperar a los 10 minutos.
- En `demos\` se guardan como máximo las **10 demos más recientes** (por fecha de la partida): al bajar una nueva
  se borra la más antigua. Sus estadísticas, mapas de calor y puntería se conservan en la base de datos.
  La carpeta `replays\` de CS2 no se toca.
- Las carpetas de demos se revisan cada 10 minutos.

## Inventario de Steam
Al final de la página: valor total de tu inventario de CS2 en euros con los precios de CSFloat (el anuncio más
barato de cada objeto, convertido con el cambio de CSFloat), objetos ordenados por valor y evolución.
Se actualiza solo cada 6 horas o con «Actualizar ahora». Tu inventario de Steam tiene que ser público.

## Arrancar con CS2
En Configuración (⚙) → «Arrancar con CS2». Crea un acceso directo en la carpeta Inicio de Windows que lanza
tools\vigilante.pyw (sin ventana): cada 5 s mira si cs2.exe está abierto y, si la app no está funcionando, la
arranca minimizada. La app sigue abierta al cerrar CS2 para bajar la demo.
«Abrir la página» (data\autostart.json): al cerrar CS2 (por defecto), al abrir CS2 o nunca. Si se actualiza
tools\vigilante.pyw, el vigilante se reinicia solo con la versión nueva.
Registro en data\vigilante.log. Al desactivarlo se borra el acceso directo y el vigilante se cierra solo.

## Pestaña Extras
Sesiones, duelos/tradeos/clutches, economía por ronda, zonas débiles por mapa (dónde mueres, desde dónde te matan
y dónde matas, con zonas peligrosas y fuertes), objetivos (p. ej. ADR ≥ 80 en las últimas 10) y evolución de la
puntería. En «Utilidades»: avisos de Windows al terminar de procesar una partida o al saltar una alerta, copias de
seguridad de la base de datos (una automática cada semana, se guardan 10 en data\backups) y alertas de precio de
las skins de tu inventario (se revisan cada hora con CSFloat).

## Pestaña Replay (repetición 2D)
Cada demo importada se convierte en una repetición ronda a ronda (data/replays/<id>.json.gz, ~1 MB), que se
conserva aunque la demo se borre. Muestra posiciones y mirada (16 muestras por segundo, interpoladas a 60 fps),
vida, armadura, kit, dinero, arma y granadas de cada jugador, trayectorias de granadas, humos, fuegos, flashes,
HE, bomba con cuenta atrás, killfeed, disparos y una línea de tiempo con las kills y la bomba.
Controles: espacio (pausa), ← → (5 s, con Mayús 1 s), ↑ ↓ (velocidad 0,25×–8×), N / P (ronda), rueda (zoom),
arrastrar (mover), clic en un jugador (seguirlo), doble clic (ver todo el mapa).

## Pestaña Noticias
- **Versión de CS2**: la que tienes instalada (game/csgo/steam.inf) y si está al día (API pública de Steam).
- **Última actualización y cambios importantes**: notas de parche oficiales de Valve (API de noticias de Steam),
  agrupadas por sección; las de jugabilidad, mapas, armas, Premier… se marcan como importantes.
- **En español**: Valve las publica en inglés; la app las traduce en tu PC, sin internet, con un modelo de
  traducción (Argos/OPUS-MT, data/models/en_es, ~80 MB, se descarga solo la primera vez) y un glosario de CS2.
  Cada texto se traduce una vez y se guarda. Con «ver original en inglés» ves el texto de Valve.
- **Market cap de las skins**, en euros con el cambio de CSFloat, con dos fuentes (métodos distintos, no se mezclan):
  - **cs2cap.com** (endpoint de su web, autorizado por ti): automática cada 6 horas, desde abril de 2026.
  - **Pricempire** (autorizado por ti): historial diario desde agosto de 2013, la época de CS:GO. Su web solo
    responde a navegadores, así que se importa a mano: abre el enlace del recuadro «Importar el historial»,
    guárdalo con Ctrl+S e impórtalo. Repítelo cuando quieras tener los últimos días.
  Todo se guarda en la tabla marketcap_points, así que el registro se acumula. Rangos hasta «Todo» y escala «log».
- **Se actualiza todo cada 6 horas** en segundo plano (noticias, traducción, versión y market cap).

## Mapas de calor y puntería
En la sección «Mapas de calor y puntería» eliges la partida en el desplegable (por defecto, la última),
y también en cada partida con demo (clic en la partida → abajo del todo):
- **Mapa de calor** sobre el radar oficial del mapa: kills, muertes y utilidad (humos, flashes, HE, molotovs),
  filtrable por jugador, equipo, lado T/CT y piso (Nuke, Train, Vertigo). Vista de puntos o de calor.
  Fila de rondas (T y CT): haz clic en una o varias para resaltar sus eventos; el resto se difumina.
- **Puntería** de los 10 jugadores: precisión, primera bala, impactos a la cabeza, disparos estando quieto,
  kills de una bala, TTK y colocación de mira.
- Los radares se sacan directamente de los archivos de tu CS2 (`pak01_dir.vpk`) y se guardan en `data/radars/`.
- **En vivo** (con la app abierta mientras juegas): se registran tu posición, dónde haces cada kill,
  dónde mueres y las balas que disparas. Salen en el mini-radar de la tarjeta EN VIVO, en el mapa de calor
  de la partida (modo «Posición» incluido) y en la vista acumulada. CS2 solo envía tus propios datos durante
  la partida: granadas, impactos y los demás jugadores llegan cuando importas la demo.
- Si tenías CS2 abierto cuando se actualizó la app, reinícialo para que lea la nueva configuración de GSI.

## Archivos
- `data/cs2stats.db` — tu base de datos (SQLite). Haz copia si quieres conservar el historial.
- `tools/simular_gsi.py` — simula una partida GSI para probar sin jugar (crea una partida falsa; bórrala desde la app).
