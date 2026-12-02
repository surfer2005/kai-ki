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


def _hf_da(ordner: Path, repo: str) -> bool:
    """Liegt das Modell schon im Hugging-Face-Zwischenspeicher des Sprechers?"""
    d = ordner / "hub" / ("models--" + repo.replace("/", "--"))
    return d.exists() and any(d.rglob("*.safetensors"))


def ladehinweis(e: dict) -> str:
    """Was das erste Vorlesen mit dieser Stimme noch tun muss — leer, wenn alles auf diesem Mac liegt.
    Qwen3-TTS: Grundmodell 4,5 GB (Hugging Face), für eine eingebaute Stimme einmal das Entwurfsmodell (weitere 4,5 GB)."""
    if e["sprecher"] == "qwen3":
        from .sprecher_qwen import EINGEBAUT, MARKE, MODELL_ENTWURF, MODELL_KLON, QWEN, STAND, STIMMEN
        gb = 0.0 if MARKE.exists() and _hf_da(QWEN / "hf", MODELL_KLON) else 4.5
        if not e.get("probe") and e.get("eingebaut") in EINGEBAUT and not (STIMMEN / f"eingebaut-{e['eingebaut']}-{STAND}.wav").exists():
            if not _hf_da(QWEN / "hf", MODELL_ENTWURF):
                gb += 4.5
            elif not gb:
                return "wird beim ersten Vorlesen einmal erzeugt"
        return f"lädt beim ersten Vorlesen gut {gb:g} GB".replace(".", ",") if gb else ""
    from .sprecher import MARKE, SPRECHER
    hf = SPRECHER / "hf"
    return "" if MARKE.exists() and hf.exists() and any(hf.iterdir()) else "lädt beim ersten Vorlesen das Sprechmodell"


def chat_stimme_name(e: dict, hinweis: str | None = None) -> str:
    """Anzeige in der Auswahl: „Frauenstimme · Qwen3-TTS“, mit Hinweis, solange etwas zu laden ist."""
    name = f"{e['name']} · {SPRECHER_MODELLE[e['sprecher']][0]}"
    if hinweis is None:
        hinweis = ladehinweis(e)
    return f"{name} — {hinweis}" if hinweis else name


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
