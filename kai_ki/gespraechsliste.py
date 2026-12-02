"""Gespräche in der Seitenleiste (0.1.26, Peter 2026-12-02: „gibt es auch den Chatverlauf … ja bitte bauen“): unter den
Seiten wie in der Claude-App — „+ Neues Gespräch“, Suche, Liste (zuletzt geändertes oben). Klick öffnet, Doppelklick oder
Rechtsklick → „Umbenennen“, Rechtsklick → „Löschen“ (mit Rückfrage). Die Daten liegen in verlauf.py."""
from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMenu, QMessageBox,
                               QToolButton, QVBoxLayout, QWidget)

from . import verlauf
from .aussehen import symbol, ton


def fragen_loeschen(eltern, titel: str) -> bool:
    """Rückfrage vor dem Löschen — deutsche Knöpfe, „Abbrechen“ ist die Vorgabe."""
    box = QMessageBox(eltern); box.setIcon(QMessageBox.Warning); box.setWindowTitle("Gespräch löschen")
    box.setText(f"Gespräch „{titel}“ löschen?"); box.setInformativeText("Es liegt nur auf diesem Mac und ist danach weg.")
    ja = box.addButton("Löschen", QMessageBox.DestructiveRole); nein = box.addButton("Abbrechen", QMessageBox.RejectRole)
    box.setDefaultButton(nein); box.exec()
    return box.clickedButton() is ja


class GespraechsListe(QWidget):
    oeffnen = Signal(str)          # Gesprächs-ID
    neu = Signal()
    geloescht = Signal(str)
    umbenannt = Signal(str, str)   # ID, Titel

    def __init__(self):
        super().__init__()
        self.aktiv: str | None = None
        self.fragen = fragen_loeschen                  # in Tests ersetzbar
        self.titel_fragen = lambda alt: QInputDialog.getText(self, "Gespräch umbenennen", "Titel:", text=alt)
        lay = QVBoxLayout(self); lay.setContentsMargins(0, 0, 0, 0); lay.setSpacing(4)
        kopf = QHBoxLayout(); kopf.setContentsMargins(12, 0, 0, 0)
        k = QLabel("Gespräche"); k.setObjectName("leistenkopf"); ton(k, "leise")
        self.neu_knopf = QToolButton(); self.neu_knopf.setObjectName("leistenknopf"); self.neu_knopf.setToolTip("Neues Gespräch"); self.neu_knopf.setIconSize(QSize(16, 16))
        self.neu_knopf.setCursor(Qt.PointingHandCursor); self.neu_knopf.clicked.connect(self.neu.emit)
        kopf.addWidget(k); kopf.addStretch(); kopf.addWidget(self.neu_knopf)
        lay.addLayout(kopf)
        self.suche = QLineEdit(); self.suche.setPlaceholderText("Gespräche suchen"); self.suche.setClearButtonEnabled(True)
        self.suche.setObjectName("leistensuche"); self.suche.textChanged.connect(lambda _t: self.aktualisieren())
        lay.addWidget(self.suche)
        self.liste = QListWidget(); self.liste.setObjectName("gespraeche"); self.liste.setFocusPolicy(Qt.NoFocus)
        self.liste.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff); self.liste.setTextElideMode(Qt.ElideRight)
        self.liste.setContextMenuPolicy(Qt.CustomContextMenu); self.liste.customContextMenuRequested.connect(self.menue)
        self.liste.itemClicked.connect(lambda it: self.oeffnen.emit(it.data(Qt.UserRole)))
        self.liste.itemDoubleClicked.connect(lambda it: self.umbenennen(it.data(Qt.UserRole)))
        lay.addWidget(self.liste, 1)
        self.leer = QLabel(""); self.leer.setWordWrap(True); ton(self.leer, "leise"); self.leer.setContentsMargins(12, 2, 8, 0)
        lay.addWidget(self.leer)
        self.symbole_auffrischen(); self.aktualisieren()

    def symbole_auffrischen(self):
        self.neu_knopf.setIcon(symbol("neu", "leise", 16))
        if not getattr(self, "_lupe", None):
            self._lupe = self.suche.addAction(symbol("suche", "blass", 14), QLineEdit.LeadingPosition)
        self._lupe.setIcon(symbol("suche", "blass", 14))

    def aktualisieren(self, aktiv: str | None = "unveraendert"):
        if aktiv != "unveraendert":
            self.aktiv = aktiv
        q = self.suche.text().strip()
        eintraege = verlauf.suchen(q) if q else verlauf.liste()
        self.liste.blockSignals(True); self.liste.clear()
        for e in eintraege:
            it = QListWidgetItem(e["titel"]); it.setData(Qt.UserRole, e["id"])
            it.setToolTip(f"{e['titel']}\n{verlauf.zeit_kurz(e['geaendert'])} · {e['anzahl']} Nachrichten")
            self.liste.addItem(it)
            if e["id"] == self.aktiv:
                it.setSelected(True); self.liste.setCurrentItem(it)
        if not self.aktiv:
            self.liste.clearSelection()
        self.liste.blockSignals(False)
        self.leer.setText("" if eintraege else ("Nichts gefunden." if q else "Noch keine Gespräche — sie erscheinen hier nach der ersten Antwort."))
        self.leer.setVisible(not eintraege)

    def menue(self, pos):
        it = self.liste.itemAt(pos)
        if not it:
            return
        gid = it.data(Qt.UserRole)
        m = QMenu(self)
        m.addAction("Umbenennen …", lambda: self.umbenennen(gid))
        m.addSeparator()
        m.addAction("Löschen …", lambda: self.loeschen(gid))
        m.exec(self.liste.viewport().mapToGlobal(pos))

    def umbenennen(self, gid: str):
        g = verlauf.laden(gid)
        if not g:
            return
        titel, ok = self.titel_fragen(g.get("titel") or "")
        if ok and titel.strip():
            verlauf.umbenennen(gid, titel)
            self.umbenannt.emit(gid, titel.strip()); self.aktualisieren()

    def loeschen(self, gid: str):
        g = verlauf.laden(gid) or {}
        if self.fragen(self, g.get("titel") or "Gespräch"):
            verlauf.loeschen(gid)
            self.geloescht.emit(gid); self.aktualisieren()
