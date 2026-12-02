"""Aktivität (0.1.27, Peter 2026-12-02: „früher hat man gesehen, wie viel Tokens verbraucht wurden … ein Fenster, wo zu sehen ist,
was läuft — so hat man ja gar keine Kontrolle mehr“): was gerade läuft (Aufträge aus KAI, Chat auf diesem Mac, Downloads) und was
erledigt ist — mit Dauer und Tokens. Die erledigten Einträge bleiben nach einem Neustart erhalten (`aktivitaet.jsonl`, die letzten
500). Reine Teile ohne Qt."""
import json
import threading
import time
from datetime import datetime
from pathlib import Path

from . import einstellungen

HOECHSTENS = 500
ART_NAME = {"chat": "Chat", "lesen": "Seite lesen", "sprechen": "Sprechen", "hoeren": "Mikrofon", "chat_mac": "Chat (Mac)"}


def datei() -> Path:
    return einstellungen.ORDNER / "aktivitaet.jsonl"


class Protokoll:
    def __init__(self):
        self._sperre = threading.Lock()
        self.laufend: dict[str, dict] = {}       # Schlüssel → {von, art, text, seit}
        self.erledigt: list[dict] = self._laden()

    def _laden(self) -> list[dict]:
        try:
            zeilen = datei().read_text("utf-8").splitlines()
        except OSError:
            return []
        raus = []
        for z in zeilen[-HOECHSTENS:]:
            try:
                raus.append(json.loads(z))
            except ValueError:
                continue
        return list(reversed(raus))              # neueste zuerst

    def begonnen(self, schluessel: str, von: str, art: str, text: str = "") -> None:
        with self._sperre:
            self.laufend[schluessel] = {"von": von, "art": art, "text": text, "seit": time.time()}

    def beendet(self, schluessel: str | None, e: dict) -> dict:
        """Erledigten Auftrag festhalten. e = {von, art, ok, dauer_s, tokens_ein, tokens_aus, fehler?, id?}."""
        eintrag = {"zeit": datetime.now().isoformat(timespec="seconds"), "von": e.get("von") or e.get("quelle") or "",
                   "art": e.get("art") or "lesen", "ok": bool(e.get("ok")), "dauer_s": round(float(e.get("dauer_s") or 0), 1),
                   "tokens_ein": int(e.get("tokens_ein") or 0), "tokens_aus": int(e.get("tokens_aus") or 0)}
        for k in ("id", "fehler", "gestoppt", "ton_s", "zeichen"):
            if e.get(k) not in (None, "", False):
                eintrag[k] = e[k] if k != "fehler" else str(e[k])[:300]
        with self._sperre:
            if schluessel:
                self.laufend.pop(schluessel, None)
            self.erledigt.insert(0, eintrag)
            del self.erledigt[HOECHSTENS:]
            try:
                d = datei(); d.parent.mkdir(parents=True, exist_ok=True)
                with d.open("a", encoding="utf-8") as f:
                    f.write(json.dumps(eintrag, ensure_ascii=False) + "\n")
                if d.stat().st_size > 400_000:         # gelegentlich kürzen: nur die letzten 500 behalten
                    d.write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in reversed(self.erledigt)), "utf-8")
            except OSError:
                pass
        return eintrag

    def abgebrochen(self, schluessel: str) -> None:
        with self._sperre:
            self.laufend.pop(schluessel, None)

    def heute(self, jetzt: datetime | None = None) -> dict:
        """Kennzahlen von heute: Aufträge, Tokens hinein/heraus, Rechenzeit (s)."""
        tag = (jetzt or datetime.now()).date().isoformat()
        h = [e for e in self.erledigt if str(e.get("zeit", "")).startswith(tag)]
        return {"anzahl": len(h), "tokens_ein": sum(e.get("tokens_ein", 0) for e in h),
                "tokens_aus": sum(e.get("tokens_aus", 0) for e in h), "sekunden": sum(e.get("dauer_s", 0) for e in h)}


def zeit_text(iso: str, heute: datetime | None = None) -> str:
    """„14:32:05“ für heute, sonst „30.11. 13:58:30“."""
    try:
        d = datetime.fromisoformat(iso)
    except (TypeError, ValueError):
        return ""
    if d.date() == (heute or datetime.now()).date():
        return f"{d:%H:%M:%S}"
    return f"{d:%d.%m.} {d:%H:%M:%S}"


def zahl(n: int | float) -> str:
    """Deutsche Tausenderpunkte: 5039 → „5.039“."""
    return f"{int(round(n)):,}".replace(",", ".")


def dauer_text(s: float) -> str:
    if s < 60:
        return f"{s:.1f} s".replace(".", ",")
    m, s = divmod(int(round(s)), 60)
    return f"{m} min {s:02d} s" if m < 60 else f"{m // 60} h {m % 60:02d} min"
