"""Protobuf mínimo (sin esquemas) para los mensajes del Game Coordinator de CS2."""


def varint(b, i):
    r = s = 0
    while True:
        c = b[i]
        i += 1
        r |= (c & 0x7F) << s
        s += 7
        if c < 0x80:
            return r, i


def decode(b):
    """bytes -> {campo: [valores]} (los mensajes anidados quedan como bytes)."""
    out, i = {}, 0
    while i < len(b):
        key, i = varint(b, i)
        f, wt = key >> 3, key & 7
        if wt == 0:
            v, i = varint(b, i)
        elif wt == 1:
            v, i = int.from_bytes(b[i:i + 8], "little"), i + 8
        elif wt == 5:
            v, i = int.from_bytes(b[i:i + 4], "little"), i + 4
        elif wt == 2:
            n, i = varint(b, i)
            v, i = b[i:i + n], i + n
        else:
            raise ValueError(f"wire type {wt} no soportado")
        out.setdefault(f, []).append(v)
    return out


def _enc_varint(v):
    out = bytearray()
    while True:
        b = v & 0x7F
        v >>= 7
        if v:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


def encode(fields):
    """{campo: int} -> bytes (solo enteros, suficiente para las peticiones)."""
    out = bytearray()
    for f, v in fields.items():
        out += _enc_varint(f << 3) + _enc_varint(int(v))
    return bytes(out)


def match_info(raw):
    """CDataGCCStrike15_v2_MatchInfo -> datos para descargar la demo."""
    m = decode(raw)
    info = {"matchid": m.get(1, [None])[0], "matchtime": m.get(2, [None])[0]}
    if 3 in m:
        w = decode(m[3][0])
        info["server"] = w.get(1, [None])[0]
        info["tv_port"] = w.get(2, [None])[0]
    rounds = [decode(r) for r in m.get(5, [])]
    for r in rounds:
        if 1 in r:
            info["reservationid"] = r[1][0]
        if 3 in r:
            try:
                url = r[3][0].decode()
                if url.startswith("http"):
                    info["url"] = url
            except UnicodeDecodeError:
                pass
    if rounds:
        last = rounds[-1]
        info["team_scores"] = last.get(12, [])
    return info
