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
