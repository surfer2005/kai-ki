"""Aktivität (0.1.27, Peter 2026-12-02: „früher hat man gesehen, wie viel Tokens verbraucht wurden … ein Fenster, wo zu sehen ist,
was läuft — so hat man ja gar keine Kontrolle mehr“): was gerade läuft (Aufträge aus KAI, Chat auf diesem Mac, Downloads) und was
erledigt ist — mit Dauer und Tokens. Die erledigten Einträge bleiben nach einem Neustart erhalten (`aktivitaet.jsonl`, die letzten
500). Reine Teile ohne Qt.
0.1.30 (Peter 02.12.: „wie viel Tokens benötigt werden, live sieht man nicht mehr — das war gut, um etwas zu lernen … oben Reiter
Erledigt, Token“): laufende Aufträge zählen ihre Tokens live (`zaehlen`), `token_uebersicht` fasst je Tag und je Art zusammen."""
import json
import threading
import time
from datetime import datetime
from pathlib import Path

from . import einstellungen

HOECHSTENS = 500
KONTEXT = 12288                      # Tokens je Frage (hinein + heraus), so startet die App llama-server (-c je Platz)
ART_NAME = {"chat": "Chat", "lesen": "Seite lesen", "sprechen": "Sprechen", "hoeren": "Mikrofon", "chat_mac": "Chat (Mac)",
            "vorlesen_mac": "Vorlesen"}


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

    def begonnen(self, schluessel: str, von: str, art: str, text: str = "", modell: str | None = None) -> None:
        with self._sperre:
            alt = self.laufend.get(schluessel) or {}      # Zählerstand kann vor „begonnen“ da sein (anderer Faden)
            self.laufend[schluessel] = {"von": von, "art": art, "text": text, "seit": alt.get("seit") or time.time(), "live": alt.get("live"),
                                        "modell": modell}

    def zaehlen(self, schluessel: str, live: dict) -> None:
        """Tokens eines laufenden Auftrags (aus dem Rechen-Faden): {ein, gelesen, aus, je_s}."""
        with self._sperre:
            e = self.laufend.setdefault(schluessel, {"von": "", "art": "", "text": "", "seit": time.time()})
            e["live"] = dict(live)

    def beendet(self, schluessel: str | None, e: dict) -> dict:
        """Erledigten Auftrag festhalten. e = {von, art, ok, dauer_s, tokens_ein, tokens_aus, fehler?, id?}."""
        eintrag = {"zeit": datetime.now().isoformat(timespec="seconds"), "von": e.get("von") or e.get("quelle") or "",
                   "art": e.get("art") or "lesen", "ok": bool(e.get("ok")), "dauer_s": round(float(e.get("dauer_s") or 0), 1),
                   "tokens_ein": int(e.get("tokens_ein") or 0), "tokens_aus": int(e.get("tokens_aus") or 0)}
        for k in ("id", "fehler", "gestoppt", "ton_s", "zeichen", "je_s", "modell", "zweck", "laden_s", "erster_ton_s", "stuecke"):
            if e.get(k) is not None and e.get(k) is not False and e.get(k) != "":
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

    def je_aufgabe(self, jetzt: datetime | None = None) -> dict:
        """Für Einstellungen → KAI (0.1.35): je Auftragsart aus KAI (lesen, chat, hoeren, sprechen) {heute, fehler (heute), zuletzt (ISO)} —
        Chat und Heimnetz auf diesem Mac zählen nicht mit (Art „chat_mac“, „vorlesen_mac“). Ab 0.1.37 Sprechaufträge zusätzlich je Zweck
        (`vorlesen`, `vertonen`); ältere Einträge ohne Zweck zählen als Vertonen (so hieß ein Auftrag ohne Zweck schon immer)."""
        tag = (jetzt or datetime.now()).date().isoformat()
        raus = {a: {"heute": 0, "fehler": 0, "zuletzt": None} for a in ("lesen", "chat", "hoeren", "sprechen", "vorlesen", "vertonen")}
        with self._sperre:
            eintraege = list(self.erledigt)
        for e in eintraege:                          # neueste zuerst
            if e.get("art") == "sprechen":
                self._zaehlen(raus[e.get("zweck") if e.get("zweck") in ("vorlesen", "vertonen") else "vertonen"], e, tag)
            r = raus.get(e.get("art"))
            if r is not None:
                self._zaehlen(r, e, tag)
        return raus

    @staticmethod
    def _zaehlen(r: dict, e: dict, tag: str) -> None:
        z = str(e.get("zeit", ""))
        if r["zuletzt"] is None:
            r["zuletzt"] = z
        if z.startswith(tag):
            r["heute"] += 1
            if not e.get("ok"):
                r["fehler"] += 1

    def heute(self, jetzt: datetime | None = None) -> dict:
        """Kennzahlen von heute: Aufträge, Tokens hinein/heraus, Rechenzeit (s)."""
        tag = (jetzt or datetime.now()).date().isoformat()
        h = [e for e in self.erledigt if str(e.get("zeit", "")).startswith(tag)]
        return {"anzahl": len(h), "tokens_ein": sum(e.get("tokens_ein", 0) for e in h),
                "tokens_aus": sum(e.get("tokens_aus", 0) for e in h), "sekunden": sum(e.get("dauer_s", 0) for e in h),
                "ton_s": sum(e.get("ton_s", 0) or 0 for e in h)}


def aufgabe_text(stand: dict, jetzt: datetime | None = None) -> str:
    """„heute 151 · zuletzt 10:45“ bzw. „heute 0 · zuletzt 04.12. 11:05“, dazu „· 2 Fehler“ (Ortszeit)."""
    teile = [f"heute {zahl(stand.get('heute') or 0)}"]
    z = stand.get("zuletzt")
    if z:
        try:
            d = datetime.fromisoformat(z)
            h = (jetzt or datetime.now()).date()
            teile.append(f"zuletzt {d:%H:%M}" if d.date() == h else f"zuletzt {d:%d.%m.} {d:%H:%M}")
        except ValueError:
            pass
    if stand.get("fehler"):
        teile.append(f"{stand['fehler']} {'Fehler' if stand['fehler'] != 1 else 'Fehler'}")
    return " · ".join(teile)


def live_text(live: dict | None) -> str:
    """„liest 1.024 von 3.412 Tokens“ bzw. „3.412 Tokens hinein · 87 heraus · 14,2 Tokens/s“ für „Läuft gerade“."""
    if not live:
        return ""
    ein, gelesen, aus = live.get("ein") or 0, live.get("gelesen") or 0, live.get("aus") or 0
    if not aus:
        if ein and gelesen < ein:
            return f"liest {zahl(gelesen)} von {zahl(ein)} Tokens"
        return f"{zahl(ein)} Tokens hinein" if ein else ""
    teile = [f"{zahl(ein)} Tokens hinein" if ein else "", f"{zahl(aus)} heraus"]
    if live.get("je_s"):
        teile.append(f"{live['je_s']:.1f} Tokens/s".replace(".", ","))
    return " · ".join(t for t in teile if t)


LANGSAM = 0.7                         # Tempo unter 70 % des Üblichen → gelb (0.1.31)
VERGLEICH = 20                        # üblich = Mittelwert (Median) der letzten 20 Aufträge gleicher Art und gleichen Modells


def _median(werte: list[float]) -> float | None:
    if not werte:
        return None
    w = sorted(werte); m = len(w) // 2
    return w[m] if len(w) % 2 else (w[m - 1] + w[m]) / 2


def ueblich_tempo(erledigt: list[dict], art: str, modell: str | None = None) -> float | None:
    """Übliches Schreibtempo (Tokens/s) der letzten Aufträge dieser Art — mit gleichem Modell, wenn es bekannt ist. Erst ab drei
    Messungen, sonst ist „üblich“ Zufall."""
    werte = [e["je_s"] for e in erledigt if e.get("ok") and e.get("je_s") and e.get("art") == art
             and (not modell or not e.get("modell") or e.get("modell") == modell)][:VERGLEICH]
    return _median(werte) if len(werte) >= 3 else None


def langsam(je_s, ueblich) -> bool:
    return bool(je_s and ueblich and je_s < LANGSAM * ueblich)


def tempo_markierungen(erledigt: list[dict]) -> dict[int, float]:
    """Erledigt-Liste (neueste zuerst) → {Index: übliches Tempo} für jeden Auftrag, der deutlich langsamer war als die vor ihm."""
    aus = {}
    for i, e in enumerate(erledigt):
        if e.get("ok") and e.get("je_s"):
            u = ueblich_tempo(erledigt[i + 1:], e.get("art"), e.get("modell"))
            if langsam(e["je_s"], u):
                aus[i] = u
    return aus


def _gruppe(liste: list[dict]) -> dict:
    n = len(liste); ein = sum(e.get("tokens_ein", 0) for e in liste); aus = sum(e.get("tokens_aus", 0) for e in liste)
    sek = sum(e.get("dauer_s", 0) for e in liste)
    tempi = [e["je_s"] for e in liste if e.get("je_s")]
    return {"anzahl": n, "ein": ein, "aus": aus, "sekunden": sek, "ein_schnitt": ein / n if n else 0, "aus_schnitt": aus / n if n else 0,
            "ein_max": max((e.get("tokens_ein", 0) for e in liste), default=0),
            "je_s": sum(tempi) / len(tempi) if tempi else (aus / sek if sek else 0)}


def token_uebersicht(erledigt: list[dict], tage: int = 14) -> dict:
    """Reiter „Tokens“: nur Aufträge mit Tokens (Sprechen/Hören rechnen ohne). je_tag = die letzten `tage` Tage mit Aufträgen
    (neueste zuerst), je_art = je Art und Herkunft, gesamt = über alles Gespeicherte (die letzten 500 Aufträge)."""
    mit = [e for e in erledigt if e.get("ok") and (e.get("tokens_ein") or e.get("tokens_aus"))]
    tage_map: dict[str, list] = {}
    for e in mit:
        tage_map.setdefault(str(e.get("zeit", ""))[:10], []).append(e)
    je_tag = [{"tag": t, **_gruppe(l)} for t, l in sorted(tage_map.items(), reverse=True)[:tage]]
    art_map: dict[tuple, list] = {}
    for e in mit:
        art_map.setdefault((e.get("art") or "", e.get("von") or ""), []).append(e)
    je_art = sorted(({"art": a, "von": v, **_gruppe(l)} for (a, v), l in art_map.items()), key=lambda x: -x["anzahl"])
    return {"je_tag": je_tag, "je_art": je_art, "gesamt": _gruppe(mit)}


def tag_text(iso_tag: str, heute: datetime | None = None) -> str:
    """„2026-12-02“ → „heute“, „gestern“ oder „Mo 30.11.“."""
    try:
        d = datetime.fromisoformat(iso_tag).date()
    except (TypeError, ValueError):
        return iso_tag
    h = (heute or datetime.now()).date()
    if d == h:
        return "heute"
    if (h - d).days == 1:
        return "gestern"
    return f"{['Mo', 'Di', 'Mi', 'Do', 'Fr', 'Sa', 'So'][d.weekday()]} {d:%d.%m.}"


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
