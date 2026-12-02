"""Laden im Hintergrund (0.1.27, Peter 2026-12-02: „Warum machen wir das nicht alles im Hintergrund?“): eine Warteschlange, ein
Modell nach dem anderen, Stand je Modell für Einstellungen → Modelle und die Aktivität. KAI-Dienst und Chat rechnen weiter.
Ab 0.1.29 (Peter 2026-12-02: „wir sollten zusätzlich noch ein Anhalten machen … sonst kommen wir da nicht raus“): jedes Modell lässt
sich anhalten — wartend wird es aus der Reihe genommen, laufend wird der Download beendet; Geladenes bleibt liegen, ein späteres
„Laden“ setzt dort fort."""
import threading
import time

from PySide6.QtCore import QObject, Signal

from . import modelle

ABGEBROCHEN = "abgebrochen"         # Fehlertext von `fertig`, wenn jemand „Anhalten“ gedrückt hat


class Lader(QObject):
    geaendert = Signal()                 # Stand hat sich geändert (Oberfläche neu zeichnen)
    fertig = Signal(str, str)            # Modell-ID, Fehler (leer = liegt jetzt auf dem Mac)

    def __init__(self, laden=modelle.laden):
        super().__init__()
        self._laden = laden              # in Tests ersetzbar
        self.stand: dict[str, dict] = {}   # id → {text, prozent, seit, wartet}
        self.reihe: list[str] = []
        self.halt = threading.Event()        # alles anhalten (App beenden)
        self._halt: dict[str, threading.Event] = {}   # je Modell (Knopf „Anhalten“)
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
            self.reihe.append(mid); self._halt[mid] = threading.Event()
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
            halt = self._halt.get(mid) or threading.Event()
            if self.halt.is_set():
                halt.set()
            try:
                self._laden(mid, fortschritt=fortschritt, halt=halt)
            except Exception as e:  # noqa: BLE001 — Fehler zeigen, nächstes Modell laden
                fehler = ABGEBROCHEN if halt.is_set() else (str(e) or e.__class__.__name__)
            with self._sperre:
                self.stand.pop(mid, None); self._halt.pop(mid, None)
            self.fertig.emit(mid, fehler)
            self.geaendert.emit()

    def abbrechen(self, mid: str) -> None:
        """Knopf „Anhalten“: wartend → aus der Reihe, laufend → Download beenden (Geladenes bleibt, „Laden“ setzt fort)."""
        aus_reihe = False
        with self._sperre:
            if mid in self.reihe:
                self.reihe.remove(mid); self.stand.pop(mid, None); self._halt.pop(mid, None); aus_reihe = True
            elif mid in self.stand:
                self._halt[mid].set(); self.stand[mid]["text"] = "wird angehalten …"
        if aus_reihe:
            self.fertig.emit(mid, ABGEBROCHEN)
        self.geaendert.emit()

    def anhalten(self) -> None:
        """Beim Beenden der App: alles anhalten (llama.cpp und Hugging Face setzen beim nächsten Mal am angefangenen Stück fort)."""
        self.halt.set()
        with self._sperre:
            for e in self._halt.values():
                e.set()
