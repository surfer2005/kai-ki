"""Seite „Aktivität“ (0.1.27, nach dem Klick-Dummy): was gerade läuft, die Zahlen von heute und die erledigten Aufträge mit Dauer
und Tokens (bleiben nach einem Neustart), darunter die Meldungen der App."""
import time

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QAbstractItemView, QFrame, QGridLayout, QGroupBox, QHeaderView, QLabel, QListWidget, QTableWidget,
                               QTableWidgetItem, QVBoxLayout, QWidget)

from . import modelle
from .aktivitaet import ART_NAME, dauer_text, zahl, zeit_text
from .aussehen import ton

SPALTEN = ["Wann", "Von", "Art", "Dauer", "Tokens hinein", "Tokens heraus", "Ergebnis"]


class AktivitaetFenster(QWidget):
    def __init__(self, protokoll, lader, stand_holen):
        super().__init__()
        self.protokoll, self.lader, self.stand_holen = protokoll, lader, stand_holen
        lay = QVBoxLayout(self); lay.setContentsMargins(0, 0, 0, 0); lay.setSpacing(10)
        g1 = QGroupBox("Läuft gerade"); v1 = QVBoxLayout(g1)
        self.laeuft = QLabel(""); self.laeuft.setWordWrap(True); self.laeuft.setTextFormat(Qt.RichText); v1.addWidget(self.laeuft)
        lay.addWidget(g1)
        zahlen = QWidget(); gz = QGridLayout(zahlen); gz.setContentsMargins(0, 0, 0, 0); gz.setHorizontalSpacing(10)
        self.kennzahlen = {}
        for i, (k, text) in enumerate((("anzahl", "Aufträge heute"), ("tokens_ein", "Tokens hinein (Frage + Daten)"),
                                       ("tokens_aus", "Tokens heraus (Antwort)"), ("sekunden", "Rechenzeit heute"))):
            box = QFrame(); box.setObjectName("kachel"); bv = QVBoxLayout(box); bv.setSpacing(0); bv.setContentsMargins(14, 10, 14, 10)
            w = QLabel("0"); w.setObjectName("kennzahl"); u = QLabel(text); ton(u, "leise")
            bv.addWidget(w); bv.addWidget(u); gz.addWidget(box, 0, i); self.kennzahlen[k] = w
        lay.addWidget(zahlen)
        g2 = QGroupBox("Erledigt"); v2 = QVBoxLayout(g2)
        self.tabelle = QTableWidget(0, len(SPALTEN)); self.tabelle.setHorizontalHeaderLabels(SPALTEN)
        self.tabelle.verticalHeader().setVisible(False); self.tabelle.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.tabelle.setSelectionBehavior(QAbstractItemView.SelectRows); self.tabelle.setShowGrid(False)
        h = self.tabelle.horizontalHeader()
        for i in range(len(SPALTEN)):
            h.setSectionResizeMode(i, QHeaderView.Stretch if i == len(SPALTEN) - 1 else QHeaderView.ResizeToContents)
        self.tabelle.setMinimumHeight(220); v2.addWidget(self.tabelle)
        hinweis = QLabel("Die Liste bleibt auch nach einem Neustart der App erhalten (die letzten 500).")
        ton(hinweis, "leise"); v2.addWidget(hinweis)
        lay.addWidget(g2, 1)
        g3 = QGroupBox("Meldungen"); v3 = QVBoxLayout(g3)
        self.meldungen = QListWidget(); self.meldungen.setMinimumHeight(90); self.meldungen.setMaximumHeight(160); v3.addWidget(self.meldungen)
        lay.addWidget(g3)
        self._anzahl = -1
        self.uhr = QTimer(self); self.uhr.timeout.connect(self.auffrischen); self.uhr.start(1000)
        lader.geaendert.connect(self.auffrischen)
        self.auffrischen()

    def meldung(self, text: str):
        self.meldungen.insertItem(0, f"{time.strftime('%H:%M:%S')}  {text}")
        while self.meldungen.count() > 100:
            self.meldungen.takeItem(self.meldungen.count() - 1)

    def auffrischen(self):
        zeilen = []
        for e in list(self.protokoll.laufend.values()):
            text = f" — „{e['text']}“" if e.get("text") else ""
            zeilen.append(f"● <b>{e['von']}</b> · {ART_NAME.get(e['art'], e['art'])}{text} · seit {int(time.time() - e['seit'])} s")
        for mid, st in list(self.lader.stand.items()):
            name = (modelle.eintrag(mid) or {}).get("name", mid)
            zeilen.append(f"● {name} — {'wartet' if st.get('wartet') else st.get('text') or 'lädt …'}")
        self.laeuft.setText("<br>".join(zeilen) if zeilen else f"Nichts — {self.stand_holen()}")
        h = self.protokoll.heute()
        self.kennzahlen["anzahl"].setText(zahl(h["anzahl"])); self.kennzahlen["tokens_ein"].setText(zahl(h["tokens_ein"]))
        self.kennzahlen["tokens_aus"].setText(zahl(h["tokens_aus"])); self.kennzahlen["sekunden"].setText(dauer_text(h["sekunden"]))
        if len(self.protokoll.erledigt) != self._anzahl or (self.protokoll.erledigt and self.tabelle.rowCount() == 0):
            self.tabelle_fuellen()

    def tabelle_fuellen(self):
        t = self.tabelle; daten = self.protokoll.erledigt; self._anzahl = len(daten)
        t.setRowCount(len(daten))
        for r, e in enumerate(daten):
            art = ART_NAME.get(e.get("art"), e.get("art") or "")
            if e.get("id") is not None:
                art += f" {e['id']}"
            ergebnis = ("✓ fertig" + (" (gestoppt)" if e.get("gestoppt") else "")) if e.get("ok") else f"Fehler – {e.get('fehler', '')}"
            werte = [zeit_text(e.get("zeit", "")), e.get("von", ""), art, dauer_text(e.get("dauer_s") or 0),
                     zahl(e.get("tokens_ein") or 0) if e.get("tokens_ein") else "—", zahl(e.get("tokens_aus") or 0) if e.get("tokens_aus") else "—", ergebnis]
            for c, w in enumerate(werte):
                it = QTableWidgetItem(w)
                if c in (3, 4, 5):
                    it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                t.setItem(r, c, it)
