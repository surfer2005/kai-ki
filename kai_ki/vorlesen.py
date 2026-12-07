"""Vorlesen Satz für Satz (0.1.37, Peter 2026-12-07: „dass die Texte sozusagen zeilenweise vorgelesen werden … überall, also im Chat,
auf der Webseite sowie auch letztendlich beim Kai selber“). Reine Teile ohne Qt, damit sie auf jedem Rechner prüfbar sind.

- `vorlese_stuecke()` = 1:1 `vorleseStuecke()` aus KAI (server/src/ki-geraet.js): das ERSTE Stück ist nur der erste Satz (höchstens
  140 Zeichen, sonst am Komma gekürzt) — so kommt der erste Ton nach wenigen Sekunden statt nach der ganzen Antwort; danach Stücke bis
  etwa 280 Zeichen an Satzgrenzen (überlange Sätze am Komma). Nichts geht verloren, die Reihenfolge bleibt.
- `satzweise()` = mit Überlappung: der nächste Satz wird berechnet, während der vorige spielt. Anhalten bricht ab und verwirft, was noch
  nicht gesprochen ist. Gemessen wird für die Aktivität: Laden (falls die Stimme erst geladen werden musste), Zeit bis zum ersten Ton,
  Gesamtdauer.

Genutzt vom Chat der App (chatfenster.py) und vom Chat im Heimnetz (heimnetz.py, dort holt der Browser Stück für Stück). Aufträge aus
KAI kommen schon satzweise vom Server (je Stück ein Sprechauftrag)."""
import queue
import re
import threading
import time


def _teilen(s: str, hoechstens: int) -> list[str]:
    """Überlangen Satz am letzten Komma vor der Grenze teilen (sonst am letzten Leerzeichen) — wie `teilen` in KAI."""
    raus = []
    while len(s) > hoechstens:
        k = s.rfind(", ", 0, hoechstens + 2)          # JS lastIndexOf(', ', max): Treffer beginnt spätestens bei max
        if k > 40:
            k += 1
        else:
            k = s.rfind(" ", 0, hoechstens + 1)
            if k < 20:
                k = hoechstens
        raus.append(s[:k].strip()); s = s[k:].strip()
    if s:
        raus.append(s)
    return raus


def vorlese_stuecke(text: str, erste: int = 140, laenge: int = 280) -> list[str]:
    """Vorlese-Text in Stücke für das satzweise Vorlesen — gleiche Regel wie in KAI (`vorleseStuecke`)."""
    t = re.sub(r"\s+", " ", str(text or "")).strip()
    if not t:
        return []
    saetze = [s.strip() for s in re.split(r"(?<=[.!?…:])\s+", t) if s.strip()]
    erstes = _teilen(saetze[0], erste)
    stuecke = [erstes[0]]
    rest = [x for s in erstes[1:] + saetze[1:] for x in _teilen(s, laenge)]
    akt = ""
    for s in rest:
        if akt and len(akt) + 1 + len(s) > laenge:
            stuecke.append(akt); akt = s
        else:
            akt = f"{akt} {s}" if akt else s
    if akt:
        stuecke.append(akt)
    return stuecke


def zeit_text(s) -> str:
    """„3,1 s“ für die Aktivität."""
    return f"{float(s or 0):.1f} s".replace(".", ",")


def satzweise(stuecke: list[str], erzeugen, abspielen, abgebrochen=lambda: False, uhr=time.monotonic) -> dict:
    """Stücke nacheinander vorlesen, mit Überlappung: ein Hintergrund-Faden erzeugt Stück für Stück (`erzeugen(text, messung)` → WAV;
    `messung` ist ein dict, in das der Sprecher `laden_s` schreibt), dieser Faden spielt ab (`abspielen(wav)`, kehrt nach dem Ende
    zurück). Höchstens zwei Stücke liegen fertig bereit. `abgebrochen()` → True: nichts mehr erzeugen, nichts mehr abspielen.

    → {ok, gestoppt, fehler, stuecke, gesprochen, laden_s, erster_ton_s, dauer_s}"""
    beginn = uhr()
    fertig: queue.Queue = queue.Queue(maxsize=2)
    stand = {"laden_s": 0.0, "fehler": "", "erster_ton_s": None, "gesprochen": 0}
    ENDE = object()

    def erzeuger():
        try:
            for text in stuecke:
                if abgebrochen():
                    break
                messung: dict = {}
                wav = erzeugen(text, messung)
                stand["laden_s"] += float(messung.get("laden_s") or 0)
                while not abgebrochen():
                    try:
                        fertig.put(wav, timeout=0.1); break
                    except queue.Full:
                        continue
        except Exception as e:  # noqa: BLE001 — Fehler an den Abspieler weiterreichen
            stand["fehler"] = str(e) or e.__class__.__name__
        finally:
            while True:
                try:
                    fertig.put(ENDE, timeout=0.1); break
                except queue.Full:
                    if abgebrochen():
                        try:
                            fertig.get_nowait()
                        except queue.Empty:
                            pass

    threading.Thread(target=erzeuger, name="vorlesen-erzeugen", daemon=True).start()
    while True:
        try:
            wav = fertig.get(timeout=0.1)
        except queue.Empty:
            continue
        if wav is ENDE:
            break
        if abgebrochen():
            continue                                  # verwerfen, bis der Erzeuger fertig ist
        if stand["erster_ton_s"] is None:
            stand["erster_ton_s"] = uhr() - beginn
        abspielen(wav)
        stand["gesprochen"] += 1
    gestoppt = abgebrochen()
    return {"ok": not stand["fehler"], "gestoppt": gestoppt, "fehler": stand["fehler"], "stuecke": len(stuecke),
            "gesprochen": stand["gesprochen"], "laden_s": round(stand["laden_s"], 1),
            "erster_ton_s": None if stand["erster_ton_s"] is None else round(stand["erster_ton_s"], 1), "dauer_s": round(uhr() - beginn, 1)}


__all__ = ["vorlese_stuecke", "satzweise", "zeit_text"]
