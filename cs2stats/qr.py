"""Código QR mínimo (modo byte, corrección M, versiones 1–10) para abrir la app en el móvil.

Sin dependencias: sigue la norma ISO/IEC 18004 como la implementación de referencia de Nayuki.
Devuelve una matriz de booleanos (True = módulo oscuro) o directamente un SVG.
"""

# (codewords de corrección por bloque, [(nº bloques, datos por bloque), ...]) para el nivel M
_M = {
    1: (10, [(1, 16)]), 2: (16, [(1, 28)]), 3: (26, [(1, 44)]), 4: (18, [(2, 32)]), 5: (24, [(2, 43)]),
    6: (16, [(4, 27)]), 7: (18, [(4, 31)]), 8: (22, [(2, 38), (2, 39)]), 9: (22, [(3, 36), (2, 37)]),
    10: (26, [(4, 43), (1, 44)]),
}
_ALIGN = {1: [], 2: [6, 18], 3: [6, 22], 4: [6, 26], 5: [6, 30], 6: [6, 34], 7: [6, 22, 38], 8: [6, 24, 42],
          9: [6, 26, 46], 10: [6, 28, 50]}


def _gmul(x, y):
    z = 0
    for i in range(7, -1, -1):
        z = (z << 1) ^ ((z >> 7) * 0x11D)
        z ^= ((y >> i) & 1) * x
    return z & 0xFF


def _rs_divisor(degree):
    res = [0] * (degree - 1) + [1]
    root = 1
    for _ in range(degree):
        for j in range(len(res)):
            res[j] = _gmul(res[j], root)
            if j + 1 < len(res):
                res[j] ^= res[j + 1]
        root = _gmul(root, 0x02)
    return res


def _rs_remainder(data, divisor):
    res = [0] * len(divisor)
    for b in data:
        f = b ^ res.pop(0)
        res.append(0)
        for i, c in enumerate(divisor):
            res[i] ^= _gmul(c, f)
    return res


def _codewords(text):
    data = text.encode("utf-8")
    for ver in range(1, 11):
        ec, groups = _M[ver]
        cap = sum(n * d for n, d in groups)
        cc = 8 if ver < 10 else 16
        if 4 + cc + 8 * len(data) <= cap * 8:
            break
    else:
        raise ValueError("texto demasiado largo para el QR")
    bits = [0, 1, 0, 0] + [(len(data) >> i) & 1 for i in range(cc - 1, -1, -1)]
    for b in data:
        bits += [(b >> i) & 1 for i in range(7, -1, -1)]
    bits += [0] * min(4, cap * 8 - len(bits))
    bits += [0] * (-len(bits) % 8)
    out = [int("".join(map(str, bits[i:i + 8])), 2) for i in range(0, len(bits), 8)]
    pad = 0xEC
    while len(out) < cap:
        out.append(pad)
        pad ^= 0xEC ^ 0x11
    # bloques, corrección y entrelazado
    div = _rs_divisor(ec)
    blocks, k = [], 0
    for n, d in groups:
        for _ in range(n):
            blocks.append(out[k:k + d])
            k += d
    ecs = [_rs_remainder(b, div) for b in blocks]
    res = []
    for i in range(max(len(b) for b in blocks)):
        res += [b[i] for b in blocks if i < len(b)]
    for i in range(ec):
        res += [e[i] for e in ecs]
    return ver, res


_MASKS = [
    lambda x, y: (x + y) % 2 == 0, lambda x, y: y % 2 == 0, lambda x, y: x % 3 == 0,
    lambda x, y: (x + y) % 3 == 0, lambda x, y: (x // 3 + y // 2) % 2 == 0,
    lambda x, y: x * y % 2 + x * y % 3 == 0, lambda x, y: (x * y % 2 + x * y % 3) % 2 == 0,
    lambda x, y: ((x + y) % 2 + x * y % 3) % 2 == 0,
]


def format_bits(mask):
    """15 bits de formato para el nivel M (bits 00) y la máscara dada."""
    data = (0 << 3) | mask
    rem = data
    for _ in range(10):
        rem = (rem << 1) ^ ((rem >> 9) * 0x537)
    return ((data << 10) | (rem & 0x3FF)) ^ 0x5412


def _build(ver, cw, mask):
    size = ver * 4 + 17
    m = [[False] * size for _ in range(size)]
    fn = [[False] * size for _ in range(size)]

    def setf(x, y, dark):
        m[y][x] = dark
        fn[y][x] = True

    for i in range(size):
        setf(6, i, i % 2 == 0)
        setf(i, 6, i % 2 == 0)
    for cx, cy in ((3, 3), (size - 4, 3), (3, size - 4)):
        for dy in range(-4, 5):
            for dx in range(-4, 5):
                x, y = cx + dx, cy + dy
                if 0 <= x < size and 0 <= y < size:
                    setf(x, y, max(abs(dx), abs(dy)) not in (2, 4))
    al = _ALIGN[ver]
    last = len(al) - 1
    for i, a in enumerate(al):
        for j, b in enumerate(al):
            if (i == 0 and j == 0) or (i == 0 and j == last) or (i == last and j == 0):
                continue
            for dy in range(-2, 3):
                for dx in range(-2, 3):
                    setf(a + dx, b + dy, max(abs(dx), abs(dy)) != 1)
    bits = format_bits(mask)
    bit = lambda v, i: (v >> i) & 1 == 1
    for i in range(6):
        setf(8, i, bit(bits, i))
    setf(8, 7, bit(bits, 6))
    setf(8, 8, bit(bits, 7))
    setf(7, 8, bit(bits, 8))
    for i in range(9, 15):
        setf(14 - i, 8, bit(bits, i))
    for i in range(8):
        setf(size - 1 - i, 8, bit(bits, i))
    for i in range(8, 15):
        setf(8, size - 15 + i, bit(bits, i))
    setf(8, size - 8, True)
    if ver >= 7:
        rem = ver
        for _ in range(12):
            rem = (rem << 1) ^ ((rem >> 11) * 0x1F25)
        vb = (ver << 12) | (rem & 0xFFF)
        for i in range(18):
            a, b = size - 11 + i % 3, i // 3
            setf(a, b, bit(vb, i))
            setf(b, a, bit(vb, i))
    # datos en zigzag desde abajo a la derecha, saltando la columna 6 del patrón de tiempo
    i, total = 0, len(cw) * 8
    right = size - 1
    while right >= 1:
        if right == 6:
            right = 5
        for vert in range(size):
            for j in range(2):
                x = right - j
                up = ((right + 1) & 2) == 0
                y = size - 1 - vert if up else vert
                if not fn[y][x]:
                    if i < total:
                        m[y][x] = (cw[i >> 3] >> (7 - (i & 7))) & 1 == 1
                        i += 1
                    if _MASKS[mask](x, y):
                        m[y][x] = not m[y][x]
        right -= 2
    return m


def _penalty(m):
    size, p = len(m), 0
    for rows in (m, [list(c) for c in zip(*m)]):
        for row in rows:
            run, prev = 0, None
            for v in row:
                if v == prev:
                    run += 1
                else:
                    if run >= 5:
                        p += run - 2
                    run, prev = 1, v
            if run >= 5:
                p += run - 2
            s = "".join("1" if v else "0" for v in row)
            p += 40 * (s.count("10111010000") + s.count("00001011101"))
    for y in range(size - 1):
        for x in range(size - 1):
            if m[y][x] == m[y][x + 1] == m[y + 1][x] == m[y + 1][x + 1]:
                p += 3
    dark = sum(map(sum, m))
    p += abs(dark * 20 - size * size * 10) // (size * size) * 10
    return p


def matrix(text):
    ver, cw = _codewords(text)
    return min((_build(ver, cw, k) for k in range(8)), key=_penalty)


def svg(text, border=4):
    m = matrix(text)
    n = len(m) + border * 2
    path = "".join(f"M{x + border},{y + border}h1v1h-1z" for y, row in enumerate(m) for x, v in enumerate(row) if v)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {n} {n}" shape-rendering="crispEdges" role="img">'
            f'<rect width="{n}" height="{n}" fill="#fff"/><path d="{path}" fill="#000"/></svg>')
