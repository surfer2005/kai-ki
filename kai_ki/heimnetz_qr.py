"""QR-Code ohne Zusatzpaket (Chat im Heimnetz, ab 0.1.34): Einstellungen → Chat im Heimnetz zeigt die Einrichtungs-Adresse für
iPhone/iPad als QR-Code. Reiner Teil ohne Qt. Byte-Modus, Fehlerkorrektur L, Versionen 1–5 (bis 106 Zeichen — eine Heimnetz-Adresse
wie „http://192.168.178.40:8080/einrichten“ braucht Version 3). Verfahren nach ISO/IEC 18004 (Aufbau wie die bekannte freie
Umsetzung „qrcodegen“ von Project Nayuki, MIT): Reed-Solomon über GF(256), alle acht Masken bewertet, die beste genommen."""

# Version → (Datenwörter, Fehlerkorrekturwörter) bei Stufe L — je Version genau EIN Block
BLOECKE_L = {1: (19, 7), 2: (34, 10), 3: (55, 15), 4: (80, 20), 5: (108, 26)}
AUSRICHTUNG = {1: [], 2: [6, 18], 3: [6, 22], 4: [6, 26], 5: [6, 30]}
STUFE_L = 1                                   # Formatbits der Fehlerkorrekturstufe L


class QrFehler(ValueError):
    pass


def _mal(x: int, y: int) -> int:
    """Multiplikation in GF(2^8) mit dem Polynom 0x11D."""
    z = 0
    for i in reversed(range(8)):
        z = (z << 1) ^ ((z >> 7) * 0x11D)
        z ^= ((y >> i) & 1) * x
    return z


def _teiler(grad: int) -> list[int]:
    erg = [0] * (grad - 1) + [1]
    wurzel = 1
    for _ in range(grad):
        for j in range(grad):
            erg[j] = _mal(erg[j], wurzel)
            if j + 1 < grad:
                erg[j] ^= erg[j + 1]
        wurzel = _mal(wurzel, 0x02)
    return erg


def _rest(daten: list[int], teiler: list[int]) -> list[int]:
    erg = [0] * len(teiler)
    for b in daten:
        f = b ^ erg.pop(0)
        erg.append(0)
        for i, c in enumerate(teiler):
            erg[i] ^= _mal(c, f)
    return erg


def _codewoerter(text: str) -> tuple[int, list[int]]:
    roh = text.encode("utf-8")
    version = next((v for v, (d, _e) in BLOECKE_L.items() if 4 + 8 + 8 * len(roh) <= d * 8), None)
    if version is None:
        raise QrFehler(f"Text zu lang für den QR-Code ({len(roh)} Bytes, höchstens 106)")
    daten, ec = BLOECKE_L[version]
    bits = [0, 1, 0, 0] + [(len(roh) >> i) & 1 for i in reversed(range(8))]
    for b in roh:
        bits += [(b >> i) & 1 for i in reversed(range(8))]
    bits += [0] * min(4, daten * 8 - len(bits))
    bits += [0] * (-len(bits) % 8)
    woerter = [int("".join(map(str, bits[i:i + 8])), 2) for i in range(0, len(bits), 8)]
    fuell = (0xEC, 0x11)
    while len(woerter) < daten:
        woerter.append(fuell[(len(woerter) - len(bits) // 8) % 2])
    return version, woerter + _rest(woerter, _teiler(ec))


class _Raster:
    def __init__(self, version: int):
        self.version = version
        self.n = version * 4 + 17
        self.feld = [[False] * self.n for _ in range(self.n)]
        self.fest = [[False] * self.n for _ in range(self.n)]      # Funktionsmuster (nicht maskiert)

    def setze(self, x: int, y: int, dunkel: bool) -> None:
        self.feld[y][x] = dunkel; self.fest[y][x] = True

    def funktionsmuster(self) -> None:
        n = self.n
        for i in range(n):
            self.setze(6, i, i % 2 == 0); self.setze(i, 6, i % 2 == 0)
        for cx, cy in ((3, 3), (n - 4, 3), (3, n - 4)):
            for dy in range(-4, 5):
                for dx in range(-4, 5):
                    x, y = cx + dx, cy + dy
                    if 0 <= x < n and 0 <= y < n:
                        self.setze(x, y, max(abs(dx), abs(dy)) not in (2, 4))
        pos = AUSRICHTUNG[self.version]
        for i, a in enumerate(pos):
            for j, b in enumerate(pos):
                if (i == 0 and j == 0) or (i == 0 and j == len(pos) - 1) or (i == len(pos) - 1 and j == 0):
                    continue
                for dy in range(-2, 3):
                    for dx in range(-2, 3):
                        self.setze(a + dx, b + dy, max(abs(dx), abs(dy)) != 1)
        self.formatbits(0)

    def formatbits(self, maske: int) -> None:
        n = self.n
        daten = STUFE_L << 3 | maske
        r = daten
        for _ in range(10):
            r = (r << 1) ^ ((r >> 9) * 0x537)
        bits = (daten << 10 | r) ^ 0x5412
        bit = lambda i: (bits >> i) & 1 == 1  # noqa: E731
        for i in range(6):
            self.setze(8, i, bit(i))
        self.setze(8, 7, bit(6)); self.setze(8, 8, bit(7)); self.setze(7, 8, bit(8))
        for i in range(9, 15):
            self.setze(14 - i, 8, bit(i))
        for i in range(8):
            self.setze(n - 1 - i, 8, bit(i))
        for i in range(8, 15):
            self.setze(8, n - 15 + i, bit(i))
        self.setze(8, n - 8, True)                                # immer dunkles Modul

    def daten(self, woerter: list[int]) -> None:
        n, i = self.n, 0
        rechts = n - 1
        while rechts >= 1:
            if rechts == 6:
                rechts = 5
            for vert in range(n):
                for j in range(2):
                    x = rechts - j
                    hoch = ((rechts + 1) & 2) == 0
                    y = n - 1 - vert if hoch else vert
                    if not self.fest[y][x] and i < len(woerter) * 8:
                        self.feld[y][x] = (woerter[i >> 3] >> (7 - (i & 7))) & 1 == 1
                        i += 1
            rechts -= 2

    def maskieren(self, maske: int) -> None:
        bedingung = (lambda x, y: (x + y) % 2 == 0, lambda x, y: y % 2 == 0, lambda x, y: x % 3 == 0,
                     lambda x, y: (x + y) % 3 == 0, lambda x, y: (x // 3 + y // 2) % 2 == 0,
                     lambda x, y: x * y % 2 + x * y % 3 == 0, lambda x, y: (x * y % 2 + x * y % 3) % 2 == 0,
                     lambda x, y: ((x + y) % 2 + x * y % 3) % 2 == 0)[maske]
        for y in range(self.n):
            for x in range(self.n):
                if not self.fest[y][x] and bedingung(x, y):
                    self.feld[y][x] = not self.feld[y][x]

    def strafe(self) -> int:
        """Bewertung nach ISO 18004 (Läufe, 2×2-Blöcke, Sucher-ähnliche Muster, Ausgewogenheit) — kleiner ist besser."""
        n, f, p = self.n, self.feld, 0
        zeilen = [f[y] for y in range(n)] + [[f[y][x] for y in range(n)] for x in range(n)]
        muster = ([True, False, True, True, True, False, True, False, False, False, False],
                  [False, False, False, False, True, False, True, True, True, False, True])
        for z in zeilen:
            lauf = 1
            for i in range(1, n + 1):
                if i < n and z[i] == z[i - 1]:
                    lauf += 1
                    continue
                if lauf >= 5:
                    p += 3 + lauf - 5
                lauf = 1
            for i in range(n - 10):
                if z[i:i + 11] in muster:
                    p += 40
        for y in range(n - 1):
            for x in range(n - 1):
                if f[y][x] == f[y][x + 1] == f[y + 1][x] == f[y + 1][x + 1]:
                    p += 3
        dunkel = sum(sum(z) for z in f)
        p += abs(dunkel * 20 - n * n * 10) // (n * n) * 10
        return p


def qr_matrix(text: str) -> list[list[bool]]:
    """Text → Modulraster (True = dunkel), ohne Ruhezone. Die beste der acht Masken."""
    version, woerter = _codewoerter(text)
    beste = None
    for maske in range(8):
        r = _Raster(version)
        r.funktionsmuster(); r.daten(woerter); r.maskieren(maske); r.formatbits(maske)
        s = r.strafe()
        if beste is None or s < beste[0]:
            beste = (s, r)
    return beste[1].feld


def svg(text: str, modul: int = 6, rand: int = 4, dunkel: str = "#17211F", hell: str = "#FFFFFF") -> str:
    """QR-Code als SVG (für die Einrichtungsseite im Browser)."""
    m = qr_matrix(text)
    n = len(m) + 2 * rand
    pfad = "".join(f"M{x + rand},{y + rand}h1v1h-1z" for y, z in enumerate(m) for x, d in enumerate(z) if d)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {n} {n}" width="{n * modul}" height="{n * modul}" '
            f'shape-rendering="crispEdges"><rect width="{n}" height="{n}" fill="{hell}"/><path d="{pfad}" fill="{dunkel}"/></svg>')
