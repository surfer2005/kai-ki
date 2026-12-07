"""Gespräche in der Seitenleiste (0.1.26, Peter 2026-12-02: „gibt es auch den Chatverlauf … ja bitte bauen“): unter den
Seiten wie in der Claude-App — „+ Neues Gespräch“, Suche, Liste (zuletzt geändertes oben). Klick öffnet, Doppelklick oder
Rechtsklick → „Umbenennen“, Rechtsklick → „Löschen“ (mit Rückfrage). Die Daten liegen in verlauf.py.

0.1.37 (Peter 2026-12-07, Bildschirmfoto): Überschrift „Chats“, Knopf „+ Chat“, Suchfeld „Chats suchen“, je Chat rechts ⋯ mit
„Umbenennen“ und „Löschen“ (Rückfrage) — gleich wie im Chat im Heimnetz (Browser). Rechtsklick und Doppelklick gehen weiter."""
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMenu, QMessageBox,
                               QPushButton, QToolButton, QVBoxLayout, QWidget)

from . import verlauf
from .aussehen import symbol, ton


def fragen_loeschen(eltern, titel: str) -> bool:
    """Rückfrage vor dem Löschen — deutsche Knöpfe, „Abbrechen“ ist die Vorgabe."""
    box = QMessageBox(eltern); box.setIcon(QMessageBox.Warning); box.setWindowTitle("Chat löschen")
    box.setText(f"Chat „{titel}“ löschen?"); box.setInformativeText("Es liegt nur auf diesem Mac und ist danach weg.")
    ja = box.addButton("Löschen", QMessageBox.DestructiveRole); nein = box.addButton("Abbrechen", QMessageBox.RejectRole)
    box.setDefaultButton(nein); box.exec()
    return box.clickedButton() is ja


class _Zeile(QWidget):
    """Über einem Listeneintrag: rechts der Knopf ⋯ (Umbenennen, Löschen). Der Rest ist durchsichtig — ein Klick dort geht an die
    Liste (öffnen, Doppelklick = umbenennen, Rechtsklick = Menü)."""

    def __init__(self, liste: "GespraechsListe", gid: str, titel: str):
        super().__init__()
        self.setAttribute(Qt.WA_TranslucentBackground)
        h = QHBoxLayout(self); h.setContentsMargins(0, 0, 14, 0); h.addStretch()
        self.mehr = QToolButton(); self.mehr.setText("⋯"); self.mehr.setObjectName("chatmehr"); self.mehr.setCursor(Qt.PointingHandCursor)
        self.mehr.setToolTip("Umbenennen oder löschen"); self.mehr.setAccessibleName(f"Mehr zu „{titel}“")
        self.mehr.clicked.connect(lambda: liste.menue_zeigen(gid, self.mehr.mapToGlobal(self.mehr.rect().bottomLeft())))
        h.addWidget(self.mehr, 0, Qt.AlignVCenter)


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
        k = QLabel("Chats"); k.setObjectName("leistenkopf"); ton(k, "leise")
        self.neu_knopf = QPushButton("+ Chat"); self.neu_knopf.setObjectName("chatneu"); self.neu_knopf.setToolTip("Neuer Chat")
        self.neu_knopf.setCursor(Qt.PointingHandCursor); self.neu_knopf.clicked.connect(self.neu.emit)
        kopf.addWidget(k); kopf.addStretch(); kopf.addWidget(self.neu_knopf)
        lay.addLayout(kopf)
        self.suche = QLineEdit(); self.suche.setPlaceholderText("Chats suchen"); self.suche.setClearButtonEnabled(True)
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
            self.liste.setItemWidget(it, _Zeile(self, e["id"], e["titel"]))
            if e["id"] == self.aktiv:
                it.setSelected(True); self.liste.setCurrentItem(it)
        if not self.aktiv:
            self.liste.clearSelection()
        self.liste.blockSignals(False)
        self.leer.setText("" if eintraege else ("Nichts gefunden." if q else "Noch keine Chats — sie erscheinen hier nach der ersten Antwort."))
        self.leer.setVisible(not eintraege)

    def menue_bauen(self, gid: str) -> QMenu:
        """Das Menü zu einem Chat — gleich für ⋯ und Rechtsklick."""
        m = QMenu(self)
        m.addAction("Umbenennen", lambda: self.umbenennen(gid))
        m.addSeparator()
        m.addAction("Löschen", lambda: self.loeschen(gid))
        return m

    def menue_zeigen(self, gid: str, wo) -> None:
        self.menue_bauen(gid).exec(wo)

    def menue(self, pos):
        it = self.liste.itemAt(pos)
        if not it:
            return
        self.menue_zeigen(it.data(Qt.UserRole), self.liste.viewport().mapToGlobal(pos))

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
