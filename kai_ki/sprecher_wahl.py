"""Vorlesen mit EINER festen Stimme (Peter 2026-12-05, Klick-Dummy „KAI KI · Aufräumen, Chat und Vorlesen“): Männerstimme · Qwen3-TTS
für alles — Vorlesen im Chat der App, im Chat im Heimnetz und jeder Sprechauftrag aus KAI (auch die Erklärvideos). Keine Auswahl
mehr; was ein Auftrag aus KAI an Sprecher/Stimme/Stimmprobe mitschickt, wird nicht benutzt und im Protokoll vermerkt.

Laden (Einstellungen → Vorlesen → „Stimme beim Start laden“):
- **an**: beim Start der App im Hintergrund laden, bleibt im Arbeitsspeicher — Vorlesen kommt sofort;
- **aus**: erst beim ersten Vorlesen laden und nach 15 Minuten ohne Vorlesen wieder freigeben (Dienst beenden).
Vorgabe nach Arbeitsspeicher: ab 24 GB an, darunter aus (umstellbar, gemerkt in `vorlesen_vorladen`).

Es gibt EIN Exemplar für die ganze App (app.py `sprecher_holen`); alle Wege (Chat, Heimnetz, KAI-Aufträge) laufen über dessen Sperre
(QwenSprecher.lock) — nacheinander, nie zwei Dienste. Chatterbox (sprecher.py) wird nicht mehr benutzt."""
import threading
import time

from .sprecher import SprecherFehler

FEST = {"sprecher": "qwen3", "eingebaut": "maennlich"}
STIMME_NAME = "Männerstimme · Qwen3-TTS"
FREIGABE_S = 15 * 60                     # aus: nach so langer Zeit ohne Vorlesen wird der Sprecher beendet
VORLADEN_AB_GB = 24                      # Vorgabe „beim Start laden“ ab so viel Arbeitsspeicher

# Rückwärts: ältere Prüfungen/Einstellungen kennen diese Namen noch (Einstellungen „sprecher_modell“/„sprecher_stimme“ wirken nicht mehr)
SPRECHER_MODELLE = {"qwen3": ("Qwen3-TTS", "feste Männerstimme")}
VORGABE_SPRECHER = "qwen3"
STIMMEN = {"maennlich": "Männerstimme"}
VORGABE_STIMME = "maennlich"


def vorladen_vorgabe(ram_gb: int | None) -> bool:
    """„Stimme beim Start laden“, solange nichts gewählt ist: ab 24 GB an (Mac mini), darunter aus (MacBook Air 16 GB)."""
    return bool(ram_gb) and ram_gb >= VORLADEN_AB_GB


def vorladen_an(cfg: dict, ram_gb: int | None) -> bool:
    """Gewählt (gemerkt) vor der Vorgabe nach Arbeitsspeicher."""
    v = cfg.get("vorlesen_vorladen")
    return bool(v) if isinstance(v, bool) else vorladen_vorgabe(ram_gb)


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


def fehlt() -> list[str]:
    """Was für die feste Stimme noch NICHT auf dem Mac liegt (geladen wird nur unter Einstellungen → Modelle). Ist die
    Männerstimme schon einmal erzeugt, braucht es das Entwurfsmodell (VoiceDesign) nicht mehr."""
    from . import modelle
    from .sprecher_qwen import STAND, STIMMEN as ABLAGE
    ids = ["qwen-klon"]
    if not (ABLAGE / f"eingebaut-{FEST['eingebaut']}-{STAND}.wav").exists():
        ids.append("qwen-entwurf")
    return [i for i in ids if not modelle.auf_dem_mac(i)]


def braucht() -> list[str]:
    """Modelle (modelle.py), die die feste Stimme braucht — für „Benutzt von“ in Einstellungen → Modelle."""
    from .sprecher_qwen import STAND, STIMMEN as ABLAGE
    if (ABLAGE / f"eingebaut-{FEST['eingebaut']}-{STAND}.wav").exists():
        return ["qwen-klon"]
    return ["qwen-klon", "qwen-entwurf"]


def fehlt_text(weg: list[str]) -> str:
    from . import modelle
    namen = " und ".join((modelle.eintrag(i) or {}).get("name", i) for i in weg)
    return f"{namen} liegt nicht auf diesem Mac — in KAI KI unter Einstellungen → „Modelle auf diesem Mac“ laden."


class SprecherWahl:
    """Die feste Stimme der App (Name bleibt aus Rückwärtsgründen). Gleiche Schnittstelle wie bisher: `sprechen(text, sprache, …)`,
    `stoppen()`. Dazu `vorladen()`, `frei_geben_wenn_ruhig()` und `zustand()` für Einstellungen → Vorlesen."""

    def __init__(self, cfg: dict, hoerer_holen=None, ram_gb: int | None = None, uhr=time.monotonic, melden=lambda t: None):
        self.cfg = cfg
        self.hoerer_holen = hoerer_holen
        self.ram = ram_gb
        self.uhr = uhr                           # in Prüfungen ersetzbar (Freigabe nach 15 Minuten)
        self.melden = melden                     # Meldung an die Aktivität (Laden, Freigabe, Fehler)
        self._qwen = None
        self._sperre = threading.Lock()          # schützt _aktiv, _laedt, _zuletzt
        self._aktiv = 0                          # wie viele gerade sprechen (oder warten)
        self._laedt = False
        self._fehler = ""
        self._zuletzt = self.uhr()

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

    def bereit(self) -> bool:
        return self._qwen is not None and self._qwen.bereit()

    def zustand(self) -> str:
        """'geladen' | 'laedt' | 'aus' | 'fehlt' (Modell nicht auf dem Mac) — für die Plakette in Einstellungen → Vorlesen."""
        if self._laedt:
            return "laedt"
        if self.bereit():
            return "geladen"
        try:
            if fehlt():
                return "fehlt"
        except Exception:  # noqa: BLE001 — nur Anzeige
            pass
        return "aus"

    def modell(self, _gewuenscht=None) -> str:
        return FEST["sprecher"]

    # ---------- Sprechen ----------
    def sprechen(self, text: str, sprache: str = "de", lebhaft=None, tempo=None, stimme: dict | None = None,
                 fortschritt=lambda t: None, modell=None, eingebaut=None) -> tuple[bytes, float]:
        """Text → WAV mit der festen Stimme. lebhaft/tempo (Chatterbox) sowie modell/eingebaut/stimme (Vorgaben aus KAI) werden nicht
        benutzt; eine Abweichung steht im Protokoll des Sprechers (sprecher-qwen.log) — der Arbeiter meldet sie zusätzlich der Aktivität."""
        hinweis = abweichung(modell, eingebaut, stimme)
        if hinweis:
            self._log(hinweis)
        weg = fehlt()
        if weg:
            raise SprecherFehler(fehlt_text(weg))
        with self._sperre:
            self._aktiv += 1
            neu = not self.bereit()
            if neu:
                self._laedt = True
        try:
            if neu:
                fortschritt("Stimme wird geladen …")
            wav = self.qwen.sprechen(text, sprache, eingebaut=FEST["eingebaut"], fortschritt=fortschritt)
            self._fehler = ""
            return wav
        except Exception as e:
            self._fehler = str(e)
            raise
        finally:
            with self._sperre:
                self._aktiv -= 1; self._laedt = False; self._zuletzt = self.uhr()

    def vorladen(self, fortschritt=lambda t: None) -> bool:
        """Im Hintergrund laden (Start der App mit „Stimme beim Start laden“ = an): Dienst starten und die Männerstimme einmal
        erzeugen, damit das erste Vorlesen sofort kommt. Fehlt ein Modell, wird nichts geladen (→ False)."""
        if fehlt():
            return False
        with self._sperre:
            if self._laedt:
                return True
            self._laedt = True
        try:
            q = self.qwen
            with q.lock:
                q.starten(fortschritt)
                q.eingebaute_stimme(FEST["eingebaut"], "de", fortschritt)
            self._fehler = ""
            return True
        except Exception as e:  # noqa: BLE001 — Anzeige in Einstellungen → Vorlesen
            self._fehler = str(e); self.melden(f"Stimme ließ sich nicht laden: {e}")
            return False
        finally:
            with self._sperre:
                self._laedt = False; self._zuletzt = self.uhr()

    def vorladen_im_hintergrund(self, fortschritt=lambda t: None) -> threading.Thread:
        t = threading.Thread(target=self.vorladen, args=(fortschritt,), name="stimme-laden", daemon=True)
        t.start()
        return t

    def frei_geben_wenn_ruhig(self) -> bool:
        """„Stimme beim Start laden“ aus: nach 15 Minuten ohne Vorlesen den Sprecher beenden (Arbeitsspeicher frei). Nie während
        gesprochen oder geladen wird. → True, wenn freigegeben."""
        if self.vorladen_an or not self.bereit():
            return False
        with self._sperre:
            if self._aktiv or self._laedt or self.uhr() - self._zuletzt < FREIGABE_S:
                return False
        q = self._qwen
        if not q.lock.acquire(blocking=False):        # spricht gerade (anderer Weg) → später
            return False
        try:
            q.stoppen()
        finally:
            q.lock.release()
        self.melden("Stimme nach 15 Minuten ohne Vorlesen freigegeben (Arbeitsspeicher frei) — lädt beim nächsten Vorlesen neu.")
        return True

    def fehler(self) -> str:
        return self._fehler

    def ablauf_endet(self) -> None:
        """Ein Ablauf (KAI-Verbindung) hält an: die Stimme gehört der App, nicht dem Ablauf — sie bleibt (bzw. wird nach 15 Minuten
        ohne Vorlesen freigegeben)."""

    def stoppen(self) -> None:
        """App beenden: Sprecher beenden."""
        if self._qwen is not None:
            self._qwen.stoppen()

    def _log(self, text: str) -> None:
        try:
            from .sprecher_qwen import LOG
            LOG.parent.mkdir(parents=True, exist_ok=True)
            with open(LOG, "a", encoding="utf-8") as f:
                f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {text}\n")
        except OSError:
            pass


__all__ = ["SprecherWahl", "SprecherFehler", "STIMME_NAME", "FEST", "abweichung", "fehlt", "braucht", "vorladen_an", "vorladen_vorgabe"]
