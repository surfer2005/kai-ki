"""Laden im Hintergrund (0.1.27, Peter 2026-12-02: „Warum machen wir das nicht alles im Hintergrund?“): eine Warteschlange, ein
Modell nach dem anderen, Stand je Modell für Einstellungen → Modelle und die Aktivität. KAI-Dienst und Chat rechnen weiter."""
import threading
import time

from PySide6.QtCore import QObject, Signal

from . import modelle


class Lader(QObject):
    geaendert = Signal()                 # Stand hat sich geändert (Oberfläche neu zeichnen)
    fertig = Signal(str, str)            # Modell-ID, Fehler (leer = liegt jetzt auf dem Mac)

    def __init__(self, laden=modelle.laden):
        super().__init__()
        self._laden = laden              # in Tests ersetzbar
        self.stand: dict[str, dict] = {}   # id → {text, prozent, seit, wartet}
        self.reihe: list[str] = []
        self.halt = threading.Event()
        self._sperre = threading.Lock()
        self._laeuft = False

    def laedt(self, mid: str) -> bool:
        return mid in self.stand

    def anstellen(self, mid: str) -> None:
        """Modell in die Warteschlange (doppelt wird nicht angestellt)."""
        with self._sperre:
            if mid in self.stand:
                return
            self.stand[mid] = {"text": "wartet …", "prozent": 0, "seit": time.time(), "wartet": True}
            self.reihe.append(mid)
            starten = not self._laeuft
            self._laeuft = True
        self.geaendert.emit()
        if starten:
            threading.Thread(target=self._ablauf, daemon=True).start()

    def _ablauf(self) -> None:
        while True:
            with self._sperre:
                if not self.reihe:
                    self._laeuft = False
                    return
                mid = self.reihe.pop(0)
                self.stand[mid].update(wartet=False, text="wird vorbereitet …", seit=time.time())
            self.geaendert.emit()
            letzt = [0.0]

            def fortschritt(text, prozent, mid=mid):
                st = self.stand.get(mid)
                if st is None:
                    return
                st["text"] = text
                if prozent is not None:
                    st["prozent"] = prozent
                if time.time() - letzt[0] > 0.5:
                    letzt[0] = time.time(); self.geaendert.emit()
            fehler = ""
            try:
                self._laden(mid, fortschritt=fortschritt, halt=self.halt)
            except Exception as e:  # noqa: BLE001 — Fehler zeigen, nächstes Modell laden
                fehler = str(e) or e.__class__.__name__
            with self._sperre:
                self.stand.pop(mid, None)
            self.fertig.emit(mid, fehler)
            self.geaendert.emit()

    def anhalten(self) -> None:
        """Beim Beenden der App: laufenden Download abbrechen (llama.cpp setzt beim nächsten Mal am angefangenen Stück fort)."""
        self.halt.set()
