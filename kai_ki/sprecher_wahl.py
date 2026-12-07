"""Vorlesen mit EINER festen Stimme (Peter 2026-12-05, Klick-Dummy „KAI KI · Aufräumen, Chat und Vorlesen“): Männerstimme · Qwen3-TTS
für alles — Vorlesen im Chat der App, im Chat im Heimnetz und jeder Sprechauftrag aus KAI (auch die Erklärvideos). Keine Auswahl
mehr; was ein Auftrag aus KAI an Sprecher/Stimme/Stimmprobe mitschickt, wird nicht benutzt und im Protokoll vermerkt.

Ab 0.1.35 (Klick-Dummy Version 8, Einstellungen → Allgemein → „Stimme geladen halten“, gemerkt in `vorlesen_vorladen`):
- **an**: sofort (und bei jedem Start der App) im Hintergrund laden, bleibt im Arbeitsspeicher — Vorlesen kommt sofort;
- **aus** (Vorgabe auf einem neuen Mac — die Vorgabe nach Arbeitsspeicher ist entfallen): Speicher sofort frei (spricht sie gerade,
  gleich danach). **Vorlesen von Antworten** (Zweck „vorlesen“: Chat, Heimnetz, KI-Chat in KAI) geht dann NICHT — sofort eine Meldung
  statt einer Wartezeit (Variante B, Peter: „sonst haben wir wieder Wartezeiten … dann funktioniert das System nicht“).
- **Vertonen** (Zweck „vertonen“: Hörprobe und Erklärvideos aus KAI) läuft IMMER: die Stimme wird bei Bedarf geladen (dort wartet nur
  das Werkzeug im Hintergrund) und — ist der Schalter aus — 15 Minuten nach dem letzten Vertonungsauftrag wieder frei.

Ab 0.1.36 (Peter 2026-12-07): Vorlesen darf eine SCHNELLERE Variante nehmen — „Qwen3-TTS schnell (Vorlesen)“ (Qwen3-TTS 0.6B,
8 bit; geladen wie jedes Modell NUR unter Einstellungen → Allgemein → „Modelle auf diesem Mac“). Sie bildet denselben Referenzsatz der
Männerstimme nach → möglichst gleicher Klang. Liegt sie nicht auf dem Mac, liest Vorlesen wie bisher mit Qwen3-TTS (1.7B). Vertonen bleibt
unverändert beim großen Modell. „Stimme geladen halten“ gilt dann für das Vorlesemodell; das Vertonungsmodell lädt sich nur bei Bedarf und
ist 15 Minuten (Mac mit höchstens 16 GB: 5 Minuten) nach dem letzten Vertonungsauftrag wieder frei — so liegen auf einem kleinen Mac nie
Antwortmodell, Hörer, Vorlese- UND Vertonungsmodell dauerhaft gleichzeitig im Arbeitsspeicher.

Es gibt EIN Exemplar für die ganze App (app.py `sprecher_holen`); alle Wege (Chat, Heimnetz, KAI-Aufträge) laufen über die Sperre des
jeweiligen Sprechers (QwenSprecher.lock) — je Modell nacheinander. Chatterbox wird nicht mehr benutzt (umgebung.py entfernt ihn)."""
import threading
import time

from .umgebung import SprecherFehler

FEST = {"sprecher": "qwen3", "eingebaut": "maennlich"}
STIMME_NAME = "Männerstimme · Qwen3-TTS"
SCHNELL_NAME = "Qwen3-TTS schnell (Vorlesen)"
FREIGABE_S = 15 * 60                     # aus: so lange nach dem letzten Vertonungsauftrag wird der Sprecher beendet
FREIGABE_KLEIN_S = 5 * 60                # Mac mit höchstens 16 GB und eigenem Vorlesemodell: Vertonungsmodell früher frei
ZWECKE = ("vorlesen", "vertonen")
AUS_TEXT = "Die Stimme ist ausgeschaltet (Einstellungen → Allgemein)."
AUS_TEXT_KAI = "Die Stimme ist auf dem KI-Gerät ausgeschaltet."

# Rückwärts: ältere Prüfungen/Einstellungen kennen diese Namen noch (Einstellungen „sprecher_modell“/„sprecher_stimme“ wirken nicht mehr)
SPRECHER_MODELLE = {"qwen3": ("Qwen3-TTS", "feste Männerstimme")}
VORGABE_SPRECHER = "qwen3"
STIMMEN = {"maennlich": "Männerstimme"}
VORGABE_STIMME = "maennlich"


def zweck_von(wert) -> str:
    """Zweck eines Sprechauftrags: 'vorlesen' (Antwort vorlesen) oder 'vertonen' (Hörprobe, Erklärvideos) — fehlt er, 'vertonen'."""
    return wert if wert in ZWECKE else "vertonen"


def vorladen_vorgabe(_ram_gb: int | None = None) -> bool:
    """„Stimme geladen halten“, solange nichts gewählt ist: aus — auch auf dem Mac mini wird sie ausdrücklich eingeschaltet (0.1.35)."""
    return False


def vorladen_an(cfg: dict, _ram_gb: int | None = None) -> bool:
    """„Stimme geladen halten“: gewählt (gemerkt) — sonst aus."""
    v = cfg.get("vorlesen_vorladen")
    return bool(v) if isinstance(v, bool) else vorladen_vorgabe()


def abweichung(modell=None, eingebaut=None, stimme: dict | None = None) -> str:
    """Was ein Sprechauftrag aus KAI anders vorgibt als die feste Stimme — Text fürs Protokoll, leer = nichts."""
    teile = []
    if modell and modell != FEST["sprecher"]:
        teile.append(f"Sprecher „{modell}“")
    if eingebaut and eingebaut != FEST["eingebaut"]:
        teile.append(f"Stimme „{eingebaut}“")
    if stimme and stimme.get("data"):
        teile.append("Stimmprobe")
    if not teile:
        return ""
    return " und ".join(teile) + f" aus dem Auftrag nicht benutzt — es spricht immer die feste Stimme ({STIMME_NAME})."


def schnell_da() -> bool:
    """Liegt die schnelle Vorlese-Variante auf dem Mac (Einstellungen → Allgemein → Modelle)?"""
    try:
        from . import modelle
        return modelle.auf_dem_mac("qwen-schnell")
    except Exception:  # noqa: BLE001 — ohne Antwort gilt: nicht da (Vorlesen dann mit dem großen Modell)
        return False


def _referenz_da() -> bool:
    from .sprecher_qwen import STAND, STIMMEN as ABLAGE
    return (ABLAGE / f"eingebaut-{FEST['eingebaut']}-{STAND}.wav").exists()


def fehlt(zweck: str = "vertonen") -> list[str]:
    """Was für die feste Stimme (zu diesem Zweck) noch NICHT auf dem Mac liegt (geladen wird nur unter Einstellungen → Modelle).
    Vorlesen nimmt die schnelle Variante, wenn sie da ist, sonst das große Modell; Vertonen immer das große. Ist die Männerstimme schon
    einmal erzeugt, braucht es das Entwurfsmodell (VoiceDesign) nicht mehr."""
    from . import modelle
    ids = ["qwen-schnell"] if zweck == "vorlesen" and schnell_da() else ["qwen-klon"]
    if not _referenz_da():
        ids.append("qwen-entwurf")
    return [i for i in ids if not modelle.auf_dem_mac(i)]


def braucht() -> list[str]:
    """Modelle (modelle.py), die die feste Stimme zwingend braucht — für „Benutzt von“ in Einstellungen → Modelle (die schnelle Variante
    ist freiwillig und darf jederzeit entfernt werden: dann liest wieder das große Modell vor)."""
    if _referenz_da():
        return ["qwen-klon"]
    return ["qwen-klon", "qwen-entwurf"]


def fehlt_text(weg: list[str]) -> str:
    from . import modelle
    namen = " und ".join((modelle.eintrag(i) or {}).get("name", i) for i in weg)
    return f"{namen} liegt nicht auf diesem Mac — in KAI KI unter Einstellungen → „Modelle auf diesem Mac“ laden."


class SprecherWahl:
    """Die feste Stimme der App (Name bleibt aus Rückwärtsgründen). Gleiche Schnittstelle wie bisher: `sprechen(text, sprache, …)`,
    `stoppen()`. Dazu `vorladen()`, `frei_geben_wenn_ruhig()`, `modelle_geaendert()` und `zustand()` für Einstellungen → Allgemein.
    Zwei Sprecher (ab 0.1.36): `qwen` = großes Modell (Vertonen; Vorlesen, solange die schnelle Variante fehlt) und `schnell` = Vorlesen."""

    def __init__(self, cfg: dict, hoerer_holen=None, ram_gb: int | None = None, uhr=time.monotonic, melden=lambda t: None):
        self.cfg = cfg
        self.hoerer_holen = hoerer_holen
        self.ram = ram_gb
        self.uhr = uhr                           # in Prüfungen ersetzbar (Freigabe nach 15 Minuten)
        self.melden = melden                     # Meldung an die Aktivität (Laden, Freigabe, Fehler)
        self._qwen = None                        # großes Modell (Vertonen)
        self._schnell = None                     # schnelle Variante (Vorlesen)
        self._sperre = threading.Lock()          # schützt _aktiv, _laedt, _zuletzt*
        self._aktiv = 0                          # wie viele gerade sprechen (oder warten)
        self._laedt = False
        self._fehler = ""
        self._zuletzt = self.uhr()
        self._zuletzt_gross = self.uhr()         # letzter Satz des großen Modells (Freigabe, wenn es nicht fürs Vorlesen gehalten wird)
        self._zuletzt_vertonen = float("-inf")   # letzter Vertonungsauftrag (aus: 15 Minuten danach frei)

    # ---------- Einstellung ----------
    @property
    def vorladen_an(self) -> bool:
        return vorladen_an(self.cfg, self.ram)

    @property
    def qwen(self):
        if self._qwen is None:
            from .sprecher_qwen import QwenSprecher
            self._qwen = QwenSprecher(self.hoerer_holen)
        return self._qwen

    @property
    def schnell(self):
        if self._schnell is None:
            from .sprecher_qwen import MODELL_SCHNELL, QwenSprecher
            self._schnell = QwenSprecher(self.hoerer_holen, modell=MODELL_SCHNELL, name=SCHNELL_NAME)
        return self._schnell

    def vorlese_sprecher(self):
        """Wer vorliest: die schnelle Variante, wenn sie auf dem Mac liegt — sonst das große Modell (heutige Stimme)."""
        return self.schnell if schnell_da() else self.qwen

    def vorlese_name(self) -> str:
        return SCHNELL_NAME if schnell_da() else "Qwen3-TTS"

    @property
    def freigabe_s(self) -> int:
        """Wie lange das große Modell nach dem letzten Vertonungsauftrag bleibt: 15 Minuten; auf einem Mac mit höchstens 16 GB, auf dem
        die schnelle Variante vorliest, 5 Minuten (die Sätze eines Erklärvideos kommen dicht hintereinander, das reicht)."""
        return FREIGABE_KLEIN_S if (self.ram and self.ram <= 16 and schnell_da()) else FREIGABE_S

    @staticmethod
    def _bereit(sp) -> bool:
        return sp is not None and sp.bereit()

    def bereit(self) -> bool:
        """Ist die Stimme zum Vorlesen geladen?"""
        sp = self._schnell if schnell_da() else self._qwen
        return self._bereit(sp)

    def zustand(self) -> str:
        """'geladen' (Vorlesemodell geladen) | 'laedt' | 'vertonung' (nur das große Modell für die Vertonung geladen) | 'aus' |
        'fehlt' (Modell nicht auf dem Mac) — für die Plakette unter Einstellungen → Allgemein."""
        if self._laedt:
            return "laedt"
        if self.bereit():
            return "geladen"
        if self._bereit(self._qwen):
            return "vertonung"
        try:
            if fehlt("vorlesen"):
                return "fehlt"
        except Exception:  # noqa: BLE001 — nur Anzeige
            pass
        return "aus"

    def modell(self, _gewuenscht=None) -> str:
        return FEST["sprecher"]

    # ---------- Sprechen ----------
    def sprechen(self, text: str, sprache: str = "de", lebhaft=None, tempo=None, stimme: dict | None = None,
                 fortschritt=lambda t: None, modell=None, eingebaut=None, zweck: str = "vertonen") -> tuple[bytes, float]:
        """Text → WAV mit der festen Stimme. `zweck` = 'vorlesen' (Antwort vorlesen: nur mit „Stimme geladen halten“ an — sonst sofort
        SprecherFehler(AUS_TEXT), es wird nichts geladen; spricht mit der schnellen Variante, wenn sie da ist) oder 'vertonen' (läuft immer,
        lädt bei Bedarf, immer das große Modell). lebhaft/tempo (Chatterbox) sowie modell/eingebaut/stimme (Vorgaben aus KAI) werden nicht
        benutzt; eine Abweichung steht im Protokoll des Sprechers."""
        zweck = zweck_von(zweck)
        if zweck == "vorlesen" and not self.vorladen_an:
            raise SprecherFehler(AUS_TEXT)
        hinweis = abweichung(modell, eingebaut, stimme)
        if hinweis:
            self._log(hinweis)
        weg = fehlt(zweck)
        if weg:
            raise SprecherFehler(fehlt_text(weg))
        sp = self.vorlese_sprecher() if zweck == "vorlesen" else self.qwen
        with self._sperre:
            self._aktiv += 1
            neu = not sp.bereit()
            if neu:
                self._laedt = True
        try:
            if neu:
                fortschritt("Stimme wird geladen …")
            wav = sp.sprechen(text, sprache, eingebaut=FEST["eingebaut"], fortschritt=fortschritt)
            self._fehler = ""
            return wav
        except Exception as e:
            self._fehler = str(e)
            raise
        finally:
            with self._sperre:
                self._aktiv -= 1; self._laedt = False; self._zuletzt = self.uhr()
                if sp is self._qwen:
                    self._zuletzt_gross = self._zuletzt
                if zweck == "vertonen":
                    self._zuletzt_vertonen = self._zuletzt
            self._frei_wenn_aus()                 # inzwischen ausgeschaltet (z. B. während eine Antwort vorgelesen wurde) → gleich frei

    def vorladen(self, fortschritt=lambda t: None) -> bool:
        """Im Hintergrund laden („Stimme geladen halten“ = an: beim Einschalten, bei jedem Start der App und nachdem die schnelle Variante
        geladen wurde): Dienst des Vorlesemodells starten und die Männerstimme einmal erzeugen, damit das erste Vorlesen sofort kommt.
        Fehlt ein Modell, wird nichts geladen (→ False)."""
        if fehlt("vorlesen"):
            return False
        with self._sperre:
            if self._laedt:
                return True
            self._laedt = True
        try:
            q = self.vorlese_sprecher()
            with q.lock:
                q.starten(fortschritt)
                q.eingebaute_stimme(FEST["eingebaut"], "de", fortschritt)
            self._fehler = ""
            return True
        except Exception as e:  # noqa: BLE001 — Anzeige unter Einstellungen → Allgemein
            self._fehler = str(e); self.melden(f"Stimme ließ sich nicht laden: {e}")
            return False
        finally:
            with self._sperre:
                self._laedt = False; self._zuletzt = self.uhr()

    def vorladen_im_hintergrund(self, fortschritt=lambda t: None) -> threading.Thread:
        t = threading.Thread(target=self.vorladen, args=(fortschritt,), name="stimme-laden", daemon=True)
        t.start()
        return t

    def modelle_geaendert(self) -> None:
        """Die schnelle Variante wurde geladen oder entfernt (Einstellungen → Modelle): eine entfernte beenden; ist „Stimme geladen
        halten“ an, das jetzt gültige Vorlesemodell laden. Das große Modell wird dann — wenn es nur noch vertont — wie üblich frei."""
        if not schnell_da() and self._bereit(self._schnell):
            self._stoppen_wenn_frei(self._schnell)
        if self.vorladen_an and not self.bereit():
            self.vorladen_im_hintergrund()

    def _gross_gehalten(self) -> bool:
        """Bleibt das große Modell geladen? Nur, wenn es das Vorlesemodell ist (keine schnelle Variante) und „Stimme geladen halten“ an."""
        return self.vorladen_an and not schnell_da()

    def frei_geben_wenn_ruhig(self) -> bool:
        """Jede Minute: das große Modell beenden, wenn es nicht fürs Vorlesen gehalten wird und seit 15 (kleiner Mac: 5) Minuten nichts
        mehr gesprochen hat (Arbeitsspeicher frei); ein nicht mehr gebrauchtes Vorlesemodell ebenso. Nie während gesprochen oder geladen
        wird. → True, wenn etwas freigegeben wurde."""
        frei = False
        if self._bereit(self._qwen) and not self._gross_gehalten():
            with self._sperre:
                ruhig = not self._aktiv and not self._laedt and self.uhr() - self._zuletzt_gross >= self.freigabe_s
            if ruhig and self._stoppen_wenn_frei(self._qwen):
                frei = True
                self.melden(f"Stimme (Vertonung) nach {self.freigabe_s // 60} Minuten ohne Auftrag freigegeben (Arbeitsspeicher frei).")
        if self._bereit(self._schnell) and (not self.vorladen_an or not schnell_da()):
            with self._sperre:
                ruhig = not self._aktiv and not self._laedt
            if ruhig and self._stoppen_wenn_frei(self._schnell):
                frei = True
        return frei

    def ausschalten(self) -> bool:
        """Schalter „Stimme geladen halten“ auf aus: Vorlesemodell sofort frei — es sei denn, es spricht gerade (dann gleich danach). Das
        große Modell bleibt, wenn in den letzten 15 Minuten vertont wurde (frei 15 Minuten nach dem letzten Auftrag). → True = frei."""
        return self._frei_wenn_aus(melden=True)

    def _frei_wenn_aus(self, melden: bool = False) -> bool:
        if self.vorladen_an:
            return False
        frei = False
        with self._sperre:
            ruhig = not self._aktiv and not self._laedt
            vertont = self.uhr() - self._zuletzt_vertonen < self.freigabe_s
        if ruhig and self._bereit(self._schnell) and self._stoppen_wenn_frei(self._schnell):
            frei = True
        if ruhig and not vertont and self._bereit(self._qwen) and self._stoppen_wenn_frei(self._qwen):
            frei = True
        if frei and melden:
            self.melden("Stimme ausgeschaltet — Arbeitsspeicher frei.")
        return frei

    @staticmethod
    def _stoppen_wenn_frei(q) -> bool:
        if q is None or not q.lock.acquire(blocking=False):        # spricht gerade (anderer Weg) → später
            return False
        try:
            q.stoppen()
        finally:
            q.lock.release()
        return True

    def fehler(self) -> str:
        return self._fehler

    def ablauf_endet(self) -> None:
        """Ein Ablauf (KAI-Verbindung) hält an: die Stimme gehört der App, nicht dem Ablauf — sie bleibt (bzw. wird nach 15 Minuten
        ohne Vorlesen freigegeben)."""

    def im_speicher(self) -> list[tuple[str, str, object]]:
        """Laufende Sprecher für die Aktivität: (Name, Rolle, Prozess)."""
        raus = []
        if self._qwen is not None:
            raus.append(("Qwen3-TTS", "Vertonen" + ("" if schnell_da() else " / Vorlesen") + " (feste Stimme)", getattr(self._qwen, "proc", None)))
        if self._schnell is not None:
            raus.append((SCHNELL_NAME, "Vorlesen (feste Stimme)", getattr(self._schnell, "proc", None)))
        return raus

    def stoppen(self) -> None:
        """App beenden: Sprecher beenden."""
        for q in (self._qwen, self._schnell):
            if q is not None:
                q.stoppen()

    def _log(self, text: str) -> None:
        try:
            from .sprecher_qwen import LOG
            LOG.parent.mkdir(parents=True, exist_ok=True)
            with open(LOG, "a", encoding="utf-8") as f:
                f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {text}\n")
        except OSError:
            pass


__all__ = ["SprecherWahl", "SprecherFehler", "STIMME_NAME", "FEST", "AUS_TEXT", "AUS_TEXT_KAI", "abweichung", "fehlt", "braucht", "vorladen_an",
           "vorladen_vorgabe", "zweck_von", "schnell_da", "SCHNELL_NAME"]
