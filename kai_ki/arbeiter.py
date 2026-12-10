"""Der Arbeitsablauf: bei KAI melden, Auftrag holen, Seite vorbereiten, Modell fragen, Ergebnis zurück.
Vier Auftragsarten: „lesen“ (Seite → JSON, Bildmodell), „chat“ (Gespräch aus KAI, Antwort wird beim Schreiben
zurückgemeldet), „hoeren“ (Mikrofon → Text) und „sprechen“ (Text → Tonspur). Gesprochen wird ab 0.1.34 immer mit der festen Stimme
(Männerstimme · Qwen3-TTS, sprecher_wahl.py) — Sprecher/Stimme/Stimmprobe aus dem Auftrag werden nicht benutzt, das steht in der Aktivität.

Ab 0.1.35 (Klick-Dummy „KAI KI“ Version 8, Einstellungen → KAI → „Was dieser Mac für KAI macht“): je Aufgabe ein Schalter (gilt für
alle Verbindungen gemeinsam). Abgeholt werden nur die eingeschalteten Arten; sind alle aus, holt der Ablauf nichts mehr, meldet sich aber
weiter bei KAI (`hallo` mit `aufgaben` und `stimme_an`, damit KAI sagen kann, dass gerade kein KI-Gerät eine Aufgabe übernimmt).
Sprechaufträge tragen `zweck`: 'vorlesen' (KI-Chat) geht nur mit „Stimme geladen halten“ an — sonst sofort zurück „Die Stimme ist auf dem
KI-Gerät ausgeschaltet.“; 'vertonen' (Hörprobe, Erklärvideos; fehlt der Zweck, gilt er) läuft immer.

Ab 0.1.36: KAI liest Antworten SATZWEISE vor (je Antwort mehrere kleine Sprechaufträge, Vorlesen vor Vertonen). Beim Abholen schickt der
Ablauf `zwecke` mit (Vorlesen nur, wenn „Stimme geladen halten“ an ist) — so geht ein Vorlese-Stück nie an einen Mac, auf dem die Stimme
aus ist, solange ein anderer sie geladen hat. Nach einem Stück meldet er sich nur dann neu bei KAI, wenn er dazwischen „lädt“ gemeldet hat
(kein zusätzlicher Aufruf je Satz).

Ab 0.1.37: getrennte Schalter „Vorlesen“ und „Vertonen“ (`aufgaben.vorlesen`/`.vertonen`). Kommt trotzdem ein Auftrag mit einem
ausgeschalteten Zweck (älteres KAI ohne `zwecke`), geht sofort eine Meldung zurück. Je Sprechauftrag stehen Zweck und — falls die Stimme
erst geladen werden musste — die Ladezeit in der Aktivität.

Ab 0.1.40 (Peter 2026-12-09): Modell je Auftrag aus KAI. Chat- und Leseaufträge tragen `modell` (oberste Ebene, sonst `optionen_json`
bzw. `optionen` → `modell`): null/fehlt/„standard“ = Grundeinstellung der App (der Mac bedient Produktion UND Test — ein Testmodell
darf nie still echte Fragen beantworten, deshalb wird ggf. zurückgewechselt). Ein anderes Modell nur mit dem Schalter „Modell aus KAI
umschalten erlauben“ (Einstellungen → KAI, Vorgabe aus) und wenn es vollständig auf dem Mac liegt — sonst geht der Auftrag mit klarem
Fehler zurück, statt mit dem falschen Modell zu rechnen. Gewechselt wird erst, wenn kein anderer Auftrag mehr rechnet (Engine.benutzen).
Das Ergebnis trägt `modell` (id) und `rechenzeit_s`; das Lebenszeichen `modell`, `modelle` (vollständig + per Prüfsumme bestätigt) und
`umschalten`."""
import base64
import contextlib
import json
import threading
import time

from .einstellungen import MODELLE
from . import engine as engine_modul
from .engine import Engine, antwort_ergaenzen, chat_nachrichten
from .kai import Kai, KaiFehler
from .seite import texterkennung, zu_png
from .sprecher_wahl import AUS_TEXT_KAI, SprecherWahl, abweichung, zweck_von
from .hoerer import Hoerer


ARTEN = ("lesen", "sprechen", "chat", "hoeren")          # Reihenfolge wie in KAI (Auftragsarten)
ALLE_AN = {"aufgaben": {"lesen": True, "chat": True, "hoeren": True, "sprechen": True}, "stimme_an": True}


def arten_an(einstellung: dict) -> tuple:
    """Eingeschaltete Auftragsarten (Einstellungen → KAI) in der Reihenfolge von KAI."""
    a = (einstellung or {}).get("aufgaben") or {}
    return tuple(x for x in ARTEN if a.get(x, True))


def zwecke_an(einstellung: dict) -> tuple:
    """Welche Sprechaufträge dieser Mac abholt: Vertonen immer (lädt die Stimme selbst), Vorlesen nur mit „Stimme geladen halten“ an."""
    e = einstellung or {}
    a = e.get("aufgaben") or {}
    raus = []
    if a.get("vorlesen", True) and e.get("stimme_an", True):
        raus.append("vorlesen")
    if a.get("vertonen", True):
        raus.append("vertonen")
    return tuple(raus)


NICHT_ERLAUBT = "Umschalten nicht erlaubt: auf diesem Mac ist „Modell aus KAI umschalten erlauben“ aus (Einstellungen → KAI)."


def gewuenschtes_modell(a: dict) -> str | None:
    """Modell, das KAI für diesen Auftrag will: `modell` auf oberster Ebene, sonst in `optionen_json` (Text oder Objekt) bzw. `optionen`.
    None = Grundeinstellung der App (auch bei „standard“)."""
    w = (a or {}).get("modell")
    if not w:
        for feld in ("optionen_json", "optionen"):
            o = (a or {}).get(feld)
            if isinstance(o, str):
                try:
                    o = json.loads(o)
                except ValueError:
                    o = None
            if isinstance(o, dict) and o.get("modell"):
                w = o["modell"]
                break
    if not w or str(w).strip().lower() == "standard":
        return None
    return str(w).strip()


def modell_entscheiden(wunsch: str | None, standard: str, erlaubt: bool, vorhanden) -> tuple[str | None, str | None]:
    """→ (Modell, mit dem gerechnet wird; Fehler). Ohne Wunsch bzw. Wunsch = Grundeinstellung: immer die Grundeinstellung (zurück-
    wechseln ist immer erlaubt). Sonst nur mit Schalter und wenn das Modell auf dem Mac liegt (`vorhanden(id)`)."""
    if wunsch is None or wunsch == standard:
        return standard, None
    if not erlaubt:
        return None, NICHT_ERLAUBT
    if wunsch not in MODELLE:
        return None, f"Modell {wunsch} ist dieser App unbekannt (KAI KI zu alt?)."
    if not vorhanden(wunsch):
        return None, f"Modell {MODELLE[wunsch]['name']} ({wunsch}) nicht auf diesem Mac — unter Einstellungen → Modelle laden."
    return wunsch, None


def aufgabe_mit_texterkennung(aufgabe: str, ocr_text: str) -> str:
    if not ocr_text:
        return aufgabe
    return aufgabe + "\n\nTexterkennung dieser Seite (auf dem Gerät, kann Lesefehler enthalten, nur als Hilfe):\n" + ocr_text[:8000]


class Arbeiter(threading.Thread):
    """Läuft im Hintergrund, solange die App offen ist. `melden(text)` und `erledigt(eintrag)` gehen an die Oberfläche."""

    def __init__(self, kai: Kai, engine: Engine, melden=print, erledigt=lambda e: None, status=lambda s: None, sprecher=None, hoerer=None,
                 quelle: str = "", begonnen=lambda e: None, zaehlen=lambda schluessel, live: None, einstellung=None):
        super().__init__(daemon=True)
        self.kai, self.engine = kai, engine
        # () → {aufgaben: {lesen, chat, hoeren, sprechen}, stimme_an} — die Schalter der App, jedes Mal frisch gelesen (0.1.35)
        self.einstellung = einstellung or (lambda: ALLE_AN)
        self._zustand_kai = "bereit"          # zuletzt an KAI gemeldeter Zustand (für hallo_jetzt nach dem Umschalten)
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

    def zusatz(self) -> dict:
        """Lebenszeichen-Zusatz: die Schalter der App + (0.1.40) laufendes Modell, bestätigte Modelle, Umschalten erlaubt."""
        z = dict(self.einstellung() or {})
        z.setdefault("umschalten", False)
        if self.engine is not None:
            z["modell"] = self.engine.modell_key
            try:
                z["modelle"] = engine_modul.bestaetigte_modelle()
            except Exception:  # noqa: BLE001 — nie das Lebenszeichen gefährden
                z["modelle"] = []
        return z

    def modell_fuer(self, a: dict) -> tuple[str | None, str | None]:
        """Mit welchem Modell rechnet dieser Auftrag? → (id, Fehler)."""
        standard = getattr(self.engine, "standard_key", None) or self.engine.modell_key
        erlaubt = bool((self.einstellung() or {}).get("umschalten"))
        return modell_entscheiden(gewuenschtes_modell(a), standard, erlaubt, engine_modul.auf_dem_mac)

    def _mit_modell(self, key: str):
        """Engine.benutzen, falls die Engine es kann (Attrappen in Tests: ohne Wechsel)."""
        benutzen = getattr(self.engine, "benutzen", None)
        if benutzen is None:
            return contextlib.nullcontext(0.0)

        def fortschritt(text, prozent=None):
            self.status(text)
        return benutzen(key, fortschritt)

    def melden_kai(self, zustand: str, fortschritt: str | None = None, prozent: int | None = None) -> None:
        """Zustand an KAI (Gerätezeile) samt den Schaltern der App; ohne Verbindung still weiter — das Laden hängt nicht an KAI."""
        self._zustand_kai = zustand
        try:
            self.kai.hallo(MODELLE[self.engine.modell_key]["name"], zustand, fortschritt, prozent, zusatz=self.zusatz())
        except Exception:  # noqa: BLE001
            pass

    def hallo_jetzt(self) -> None:
        """Nach dem Umschalten eines Schalters sofort an KAI melden (nicht erst nach 30 s) — aus der Oberfläche im Hintergrund gerufen."""
        if not self.halt.is_set():
            self.melden_kai(self._zustand_kai)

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
        letztes_hallo, war = 0.0, None
        while not self.halt.is_set():
            try:
                arten = arten_an(self.einstellung())
                zustand = "bereit" if arten else "ruht"       # alle Aufgaben aus: nichts abholen, aber weiter melden
                if time.time() - letztes_hallo > 30 or zustand != war:   # liefert auch, wie viele Aufträge in KAI warten (Aktivität)
                    self._zustand_kai = zustand
                    self.kai.hallo(MODELLE[self.engine.modell_key]["name"], zustand, zusatz=self.zusatz())
                    letztes_hallo, war = time.time(), zustand
                self.status(zustand)
                if not arten:
                    self.halt.wait(2)
                    continue
                e = self.einstellung()
                a = self.kai.auftrag(arten=arten, zwecke=zwecke_an(e) if "sprechen" in arten else None)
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
                if "chat" not in arten_an(self.einstellung()):        # „KI-Chat beantworten“ aus → Helfer ruht
                    self.halt.wait(2)
                    continue
                a = kai.auftrag(arten=("chat",))
                if a and a.get("art") == "chat" and not self.halt.is_set():
                    self.chatten(a, kai)
            except KaiFehler:
                self.halt.wait(15)
            except Exception as e:  # noqa: BLE001
                self.melden(f"Unerwarteter Fehler (Chat): {e}"); self.halt.wait(15)

    def sprechen(self, a: dict) -> None:
        """Text → Tonspur. Zweck 'vorlesen' (KI-Chat) nur mit „Stimme geladen halten“ an — sonst sofort die Meldung an KAI, nichts wird
        geladen; 'vertonen' (Hörprobe, Erklärvideos) läuft immer und lädt die Stimme bei Bedarf (der Stand geht an KAI)."""
        zweck = zweck_von(a.get("zweck"))
        self.begonnen({"id": a["id"], "art": "sprechen", "text": (a.get("text") or "")[:80]})
        beginn, letzt, gemeldet = time.time(), [0.0], [False]
        e = self.einstellung()
        if (e.get("aufgaben") or {}).get(zweck, True) is False:      # Schalter dieses Zwecks aus (älteres KAI schickt ihn trotzdem)
            text = f"{'Vorlesen' if zweck == 'vorlesen' else 'Vertonen'} ist auf diesem KI-Gerät ausgeschaltet."
            self.kai.ergebnis(a["id"], fehler=text, dauer_ms=0)
            self.erledigt({"id": a["id"], "dauer_s": 0, "ok": False, "fehler": text, "art": "sprechen", "zweck": zweck})
            return
        if zweck == "vorlesen" and not e.get("stimme_an", True):
            self.kai.ergebnis(a["id"], fehler=AUS_TEXT_KAI, dauer_ms=0)
            self.erledigt({"id": a["id"], "dauer_s": 0, "ok": False, "fehler": AUS_TEXT_KAI, "art": "sprechen", "zweck": zweck})
            return
        self.status("spricht")

        def fortschritt(text: str) -> None:
            self.status(text)
            if time.time() - letzt[0] > 15:
                letzt[0] = time.time(); gemeldet[0] = True; self.melden_kai("laedt", text)
        try:
            # Feste Stimme (Peter 2026-12-05): was KAI an Sprecher/Stimme/Stimmprobe mitschickt (z. B. für die Erklärvideos), wird nicht
            # benutzt — vermerkt in der Aktivität und im Protokoll des Sprechers
            hinweis = abweichung(a.get("sprecher"), a.get("stimme_art"), a.get("stimme"))
            if hinweis:
                self.melden(f"Sprechauftrag {a['id']}: {hinweis}")
            messung: dict = {}
            wav, sekunden = self.sprecher.sprechen(a.get("text") or "", a.get("sprache") or "de", a.get("lebhaft"), a.get("tempo"),
                                                   a.get("stimme"), fortschritt=fortschritt, modell=a.get("sprecher"), eingebaut=a.get("stimme_art"),
                                                   zweck=zweck, messung=messung)
            dauer = int((time.time() - beginn) * 1000)
            self.kai.ergebnis(a["id"], text=f"{sekunden:.1f} s Ton", dauer_ms=dauer, ton=base64.b64encode(wav).decode("ascii"))
            self.erledigt({"id": a["id"], "dauer_s": dauer / 1000, "ok": True, "tokens": 0, "art": "sprechen", "ton_s": sekunden,
                           "zweck": zweck, "laden_s": messung.get("laden_s")})
        except KaiFehler:
            raise
        except Exception as e:  # noqa: BLE001 — Fehler an KAI melden, dort steht er bei der Hörprobe
            self.kai.ergebnis(a["id"], fehler=str(e)[:500], dauer_ms=int((time.time() - beginn) * 1000))
            self.erledigt({"id": a["id"], "dauer_s": time.time() - beginn, "ok": False, "fehler": str(e), "art": "sprechen", "zweck": zweck})
        finally:
            if gemeldet[0]:                      # nur wenn „lädt“ an KAI ging — sonst kein zusätzlicher Aufruf je vorgelesenem Satz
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
        beginn, letzt, weiter, stand = time.time(), [0.0], [True], {}
        ziel, fehler = self.modell_fuer(a)
        self.begonnen({"id": a["id"], "art": "chat", "text": frage[:80], "modell": ziel or self.engine.modell_key})
        if fehler:                                # 0.1.40: lieber gar nicht als mit dem falschen Modell
            kai.ergebnis(a["id"], fehler=fehler, dauer_ms=0, modell=self.engine.modell_key)
            self.erledigt({"id": a["id"], "dauer_s": 0, "ok": False, "fehler": fehler, "art": "chat", "modell": ziel})
            return

        def zaehler(live: dict) -> None:
            stand.update(live); self.zaehlen(a["id"], live)

        def beim_schreiben(text: str) -> bool:
            if time.time() - letzt[0] > 0.7:
                letzt[0] = time.time(); weiter[0] = kai.zwischenstand(a["id"], text)
            return weiter[0]
        try:
            ocr = texterkennung if a.get("ocr") else (lambda png: "")
            nachrichten = chat_nachrichten(a.get("nachrichten") or [], bild=lambda s: zu_png(s["data"], s.get("mime", "image/jpeg")), ocr=ocr)
            with self._mit_modell(ziel) as wechsel_s:
                t0 = time.time()
                text, ein, aus = self.engine.chat(nachrichten, int(a.get("max_tokens") or 1500), float(a.get("temperatur") or 0.3), beim_schreiben,
                                                  zaehler=zaehler)
                rechen = round(time.time() - t0, 1)
            dauer = int((time.time() - beginn) * 1000)
            if weiter[0]:
                kai.ergebnis(a["id"], text=text, dauer_ms=dauer, tokens_ein=ein, tokens_aus=aus, modell=ziel, rechenzeit_s=rechen,
                             wechsel_s=round(wechsel_s, 1) if wechsel_s else None)
            self.erledigt({"id": a["id"], "dauer_s": dauer / 1000, "ok": True, "tokens": ein + aus, "tokens_ein": ein, "tokens_aus": aus,
                           "art": "chat", "gestoppt": not weiter[0], "je_s": stand.get("je_s"), "modell": ziel})
        except KaiFehler:
            raise
        except Exception as e:  # noqa: BLE001 — Fehler an KAI melden, dort steht er im Chat
            kai.ergebnis(a["id"], fehler=str(e)[:500], dauer_ms=int((time.time() - beginn) * 1000), modell=ziel)
            self.erledigt({"id": a["id"], "dauer_s": time.time() - beginn, "ok": False, "fehler": str(e), "art": "chat", "modell": ziel})

    def bearbeiten(self, a: dict) -> None:
        self.status("arbeitet")
        beginn, stand = time.time(), {}
        ziel, fehler = self.modell_fuer(a)
        self.begonnen({"id": a["id"], "art": "lesen", "text": "Seite lesen", "modell": ziel or self.engine.modell_key})
        if fehler:
            self.kai.ergebnis(a["id"], fehler=fehler, dauer_ms=0, modell=self.engine.modell_key)
            self.erledigt({"id": a["id"], "dauer_s": 0, "ok": False, "fehler": fehler, "art": "lesen", "modell": ziel})
            return

        def zaehler(live: dict) -> None:
            stand.update(live); self.zaehlen(a["id"], live)
        try:
            seiten = a.get("seiten") or []
            if not seiten:
                raise ValueError("Auftrag ohne Seite")
            png = zu_png(seiten[0]["data"], seiten[0].get("mime", "image/jpeg"))
            ocr = texterkennung(png) if a.get("ocr") else ""
            with self._mit_modell(ziel) as wechsel_s:
                t0 = time.time()
                text, ein, aus = self.engine.fragen(png, aufgabe_mit_texterkennung(a["aufgabe"], ocr), int(a.get("max_tokens") or 3000),
                                                    zaehler=zaehler)
                rechen = round(time.time() - t0, 1)
            text = antwort_ergaenzen(text, ocr)
            dauer = int((time.time() - beginn) * 1000)
            self.kai.ergebnis(a["id"], text=text, dauer_ms=dauer, tokens_ein=ein, tokens_aus=aus, modell=ziel, rechenzeit_s=rechen,
                              wechsel_s=round(wechsel_s, 1) if wechsel_s else None)
            self.erledigt({"id": a["id"], "dauer_s": dauer / 1000, "ok": True, "tokens": ein + aus, "tokens_ein": ein, "tokens_aus": aus, "art": "lesen",
                           "je_s": stand.get("je_s"), "modell": ziel})
        except KaiFehler:
            raise
        except Exception as e:  # noqa: BLE001 — Fehler an KAI melden, dort steht er beim Lieferschein
            self.kai.ergebnis(a["id"], fehler=str(e)[:500], dauer_ms=int((time.time() - beginn) * 1000), modell=ziel)
            self.erledigt({"id": a["id"], "dauer_s": time.time() - beginn, "ok": False, "fehler": str(e), "art": "lesen", "modell": ziel})
