"""Lector de demos: el mismo de demoparser2 (en Rust) pero como programa aparte, cs2-demo.exe (carpeta
demolector), para no necesitar polars, pyarrow ni pandas (unos 280 MB). Devuelve tablas ligeras (Tabla) con
las mismas columnas y los mismos valores que las de demoparser2:
- parse_header() → dict
- parse_ticks(props, ticks=…, players=…) → Tabla
- parse_event(nombre, player=…, other=…) → Tabla, o [] si no hay ninguno
- parse_events([nombres], player=…, other=…) → [(nombre, Tabla)]
- parse_grenades(extra=…) → Tabla

Si no encuentra cs2-demo.exe (por ejemplo, sin compilar en la copia del proyecto), usa demoparser2 (que
necesita pandas) y pasa sus tablas a Tabla.
"""
import json
import struct
import subprocess
from collections import namedtuple
from pathlib import Path

from .config import ROOT

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_EXE_CANDIDATES = (ROOT / "tools" / "demolector" / "cs2-demo.exe",              # versión instalada
                   ROOT / "demolector" / "target" / "release" / "cs2-demo.exe")  # copia del proyecto
# Tipo de cada columna → formato de memoryview.cast (Windows en x86: little endian, int de 4 bytes)
_DT = {"f32": ("f", 4), "i32": ("i", 4), "u32": ("I", 4), "u64": ("Q", 8), "bool": ("B", 1)}
_NAN = float("nan")


class Tabla:
    """Columnas con sus valores como listas de Python (igual que DataFrame.tolist() / to_dict("records"))."""
    __slots__ = ("_c", "_n")

    def __init__(self, cols, n=None):
        self._c = dict(cols)
        self._n = n if n is not None else max((len(v) for v in self._c.values()), default=0)

    @property
    def columns(self):
        return list(self._c)

    def __len__(self):
        return self._n

    def __getitem__(self, c):
        return self._c[c]

    def take(self, idx):
        """Las filas de esas posiciones, en ese orden."""
        return Tabla({k: [v[i] for i in idx] for k, v in self._c.items()}, len(idx))

    def to_dict(self, orient="records"):
        assert orient == "records"
        names = list(self._c)
        return [dict(zip(names, row)) for row in zip(*self._c.values())] if names else []

    def rows(self):
        """Como DataFrame.itertuples(index=False): una tupla con nombre por fila."""
        Row = namedtuple("Row", self.columns, rename=True)
        return [Row(*r) for r in zip(*self._c.values())]

    def where(self, keep):
        return self.take([i for i, k in enumerate(keep) if k])

    def groups(self, keys, by):
        """Como df.groupby(keys) (grupos por orden de clave, sin claves nulas) con cada grupo ordenado por la
        columna «by»."""
        idx = {}
        for i, k in enumerate(zip(*(self._c[c] for c in keys))):
            if any(x is None or x != x for x in k):
                continue
            idx.setdefault(k, []).append(i)
        out = []
        for k in sorted(idx):
            rows = idx[k]
            col = self._c[by]
            # Antes se ordenaba con el argsort de numpy (no estable). En 21 demos no hay ni un empate de tick
            # dentro de un grupo, así que el orden estable de Python da exactamente lo mismo, sin numpy.
            out.append((k, self.take(sorted(rows, key=col.__getitem__))))
        return out


def _from_pandas(df):
    if isinstance(df, list):
        return df
    return Tabla({c: df[c].tolist() for c in df.columns}, len(df))


def exe_path():
    return next((p for p in _EXE_CANDIDATES if p.is_file()), None)


def _column(meta, raw, n):
    t = meta["t"]
    if t == "json":
        return json.loads(raw)
    if t == "str":                       # diccionario: textos distintos + un índice por fila (−1 = nulo)
        (jl,) = struct.unpack_from("<I", raw, 0)
        uniq = json.loads(raw[4:4 + jl]) + [None]
        return [uniq[i] for i in memoryview(raw[4 + jl:4 + jl + 4 * n]).cast("i")]
    fmt, size = _DT[t]
    vals = memoryview(raw[:n * size]).cast(fmt).tolist()
    mask = raw[n * size:n * size + n] if meta["nulls"] else None
    # como polars → pandas: con nulos, los enteros pasan a float64 con NaN y los booleanos a objetos con None
    if t == "bool":
        return [None if mask and mask[i] else bool(v) for i, v in enumerate(vals)]
    if mask is None:
        return vals
    return [_NAN if m else float(v) for v, m in zip(vals, mask)]


def _read_tables(buf, event=False):
    out, pos = [], 0
    while True:
        (hl,) = struct.unpack_from("<I", buf, pos)
        pos += 4
        if not hl:
            return out
        head = json.loads(buf[pos:pos + hl])
        pos += hl
        data = {}
        for c in head["cols"]:
            data[c["name"]] = _column(c, buf[pos:pos + c["len"]], c["rows"])
            pos += c["len"]
        if event:                                # en los eventos demoparser2 ordena las columnas por nombre
            data = {k: data[k] for k in sorted(data)}
        out.append((head, Tabla(data, head["rows"])))


class DemoParser:
    def __init__(self, path):
        self.path = str(path)
        self._exe = exe_path()
        if self._exe is None:
            from demoparser2 import DemoParser as _DP
            self._dp = _DP(self.path)
        elif not Path(self.path).is_file():
            raise Exception(f"No such file or directory (os error 2). File name: {self.path}")

    def _run(self, req, event=False):
        r = subprocess.run([str(self._exe), self.path], input=json.dumps(req).encode(), capture_output=True,
                           creationflags=NO_WINDOW)
        if r.returncode:
            raise Exception(r.stderr.decode("utf-8", "replace").strip() or f"cs2-demo terminó con {r.returncode}")
        return _read_tables(r.stdout, event or req["op"] == "events")

    def parse_header(self):
        if self._exe is None:
            return self._dp.parse_header()
        return self._run({"op": "header"})[0][0]["header"]

    def parse_ticks(self, wanted_props, *, players=None, ticks=None):
        if self._exe is None:
            return _from_pandas(self._dp.parse_ticks(wanted_props, players=players, ticks=ticks))
        req = {"op": "ticks", "props": list(wanted_props), "ticks": [int(t) for t in ticks or []],
               "players": [int(p) for p in players or []]}
        return self._run(req)[0][1]

    def parse_event(self, event_name, *, player=None, other=None):
        if self._exe is None:
            return _from_pandas(self._dp.parse_event(event_name, player=player, other=other))
        t = self._run({"op": "event", "event": event_name, "player": list(player or []), "other": list(other or [])},
                      event=True)
        return t[0][1] if t else []

    def parse_events(self, event_name, *, player=None, other=None):
        if self._exe is None:
            return [(n, _from_pandas(d)) for n, d in self._dp.parse_events(event_name, player=player, other=other)]
        t = self._run({"op": "events", "events": list(event_name), "player": list(player or []),
                       "other": list(other or [])})
        return [(h["name"], df) for h, df in t]

    def parse_grenades(self, *, extra=None):
        if self._exe is None:
            return _from_pandas(self._dp.parse_grenades(extra=extra))
        return self._run({"op": "grenades", "extra": list(extra or [])})[0][1]
