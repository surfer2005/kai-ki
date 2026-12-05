"""Einstellungen → Allgemein → „Modelle auf diesem Mac“ (0.1.27, nach dem Klick-Dummy; ab 0.1.35 nach Zweck gruppiert: Antworten ·
Vorlesen · Mikrofon · Nicht mehr benutzt): je Modell Größe, Stand, wofür es da ist, „Laden“ (im Hintergrund über den Lader) bzw.
„Entfernen …“ (mit Rückfrage, nur wenn es gerade niemand braucht; danach steht, wie viel frei geworden ist). Nur hier wird geladen."""
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import QFrame, QGridLayout, QLabel, QMessageBox, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from . import modelle
from .aussehen import ton

SPALTEN = ["Modell", "Größe", "Stand", "Wofür", ""]


def fragen_entfernen(eltern, name: str, gb: str) -> bool:
    box = QMessageBox(eltern); box.setIcon(QMessageBox.Warning); box.setWindowTitle("Modell entfernen")
    box.setText(f"„{name}“ vom Mac entfernen?")
    box.setInformativeText((f"Gibt {gb} frei. " if gb else "") + "Zum Benutzen müsste es danach wieder geladen werden.")
    ja = box.addButton("Entfernen", QMessageBox.DestructiveRole); nein = box.addButton("Abbrechen", QMessageBox.RejectRole)
    box.setDefaultButton(nein); box.exec()
    return box.clickedButton() is ja


class ModellListe(QWidget):
    veraendert = Signal()                # ein Modell kam dazu oder wurde entfernt → Auswahlfelder neu füllen

    def __init__(self, lader, benutzt_von, ram: int | None):
        super().__init__()
        self.lader, self.benutzt_von, self.ram = lader, benutzt_von, ram
        self.fragen = fragen_entfernen           # in Tests ersetzbar
        self._da: dict[str, bool] = {}
        lay = QVBoxLayout(self); lay.setContentsMargins(0, 0, 0, 0); lay.setSpacing(6)
        k = QLabel("Nur hier wird geladen — im Hintergrund, KAI und Chat rechnen weiter. Was auf dem Mac liegt, erscheint in den "
                   "Auswahlfeldern (Einstellungen → KAI und → Chat).")
        k.setWordWrap(True); ton(k, "leise"); lay.addWidget(k)
        # Was die App über diesen Mac weiß (Peter 02.12.: „wird der Rechner erkannt?“ — bei den Mac-mini-Modellen stand kein „Laden“)
        self.mac = QLabel(f"Dieser Mac: {ram} GB Arbeitsspeicher" if ram else "Arbeitsspeicher dieses Macs unbekannt — Modelle mit "
                          "Mindestspeicher lassen sich dann nicht laden.")
        self.mac.setObjectName("gruppenkopf"); self.mac.setWordWrap(True); lay.addWidget(self.mac)
        self.raster_box = QWidget(); self.raster = QGridLayout(self.raster_box)
        self.raster.setContentsMargins(0, 0, 0, 0); self.raster.setHorizontalSpacing(14); self.raster.setVerticalSpacing(6)
        self.raster.setColumnStretch(0, 1); self.raster.setColumnMinimumWidth(0, 150); self.raster.setColumnMinimumWidth(3, 170)
        lay.addWidget(self.raster_box)
        self.fuss = QLabel(""); self.fuss.setWordWrap(True); ton(self.fuss, "leise"); lay.addWidget(self.fuss)
        self.knoepfe: dict[str, QPushButton] = {}
        self.frei_text = ""                    # „… entfernt — n GB frei geworden“ (bis zum nächsten Laden/Entfernen)
        self.zeilen: dict[str, dict] = {}      # Modell-ID → {name, groesse, stand, wer, aktion} (Anzeige, auch für Prüfungen)
        lader.geaendert.connect(self.zeichnen)
        lader.fertig.connect(lambda _m, _f: (self.pruefen(), self.veraendert.emit()))
        self.pruefen()

    def resizeEvent(self, ev) -> None:
        super().resizeEvent(ev)
        self._hoehe_nach_breite()

    def _hoehe_nach_breite(self) -> None:
        """Umbrechende Namen und „Wofür“-Texte brauchen je nach Breite mehr Zeilen — sonst bekommt die Zeile nur die Höhe ohne Umbruch
        und der Name ist unten abgeschnitten (0.1.35, „Qwen3-VL 8B genauer (Q8, …“). Mindesthöhe = Höhe bei dieser Breite."""
        lay = self.layout()
        if lay is None or not lay.hasHeightForWidth():
            return
        h = lay.totalHeightForWidth(self.width())
        if h > 0 and h != self.minimumHeight():
            self.setMinimumHeight(h)

    def pruefen(self):
        """Stand „auf dem Mac“ neu vom Mac lesen (nach Laden/Entfernen; beim Zeichnen nur aus dem Zwischenspeicher)."""
        self._da = {e["id"]: modelle.auf_dem_mac(e["id"]) for e in modelle.eintraege()}
        self.zeichnen()

    def da(self, mid: str) -> bool:
        return self._da.get(mid, False)

    def _leeren(self):
        while self.raster.count():
            w = self.raster.takeAt(0).widget()
            if w is not None:
                w.deleteLater()

    def zeichnen(self):
        self._leeren(); self.knoepfe = {}; self.zeilen = {}
        r = 0
        for c, kopf in enumerate(SPALTEN):
            if kopf:
                k = QLabel(kopf); ton(k, "leise"); self.raster.addWidget(k, r, c, Qt.AlignRight if c == 1 else Qt.AlignLeft)
        gruppe = None; belegt = 0.0
        for e in modelle.eintraege():
            if e.get("nur_entfernen") and not self.da(e["id"]):     # Chatterbox: nur, solange noch etwas davon auf dem Mac liegt
                continue
            if e["gruppe"] != gruppe:
                gruppe = e["gruppe"]; r += 1
                linie = QFrame(); linie.setObjectName("trenner"); linie.setFixedHeight(1); self.raster.addWidget(linie, r, 0, 1, len(SPALTEN))
                r += 1; g = QLabel(gruppe); g.setObjectName("gruppenkopf"); self.raster.addWidget(g, r, 0, 1, len(SPALTEN))
            r += 1
            laedt = self.lader.stand.get(e["id"])
            da = self.da(e["id"])
            if da and e.get("gb"):
                belegt += e["gb"]
            name = QLabel(e["name"] + (f"<br><span style='font-size:11px'>für den Mac mini · ab {e['ram']} GB Arbeitsspeicher</span>" if e.get("ram") else ""))
            name.setTextFormat(Qt.RichText); name.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred); name.setWordWrap(True)
            groesse = QLabel(e.get("groesse") or "—"); groesse.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            stand = QLabel((("wartet …" if laedt.get("wartet") else f"lädt … {laedt.get('prozent') or 0} %") if laedt else
                            ("✓ auf dem Mac" if da else "nicht geladen")))
            ton(stand, "blau" if laedt else ("gruen" if da else "leise"))
            wer_liste = self.benutzt_von(e["id"])
            wofuer = modelle.ZWECK.get(e["id"]) or (", ".join(wer_liste) or "—")
            wer = QLabel(wofuer); wer.setWordWrap(True); wer.setMaximumWidth(230); ton(wer, "leise")
            if wer_liste:
                wer.setToolTip("Benutzt von: " + ", ".join(wer_liste))
            if laedt:
                # Stand + „Anhalten“ (0.1.29, Peter: „sonst kommen wir da nicht raus“)
                aktion = QWidget(); al = QVBoxLayout(aktion); al.setContentsMargins(0, 0, 0, 0); al.setSpacing(2)
                st = QLabel(laedt.get("text") or ""); ton(st, "leise"); st.setWordWrap(True); st.setMaximumWidth(260)
                st.setAlignment(Qt.AlignRight)
                halt = QPushButton("Anhalten"); halt.setToolTip("Laden anhalten — Geladenes bleibt, „Laden“ setzt später dort fort.")
                halt.clicked.connect(lambda _=False, mid=e["id"]: self.lader.abbrechen(mid))
                al.addWidget(st); al.addWidget(halt, 0, Qt.AlignRight); self.knoepfe[e["id"]] = halt
            elif not modelle.passt(e, self.ram):
                aktion = QLabel(f"braucht ab {e['ram']} GB\nArbeitsspeicher"); ton(aktion, "leise"); aktion.setAlignment(Qt.AlignRight)
            elif not da and not e.get("nur_entfernen"):
                aktion = QPushButton("Laden"); aktion.clicked.connect(lambda _=False, mid=e["id"]: self.lader.anstellen(mid))
                self.knoepfe[e["id"]] = aktion
            elif not e.get("eigen"):
                aktion = QPushButton("Entfernen …"); ton(aktion, "rot")
                aktiv = [w for w in wer_liste if w != "Mikrofon"]
                if aktiv:
                    aktion.setEnabled(False); aktion.setToolTip("Wird gerade benutzt: " + ", ".join(aktiv) + " — erst dort etwas anderes wählen.")
                aktion.clicked.connect(lambda _=False, x=e: self.entfernen(x))
                self.knoepfe[e["id"]] = aktion
            else:
                aktion = QLabel("")
            # Name und „Wofür“ (umbrechend) ohne waagrechte Ausrichtung: dann füllen sie die Spalte — mit AlignLeft bekäme ein umbrechendes
            # Etikett nur seine „schöne“ Breite (80 statt 218 Pixel) und brach mitten im Namen ab
            for c, w in enumerate((name, groesse, stand, wer, aktion)):
                self.raster.addWidget(w, r, c, Qt.AlignRight | Qt.AlignVCenter if c in (1, 4) else
                                      (Qt.AlignVCenter if c in (0, 3) else Qt.AlignLeft | Qt.AlignVCenter))
            self.zeilen[e["id"]] = {"name": name, "groesse": groesse, "stand": stand, "wer": wer, "aktion": aktion}
        QTimer.singleShot(0, self, self._hoehe_nach_breite)
        self.fuss.setText((self.frei_text + " " if self.frei_text else "")
                          + f"Belegt (Antworten, Vorlesen, Mikrofon): gut {belegt:.1f} GB. ".replace(".", ",", 1)
                          + "Nicht angeboten: Qwen3.5 122B-A10B (gut 76 GB) — passt auch auf 64 GB nicht.")

    def entfernen(self, e: dict):
        if not self.fragen(self, e["name"], e.get("groesse", "").replace("ca. ", "")):
            return
        try:
            frei = modelle.entfernen(e["id"]) or 0
            self.frei_text = f"„{e['name']}“ entfernt — {modelle.gb_text(frei)} GB frei geworden."
        except OSError as x:
            QMessageBox.warning(self, "KAI KI", f"Entfernen ging nicht: {x}")
        self.pruefen(); self.veraendert.emit()
