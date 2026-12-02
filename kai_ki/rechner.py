"""Zustand dieses Macs für die Aktivität (0.1.31, Peter 2026-12-02: „gut, dass man ein Gespür bekommt und weiß, ob alles läuft“ —
„bau 1–6 noch mit ein“): Arbeitsspeicher (belegt, Druck, Auslagerung), was die geladenen Modelle davon belegen und seit wann,
Strom (Netzteil oder Akku, Stromsparmodus) und Wärme (bremst macOS?). Nur lesen. Das Zerlegen der Ausgaben von sysctl, vm_stat,
top, ps und pmset ist rein und ohne Mac prüfbar; auf anderen Systemen liefert alles None."""
import ctypes
import ctypes.util
import re
import subprocess
import sys

DRUCK_TEXT = {1: "normal", 2: "erhöht", 4: "kritisch"}
WAERME_TEXT = {0: "normal", 1: "etwas warm", 2: "warm – macOS bremst", 3: "sehr heiß – macOS bremst stark"}


def _lauf(befehl: list[str], timeout: float = 5) -> str:
    try:
        return subprocess.run(befehl, capture_output=True, text=True, timeout=timeout).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def _sysctl(name: str) -> str:
    return _lauf(["sysctl", "-n", name]).strip()


def groesse_bytes(text: str) -> int | None:
    """„5321M“, „1.2G“, „512K“, „5321M+“, „87B“ (top, vm.swapusage) → Bytes."""
    m = re.match(r"\s*([\d.,]+)\s*([BKMGT]?)", str(text or ""))
    if not m:
        return None
    zahl = float(m[1].replace(",", "."))
    return int(zahl * 1024 ** "BKMGT".index(m[2] or "B"))


def vm_stat_lesen(text: str) -> int | None:
    """Belegter Speicher aus vm_stat: aktiv + fest (wired) + vom Kompressor belegt — wie „Belegter Speicher“ in der Aktivitätsanzeige."""
    seite = re.search(r"page size of (\d+) bytes", text or "")
    if not seite:
        return None
    werte = {}
    for name, schluessel in (("Pages active", "aktiv"), ("Pages wired down", "fest"), ("Pages occupied by compressor", "kompressor")):
        m = re.search(re.escape(name) + r":\s+(\d+)", text)
        werte[schluessel] = int(m[1]) if m else 0
    return sum(werte.values()) * int(seite[1])


def swap_lesen(text: str) -> int | None:
    """„total = 2048.00M  used = 1162.25M  free = 885.75M  (encrypted)“ → benutzte Auslagerung in Bytes."""
    m = re.search(r"used = ([\d.]+[KMGT]?)", text or "")
    return groesse_bytes(m[1]) if m else None


def strom_lesen(batt: str, pmset: str = "") -> dict:
    """pmset -g batt (+ pmset -g) → {quelle: Netzteil|Akku|None, prozent, laedt, sparmodus}."""
    quelle = "Netzteil" if "'AC Power'" in (batt or "") else ("Akku" if "'Battery Power'" in (batt or "") else None)
    m = re.search(r"(\d+)%;\s*([a-zA-Z ]+);", batt or "")
    prozent = int(m[1]) if m else None
    laedt = bool(m and m[2].strip() == "charging")
    spar = re.search(r"lowpowermode\s+(\d)", pmset or "")
    return {"quelle": quelle, "prozent": prozent, "laedt": laedt, "sparmodus": bool(spar and spar[1] == "1")}


def waerme_aus_pmset(text: str) -> int | None:
    """Rückfall ohne Objective-C: pmset -g therm. „CPU_Speed_Limit = 70“ oder eine Warnstufe > 0 → gebremst."""
    if not text:
        return None
    m = re.search(r"CPU_Speed_Limit\s*=\s*(\d+)", text)
    if m and int(m[1]) < 100:
        return 3 if int(m[1]) < 60 else 2
    m = re.search(r"(?:thermal|performance) warning level\s*[:=]?\s*(\d+)", text, re.I)
    if m:
        return min(3, int(m[1])) if int(m[1]) > 0 else 0
    return 0


_objc = {}


def waerme_stufe() -> int | None:
    """NSProcessInfo.thermalState: 0 normal · 1 etwas warm · 2 warm (macOS bremst) · 3 sehr heiß. Über die Objective-C-Laufzeit,
    ohne Zusatzpaket; geht das nicht, pmset -g therm."""
    if sys.platform != "darwin":
        return None
    try:
        if "f" not in _objc:
            objc = ctypes.cdll.LoadLibrary(ctypes.util.find_library("objc"))
            ctypes.cdll.LoadLibrary("/System/Library/Frameworks/Foundation.framework/Foundation")
            objc.objc_getClass.restype = ctypes.c_void_p; objc.objc_getClass.argtypes = [ctypes.c_char_p]
            objc.sel_registerName.restype = ctypes.c_void_p; objc.sel_registerName.argtypes = [ctypes.c_char_p]
            adresse = ctypes.cast(objc.objc_msgSend, ctypes.c_void_p).value
            objekt = ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)(adresse)
            zahl = ctypes.CFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.c_void_p)(adresse)
            info = objekt(objc.objc_getClass(b"NSProcessInfo"), objc.sel_registerName(b"processInfo"))
            _objc["f"] = (lambda: zahl(info, objc.sel_registerName(b"thermalState"))) if info else None
        if _objc["f"]:
            s = int(_objc["f"]())
            if 0 <= s <= 3:
                return s
    except (OSError, AttributeError, TypeError, ValueError):
        _objc["f"] = None
    return waerme_aus_pmset(_lauf(["pmset", "-g", "therm"]))


def top_lesen(text: str) -> dict[int, int]:
    """top -l 1 -stats pid,mem → {pid: Bytes}. MEM ist der „Speicherbedarf“ wie in der Aktivitätsanzeige (mit Grafikspeicher —
    die Modelle rechnen auf dem Grafikteil, RSS allein wäre viel zu klein)."""
    aus = {}
    for z in (text or "").splitlines():
        m = re.match(r"\s*(\d+)\s+([\d.]+[BKMGT])\+?\s*$", z)
        if m:
            aus[int(m[1])] = groesse_bytes(m[2])
    return aus


def etime_sekunden(text: str) -> int | None:
    """ps etime „[[TT-]hh:]mm:ss“ → Sekunden."""
    m = re.match(r"\s*(?:(\d+)-)?(?:(\d+):)?(\d+):(\d+)\s*$", text or "")
    if not m:
        return None
    t, h, mi, s = (int(x) if x else 0 for x in m.groups())
    return ((t * 24 + h) * 60 + mi) * 60 + s


def prozesse(pids: list[int]) -> dict[int, dict]:
    """{pid: {bytes, seit_s}} für die laufenden Modell-Prozesse."""
    pids = [p for p in pids if p]
    if not pids or sys.platform != "darwin":
        return {}
    speicher = top_lesen(_lauf(["top", "-l", "1", "-stats", "pid,mem"] + [x for p in pids for x in ("-pid", str(p))], timeout=8))
    aus = {}
    for z in _lauf(["ps", "-o", "pid=,rss=,etime=", "-p", ",".join(map(str, pids))]).splitlines():
        teile = z.split()
        if len(teile) == 3 and teile[0].isdigit():
            pid = int(teile[0])
            aus[pid] = {"bytes": speicher.get(pid) or int(teile[1]) * 1024, "seit_s": etime_sekunden(teile[2])}
    return aus


def stand(pids: list[int] | None = None) -> dict:
    """Alles auf einmal (braucht gut eine Sekunde, im Hintergrund aufrufen)."""
    if sys.platform != "darwin":
        return {"gesamt": None, "belegt": None, "druck": None, "swap": None, "strom": strom_lesen(""), "waerme": None, "prozesse": {}}
    gesamt = _sysctl("hw.memsize")
    druck = _sysctl("kern.memorystatus_vm_pressure_level")
    return {"gesamt": int(gesamt) if gesamt.isdigit() else None, "belegt": vm_stat_lesen(_lauf(["vm_stat"])),
            "druck": int(druck) if druck.isdigit() else None, "swap": swap_lesen(_sysctl("vm.swapusage")),
            "strom": strom_lesen(_lauf(["pmset", "-g", "batt"]), _lauf(["pmset", "-g"])), "waerme": waerme_stufe(),
            "prozesse": prozesse(pids or [])}


def gb(b: int | None) -> str:
    """Bytes → „9,8 GB“ (unter 1 GB „640 MB“)."""
    if not b:
        return "0 GB"
    if b < 1024 ** 3:
        return f"{b / 1024 ** 2:.0f} MB"
    return f"{b / 1024 ** 3:.1f} GB".replace(".", ",")


def seit_text(s: int | None) -> str:
    if s is None:
        return ""
    if s < 60:
        return "seit eben"
    if s < 3600:
        return f"seit {s // 60} min"
    if s < 86400:
        return f"seit {s // 3600} h {s % 3600 // 60:02d} min"
    return f"seit {s // 86400} Tagen"
