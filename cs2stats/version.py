"""Versión de la app y de dónde salen las actualizaciones (ver cs2stats/updater.py).

Al publicar una actualización (tools\\publicar_actualizacion.py):
- sube VERSION (1.0.0 → 1.0.1 arreglos, 1.1.0 cosas nuevas);
- sube RUNTIME solo si cambian Python, sus librerías (.venv) o la ventana (src-tauri): entonces no
  basta con cambiar el código y la app ofrece el instalador completo.
"""
VERSION = "1.1.2"
RUNTIME = 1

# Repositorio público de GitHub de la app: el código y, en su pestaña Releases, cada versión (actualización
# firmada e instalador). Formato "usuario/repositorio". Vacío = la app no busca actualizaciones.
# Hasta la 1.1.1 las versiones salían de ferniplayer3d/cs2-stats-actualizaciones: la 1.1.2 se publica en
# los dos para que las apps antiguas den el salto a este.
REPO = "ferniplayer3d/cs2-stats"

# Clave pública con la que se comprueba la firma de cada actualización. La privada está solo en el PC
# del autor (data\firma_actualizaciones.key, fuera de Git): sin ella nadie puede publicar una
# actualización que la app acepte, aunque el repositorio sea público.
PUBLIC_KEY = "14aa69e79ab64165495e65bf4aecfc0b3e1bf5e6604a835138b98d8c888b322b"


def parse(v):
    try:
        return tuple(int(x) for x in str(v).split("."))
    except ValueError:
        return (0,)
