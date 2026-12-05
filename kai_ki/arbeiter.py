"""Der Arbeitsablauf: bei KAI melden, Auftrag holen, Seite vorbereiten, Modell fragen, Ergebnis zurück.
Vier Auftragsarten: „lesen“ (Seite → JSON, Bildmodell), „chat“ (Gespräch aus KAI, Antwort wird beim Schreiben
zurückgemeldet), „hoeren“ (Mikrofon → Text) und „sprechen“ (Text → Tonspur). Gesprochen wird ab 0.1.34 immer mit der festen Stimme
(Männerstimme · Qwen3-TTS, sprecher_wahl.py) — Sprecher/Stimme/Stimmprobe aus dem Auftrag werden nicht benutzt, das steht in der Aktivität."""
import base64
import threading
import time

from .einstellungen import MODELLE
from .engine import Engine, antwort_ergaenzen, chat_nachrichten
from .kai import Kai, KaiFehler
from .seite import texterkennung, zu_png
from .sprecher_wahl import SprecherWahl, abweichung
from .hoerer import Hoerer


def aufgabe_mit_texterkennung(aufgabe: str, ocr_text: str) -> str:
    if not ocr_text:
        return aufgabe
    return aufgabe + "\n\nTexterkennung dieser Seite (auf dem Gerät, kann Lesefehler enthalten, nur als Hilfe):\n" + ocr_text[:8000]


class Arbeiter(threading.Thread):
    """Läuft im Hintergrund, solange die App offen ist. `melden(text)` und `erledigt(eintrag)` gehen an die Oberfläche."""

    def __init__(self, kai: Kai, engine: Engine, melden=print, erledigt=lambda e: None, status=lambda s: None, sprecher=None, hoerer=None,
                 quelle: str = "", begonnen=lambda e: None, zaehlen=lambda schluessel, live: None):
        super().__init__(daemon=True)
        self.kai, self.engine = kai, engine
        self.halt = threading.Event()
        # Nach „Anhalten“/Modellwechsel läuft dieser Ablauf noch kurz weiter — seine Meldungen dürfen die Oberfläche des
        # neuen Ablaufs nicht mehr verändern (ein später „Fehler“ setzte sonst die Knöpfe zurück, obwohl alles lief)
        lebt = lambda f: (lambda *a, **k: None if self.halt.is_set() else f(*a, **k))  # noqa: E731
        self.quelle = quelle                  # „Test“ / „Produktion“ — mehrere Verbindungen teilen Modell, Sprecher und Hörer
        self.melden, self.status = lebt(melden), lebt(status)
        self.erledigt = lebt(lambda e: erledigt({**e, "quelle": quelle}))
        # Aktivität (0.1.27): was gerade läuft — {id, art, text, quelle}; beendet wird über erledigt
        self.begonnen = lebt(lambda e: begonnen({**e, "quelle": quelle}))
        # Tokens live (0.1.30): Schlüssel wie in der Aktivität „<quelle>:<id>“, live = {ein, gelesen, aus, je_s}
        self.zaehlen = lebt(lambda i, live: zaehlen(f"{quelle}:{i}", live))
        self.sprecher = sprecher or SprecherWahl({})
        self.hoerer = hoerer or Hoerer()

    def melden_kai(self, zustand: str, fortschritt: str | None = None, prozent: int | None = None) -> None:
        """Zustand an KAI (Gerätezeile); ohne Verbindung still weiter — das Laden hängt nicht an KAI."""
        try:
            self.kai.hallo(MODELLE[self.engine.modell_key]["name"], zustand, fortschritt, prozent)
        except Exception:  # noqa: BLE001
            pass

    def run(self) -> None:
        letzt = [0.0]

        def fortschritt(text: str, prozent: int) -> None:
            self.status(text)                                  # in der App sofort
            if time.time() - letzt[0] > 15:                    # an KAI alle 15 s
                letzt[0] = time.time(); self.melden_kai("laedt", text, prozent)
        try:
            self.status("startet"); self.melden_kai("laedt", "Rechenprogramm und Modell werden vorbereitet …", 0)
            self.engine.starten(fortschritt=fortschritt)
        except Exception as e:  # noqa: BLE001 — Fehler sichtbar machen, nicht abstürzen
            self.status("fehler"); self.melden(f"Modell konnte nicht starten: {e}")
            self.melden_kai("fehler", f"Modell konnte nicht starten: {e}"[:300])
            return
        # Weitere Chat-Fragen gleichzeitig (Peter 2026-11-28): je zusätzlichem Platz des Modells ein Helfer, der NUR Chat abholt —
        # Lesen, Sprechen und Hören bleiben hier im Hauptablauf, nacheinander (Sprecher und Hörer gibt es nur einmal).
        for i in range(max(0, getattr(self.engine, "plaetze", 1) - 1)):
            threading.Thread(target=self._chat_helfer, name=f"chat-{i + 1}", daemon=True).start()
        letztes_hallo = 0.0
        while not self.halt.is_set():
            try:
                if time.time() - letztes_hallo > 30:      # liefert auch, wie viele Aufträge in KAI warten (Aktivität)
                    self.kai.hallo(MODELLE[self.engine.modell_key]["name"], "bereit"); letztes_hallo = time.time()
                self.status("bereit")
                a = self.kai.auftrag()
                if a:
                    {"sprechen": self.sprechen, "chat": self.chatten, "hoeren": self.hoeren}.get(a.get("art"), self.bearbeiten)(a)
            except KaiFehler as e:
                self.status("getrennt"); self.melden(str(e)); self.halt.wait(15)
            except Exception as e:  # noqa: BLE001
                self.melden(f"Unerwarteter Fehler: {e}"); self.halt.wait(15)

    def _chat_helfer(self) -> None:
        """Holt nur Chat-Aufträge und beantwortet sie — parallel zum Hauptablauf. Eigene Verbindung zu KAI (die Sitzung des
        Hauptablaufs wartet oft 20 s auf den nächsten Auftrag)."""
        kai = Kai(self.kai.adresse, self.kai.token)
        while not self.halt.is_set():
            try:
                a = kai.auftrag(arten=("chat",))
                if a and a.get("art") == "chat" and not self.halt.is_set():
                    self.chatten(a, kai)
            except KaiFehler:
                self.halt.wait(15)
            except Exception as e:  # noqa: BLE001
                self.melden(f"Unerwarteter Fehler (Chat): {e}"); self.halt.wait(15)

    def sprechen(self, a: dict) -> None:
        """Text → Tonspur. Beim ersten Mal wird der Sprecher eingerichtet (einige Minuten) — der Stand geht an KAI."""
        self.status("spricht")
        self.begonnen({"id": a["id"], "art": "sprechen", "text": (a.get("text") or "")[:80]})
        beginn, letzt = time.time(), [0.0]

        def fortschritt(text: str) -> None:
            self.status(text)
            if time.time() - letzt[0] > 15:
                letzt[0] = time.time(); self.melden_kai("laedt", text)
        try:
            # Feste Stimme (Peter 2026-12-05): was KAI an Sprecher/Stimme/Stimmprobe mitschickt (z. B. für die Erklärvideos), wird nicht
            # benutzt — vermerkt in der Aktivität und im Protokoll des Sprechers
            hinweis = abweichung(a.get("sprecher"), a.get("stimme_art"), a.get("stimme"))
            if hinweis:
                self.melden(f"Sprechauftrag {a['id']}: {hinweis}")
            wav, sekunden = self.sprecher.sprechen(a.get("text") or "", a.get("sprache") or "de", a.get("lebhaft"), a.get("tempo"),
                                                   a.get("stimme"), fortschritt=fortschritt, modell=a.get("sprecher"), eingebaut=a.get("stimme_art"))
            dauer = int((time.time() - beginn) * 1000)
            self.kai.ergebnis(a["id"], text=f"{sekunden:.1f} s Ton", dauer_ms=dauer, ton=base64.b64encode(wav).decode("ascii"))
            self.erledigt({"id": a["id"], "dauer_s": dauer / 1000, "ok": True, "tokens": 0, "art": "sprechen", "ton_s": sekunden})
        except KaiFehler:
            raise
        except Exception as e:  # noqa: BLE001 — Fehler an KAI melden, dort steht er bei der Hörprobe
            self.kai.ergebnis(a["id"], fehler=str(e)[:500], dauer_ms=int((time.time() - beginn) * 1000))
            self.erledigt({"id": a["id"], "dauer_s": time.time() - beginn, "ok": False, "fehler": str(e), "art": "sprechen"})
        finally:
            self.melden_kai("bereit")

    def stoppen(self) -> None:
        """Ablauf anhalten. Die feste Stimme gehört der App (Laden beim Start bzw. Freigabe nach 15 Min.) und bleibt."""
        self.halt.set(); getattr(self.sprecher, "ablauf_endet", self.sprecher.stoppen)(); self.hoerer.stoppen()

    def hoeren(self, a: dict) -> None:
        """Mikrofon im KI-Chat: Aufnahme (WAV) → Text. Beim ersten Mal wird Whisper eingerichtet — der Stand geht an KAI."""
        self.status("hoert")
        self.begonnen({"id": a["id"], "art": "hoeren", "text": "Sprache erkennen"})
        beginn, letzt = time.time(), [0.0]

        def fortschritt(text: str) -> None:
            self.status(text)
            if time.time() - letzt[0] > 3:
                letzt[0] = time.time(); self.kai.zwischenstand(a["id"], text)
        try:
            text = self.hoerer.hoeren(base64.b64decode(a.get("ton") or ""), a.get("sprache") or "de", fortschritt=fortschritt)
            dauer = int((time.time() - beginn) * 1000)
            self.kai.ergebnis(a["id"], text=text, dauer_ms=dauer)
            self.erledigt({"id": a["id"], "dauer_s": dauer / 1000, "ok": True, "art": "hoeren", "zeichen": len(text)})
        except KaiFehler:
            raise
        except Exception as e:  # noqa: BLE001 — Fehler an KAI melden, dort steht er am Mikrofon
            self.kai.ergebnis(a["id"], fehler=str(e)[:500], dauer_ms=int((time.time() - beginn) * 1000))
            self.erledigt({"id": a["id"], "dauer_s": time.time() - beginn, "ok": False, "fehler": str(e), "art": "hoeren"})

    def chatten(self, a: dict, kai: Kai | None = None) -> None:
        """Gespräch aus KAI: Antwort schreiben, den Zwischenstand alle 0,7 s melden (in KAI erscheint sie beim Schreiben).
        `kai` = Verbindung des Helfers, der den Auftrag geholt hat (sonst die des Hauptablaufs)."""
        kai = kai or self.kai
        self.status("chattet")
        frage = next((str(m.get("content") or "") for m in reversed(a.get("nachrichten") or []) if m.get("role") == "user"), "")
        self.begonnen({"id": a["id"], "art": "chat", "text": frage[:80], "modell": self.engine.modell_key})
        beginn, letzt, weiter, stand = time.time(), [0.0], [True], {}

        def zaehler(live: dict) -> None:
            stand.update(live); self.zaehlen(a["id"], live)

        def beim_schreiben(text: str) -> bool:
            if time.time() - letzt[0] > 0.7:
                letzt[0] = time.time(); weiter[0] = kai.zwischenstand(a["id"], text)
            return weiter[0]
        try:
            ocr = texterkennung if a.get("ocr") else (lambda png: "")
            nachrichten = chat_nachrichten(a.get("nachrichten") or [], bild=lambda s: zu_png(s["data"], s.get("mime", "image/jpeg")), ocr=ocr)
            text, ein, aus = self.engine.chat(nachrichten, int(a.get("max_tokens") or 1500), float(a.get("temperatur") or 0.3), beim_schreiben,
                                              zaehler=zaehler)
            dauer = int((time.time() - beginn) * 1000)
            if weiter[0]:
                kai.ergebnis(a["id"], text=text, dauer_ms=dauer, tokens_ein=ein, tokens_aus=aus)
            self.erledigt({"id": a["id"], "dauer_s": dauer / 1000, "ok": True, "tokens": ein + aus, "tokens_ein": ein, "tokens_aus": aus,
                           "art": "chat", "gestoppt": not weiter[0], "je_s": stand.get("je_s"), "modell": self.engine.modell_key})
        except KaiFehler:
            raise
        except Exception as e:  # noqa: BLE001 — Fehler an KAI melden, dort steht er im Chat
            kai.ergebnis(a["id"], fehler=str(e)[:500], dauer_ms=int((time.time() - beginn) * 1000))
            self.erledigt({"id": a["id"], "dauer_s": time.time() - beginn, "ok": False, "fehler": str(e), "art": "chat"})

    def bearbeiten(self, a: dict) -> None:
        self.status("arbeitet")
        self.begonnen({"id": a["id"], "art": "lesen", "text": "Seite lesen", "modell": self.engine.modell_key})
        beginn, stand = time.time(), {}

        def zaehler(live: dict) -> None:
            stand.update(live); self.zaehlen(a["id"], live)
        try:
            seiten = a.get("seiten") or []
            if not seiten:
                raise ValueError("Auftrag ohne Seite")
            png = zu_png(seiten[0]["data"], seiten[0].get("mime", "image/jpeg"))
            ocr = texterkennung(png) if a.get("ocr") else ""
            text, ein, aus = self.engine.fragen(png, aufgabe_mit_texterkennung(a["aufgabe"], ocr), int(a.get("max_tokens") or 3000), zaehler=zaehler)
            text = antwort_ergaenzen(text, ocr)
            dauer = int((time.time() - beginn) * 1000)
            self.kai.ergebnis(a["id"], text=text, dauer_ms=dauer, tokens_ein=ein, tokens_aus=aus)
            self.erledigt({"id": a["id"], "dauer_s": dauer / 1000, "ok": True, "tokens": ein + aus, "tokens_ein": ein, "tokens_aus": aus, "art": "lesen",
                           "je_s": stand.get("je_s"), "modell": self.engine.modell_key})
        except KaiFehler:
            raise
        except Exception as e:  # noqa: BLE001 — Fehler an KAI melden, dort steht er beim Lieferschein
            self.kai.ergebnis(a["id"], fehler=str(e)[:500], dauer_ms=int((time.time() - beginn) * 1000))
            self.erledigt({"id": a["id"], "dauer_s": time.time() - beginn, "ok": False, "fehler": str(e), "art": "lesen"})
