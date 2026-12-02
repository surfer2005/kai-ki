"""Welcher Sprecher spricht? (Peter 2026-12-02: Qwen3-TTS als zweiter Sprecher neben Chatterbox.) EINE Stelle für die Wahl:
ein Sprechauftrag aus KAI kann den Sprecher vorgeben (`sprecher`), sonst gilt die Einstellung der App (Reiter „Gerät“ →
„Sprechen“). Beide Sprecher gibt es nur einmal auf dem Mac; der gerade nicht gebrauchte bleibt aus (spart Arbeitsspeicher)."""
import base64
from pathlib import Path

from .sprecher import Sprecher, SprecherFehler, stimme_vorbereiten

SPRECHER_MODELLE = {
    "chatterbox": ("Chatterbox", "bewährt, eigene Stimmprobe"),
    "qwen3": ("Qwen3-TTS", "neu, natürlicher Klang (Probe)"),
}
VORGABE_SPRECHER = "chatterbox"
STIMMEN = {"maennlich": "Männerstimme", "weiblich": "Frauenstimme"}
VORGABE_STIMME = "maennlich"

# Stimmen für „Vorlesen“ im Chat der App (Peter 2026-12-02: „können wir die nicht unten anbieten zum Auswählen für den
# normalen Chat … der andere ist ja in den Grundeinstellungen eingestellt, wo unser Service drüber läuft“). Der Chat hat seine
# EIGENE Wahl unten; die Karte „Gerät → Sprechen“ bleibt die Grundeinstellung für Sprechaufträge aus KAI.
CHAT_STIMMEN = [
    {"key": "qwen3:weiblich", "name": "Frauenstimme", "sprecher": "qwen3", "eingebaut": "weiblich"},
    {"key": "qwen3:maennlich", "name": "Männerstimme", "sprecher": "qwen3", "eingebaut": "maennlich"},
    {"key": "chatterbox", "name": "Chatterbox-Stimme", "sprecher": "chatterbox"},
    {"key": "qwen3:probe", "name": "Eigene Stimmprobe", "sprecher": "qwen3", "probe": True},
    {"key": "chatterbox:probe", "name": "Eigene Stimmprobe", "sprecher": "chatterbox", "probe": True},
]


def chat_stimme(key) -> dict:
    """Eintrag zur gespeicherten Chat-Stimme; Unbekanntes → erster Eintrag."""
    return next((e for e in CHAT_STIMMEN if e["key"] == key), CHAT_STIMMEN[0])


def chat_stimme_vorgabe(cfg: dict) -> str:
    """Noch nichts gewählt: wie bisher — eigene Stimmprobe (falls hinterlegt) bzw. die Grundeinstellung der Karte „Sprechen“."""
    if cfg.get("chat_stimme_wahl") in {e["key"] for e in CHAT_STIMMEN}:
        return cfg["chat_stimme_wahl"]
    m = modell_waehlen(None, cfg.get("sprecher_modell"))
    if cfg.get("chat_stimme"):
        return f"{m}:probe"
    return "chatterbox" if m == "chatterbox" else f"qwen3:{stimme_waehlen(None, cfg.get('sprecher_stimme'))}"


def braucht(e: dict) -> list[str]:
    """Welche Modelle (modelle.py) diese Stimme auf dem Mac braucht."""
    if e["sprecher"] == "chatterbox":
        return ["chatterbox"]
    return ["qwen-klon"] if e.get("probe") else ["qwen-klon", "qwen-entwurf"]


def stimme_da(e: dict) -> bool:
    """Liegt alles für diese Stimme auf dem Mac? (Peter 2026-12-02: die Auswahl zeigt nur Geladenes.) Eine eingebaute Stimme, die
    schon einmal erzeugt wurde, braucht das Entwurfsmodell nicht mehr."""
    from . import modelle
    ids = braucht(e)
    if "qwen-entwurf" in ids:
        from .sprecher_qwen import STAND, STIMMEN
        if (STIMMEN / f"eingebaut-{e['eingebaut']}-{STAND}.wav").exists():
            ids = [i for i in ids if i != "qwen-entwurf"]
    return all(modelle.auf_dem_mac(i) for i in ids)


def chat_stimme_name(e: dict) -> str:
    """Anzeige in der Auswahl: „Frauenstimme · Qwen3-TTS“."""
    modell = SPRECHER_MODELLE[e["sprecher"]][0]
    return e["name"] if modell in e["name"] else f"{e['name']} · {modell}"


def fehlt(modell: str, mit_probe: bool, eingebaut: str | None) -> list[str]:
    """Was für diesen Sprechauftrag noch NICHT auf dem Mac liegt (0.1.27: geladen wird nur unter Einstellungen → Modelle — ein
    Auftrag, z. B. zum Vertonen der Erklärvideos, löst keinen stillen Download von mehreren GB mehr aus)."""
    e = {"sprecher": modell, "probe": mit_probe, "eingebaut": eingebaut or VORGABE_STIMME}
    if modell == "qwen3" and not mit_probe:
        from .sprecher_qwen import STAND, STIMMEN
        if (STIMMEN / f"eingebaut-{e['eingebaut']}-{STAND}.wav").exists():
            e["probe"] = True                 # schon erzeugte eingebaute Stimme braucht das Entwurfsmodell nicht mehr
    from . import modelle
    return [i for i in braucht(e) if not modelle.auf_dem_mac(i)]


def modell_waehlen(gewuenscht, einstellung) -> str:
    """Vorgabe aus dem Auftrag vor der Einstellung; Unbekanntes → Chatterbox."""
    for m in (gewuenscht, einstellung):
        if m in SPRECHER_MODELLE:
            return m
    return VORGABE_SPRECHER


def stimme_waehlen(gewuenscht, einstellung) -> str:
    """Eingebaute Stimme (nur Qwen3-TTS ohne Stimmprobe): „weiblich“/„maennlich“ aus dem Auftrag, sonst die Einstellung."""
    for s in (gewuenscht, einstellung):
        if s in STIMMEN:
            return s
    return VORGABE_STIMME


class SprecherWahl:
    """Gleiche Schnittstelle wie Sprecher (sprechen/stoppen) — wählt je Auftrag Chatterbox oder Qwen3-TTS."""

    def __init__(self, cfg: dict, hoerer_holen=None):
        self.cfg = cfg
        self.hoerer_holen = hoerer_holen
        self.chatterbox = Sprecher()
        self._qwen = None

    @property
    def qwen(self):
        if self._qwen is None:
            from .sprecher_qwen import QwenSprecher
            self._qwen = QwenSprecher(self.hoerer_holen)
        return self._qwen

    def modell(self, gewuenscht=None) -> str:
        return modell_waehlen(gewuenscht, self.cfg.get("sprecher_modell"))

    def sprechen(self, text: str, sprache: str = "de", lebhaft=None, tempo=None, stimme: dict | None = None,
                 fortschritt=lambda t: None, modell=None, eingebaut=None) -> tuple[bytes, float]:
        m = self.modell(modell)
        mit_probe = bool(stimme and stimme.get("data"))
        weg = fehlt(m, mit_probe, stimme_waehlen(eingebaut, self.cfg.get("sprecher_stimme")))
        if weg:
            from . import modelle
            namen = " und ".join((modelle.eintrag(i) or {}).get("name", i) for i in weg)
            raise SprecherFehler(f"{namen} liegt nicht auf diesem Mac — in KAI KI unter Einstellungen → „Modelle auf diesem Mac“ laden.")
        if m == "chatterbox":
            if self._qwen is not None and self._qwen.bereit():
                self._qwen.stoppen()                    # Arbeitsspeicher frei für den anderen Sprecher
            return self.chatterbox.sprechen(text, sprache, lebhaft, tempo, stimme, fortschritt=fortschritt)
        if self.chatterbox.bereit():
            self.chatterbox.stoppen()
        probe = None
        try:
            if stimme and stimme.get("data"):
                roh = base64.b64decode(stimme["data"])
                from .sprecher_qwen import pruefsumme
                probe = stimme_vorbereiten(roh, stimme.get("mime", "audio/wav"))
                schluessel = pruefsumme(roh)
            else:
                schluessel = None
            return self.qwen.sprechen(text, sprache, stimme_pfad=probe, stimme_schluessel=schluessel,
                                      eingebaut=stimme_waehlen(eingebaut, self.cfg.get("sprecher_stimme")), fortschritt=fortschritt)
        finally:
            if probe:
                Path(probe).unlink(missing_ok=True)

    def stoppen(self) -> None:
        self.chatterbox.stoppen()
        if self._qwen is not None:
            self._qwen.stoppen()


__all__ = ["SprecherWahl", "SprecherFehler", "SPRECHER_MODELLE", "STIMMEN", "modell_waehlen", "stimme_waehlen"]
