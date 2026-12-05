"""Reiter „Aufräumen“ der App (Peter 2026-11-22: „Könnte ich meiner KI auf dem Mac sagen: räum die Dokumente auf?“).

Ab 0.1.34 neu gestaltet nach dem abgestimmten Klick-Dummy (Peter 05.12.2026, „Aufräumen · Ordner“ und „Aufräumen · Postfach“):
statt einer langen Seite Schritte als nummerierte Chips — man sieht je Schritt nur seinen Inhalt.
- „Ordner auf dem Mac“: ① Auswählen (Startordner, je Ordner EINE Rolle: Aufräumen · Ablage · Nicht anfassen) › ② Vorschlag prüfen
  (Kacheln mit Zahl als Filter, nach Zielordner gruppiert, Begründung in der Zeile, Stift zum Ändern) › ③ Erledigt & Verlauf
  (Ergebnis in Klartext, Verlauf mit Rückgängig — nur der neueste offene Lauf).
- „Postfach“: ① Konto (Anbieter-Kacheln mit Anleitung, auch Gmail) › ② Auswählen (Ordner und Zeitraum als Chips) › ③ Vorschlag
  prüfen › ④ Erledigt & Verlauf.
„Vorschlag erstellen“ verändert nichts; „Ausführen“ steht immer in der Leiste unten. Nie löschen, nie überschreiben, jeder Lauf
lässt sich zurücknehmen. Hier nur Anzeige und Hintergrund-Threads — die Regeln stehen in aufraeumen.py (Dateien) und postfach.py
(Mails), Zugangsdaten nur im Schlüsselbund (schluesselbund.py).
"""
import html
import json
import os
import threading
import time
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, QPoint, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontDatabase, QPainter
from PySide6.QtWidgets import (QAbstractButton, QApplication, QButtonGroup, QCheckBox, QComboBox, QDialog, QDialogButtonBox,
                               QFileDialog, QFrame, QGridLayout, QHBoxLayout, QHeaderView, QInputDialog, QLabel, QLayout,
                               QLineEdit, QMessageBox, QProgressBar, QPushButton, QScrollArea, QSizePolicy, QSpinBox,
                               QStackedWidget, QToolButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from .aussehen import farbe as modusfarbe, kein_wischen, primaer, symbol, ton
from . import aufraeumen as af
from . import einstellungen, microsoft
from . import postfach as pf
from . import schluesselbund as sbund
from .mailinhalt import absender_kurz

GRUEN, ROT, GELB, GRAU = "gruen", "rot", "gelb", "leise"
ORDNER, POSTFACH = "ordner", "postfach"
AW_NAME, AW_DATEIEN, AW_ROLLE = range(3)
LOSE = "\x00lose"                 # Kennung der Zeile „Lose Dateien direkt im Startordner“
PLATZHALTER = "\x00platzhalter"   # Unterordner werden erst beim Aufklappen gelesen
GEERBT = Qt.UserRole + 1          # Rolle kommt vom Ordner darüber
ANDERES = Qt.UserRole + 2         # liegt auf einem anderen Laufwerk
ROLLE = Qt.UserRole + 3           # "auf" | "ablage" | "nie"
ROLLEN = ("auf", "ablage", "nie")
ROLLE_TEXT = {"auf": "Aufräumen", "ablage": "Ablage", "nie": "Nicht anfassen"}
ZEILENHOEHE = 40
UNGUELTIG_ORDNER = ("Ungültiger Ordnername: nicht mit „/“ oder „~“ beginnen, kein „..“, keine versteckten Ordner, keine Zeichen "
                    "\\ : * ? \" < > |, höchstens 4 Ebenen.")
UNGUELTIG_NAME = "Ungültiger Dateiname: kein „/“, nicht mit „.“ beginnen, keine Zeichen \\ : * ? \" < > |."
MODELL_AUS = "Das Modell läuft nicht — Einstellungen → KAI → „Alles starten“"
SCHRITTE = {ORDNER: ("Auswählen", "Vorschlag prüfen", "Erledigt & Verlauf"),
            POSTFACH: ("Konto", "Auswählen", "Vorschlag prüfen", "Erledigt & Verlauf")}
SCHRITT_SEITEN = {ORDNER: ("ordner_auswahl", "vorschlag", "erledigt"), POSTFACH: ("konto", "mail_auswahl", "vorschlag", "erledigt")}
UNTERTITEL = {ORDNER: "Die KI schlägt vor, du entscheidest. Nichts wird gelöscht oder überschrieben, jeder Lauf lässt sich zurücknehmen.",
              POSTFACH: "Die KI schlägt vor, du entscheidest. Mails werden nur verschoben — nie gelöscht, nie in Papierkorb oder Spam."}
TAGE_WAHL = ((30, "letzte 30 Tage"), (90, "letzte 90 Tage"), (365, "letztes Jahr"), (0, "alle"))
KACHEL_TITEL = {"outlook": "Outlook.com", "anders": "Anderer Server"}
KARTEN_TITEL = {"outlook": "Outlook.com / Hotmail / Live", "anders": "Anderer Server (IMAP)"}
KACHEL_TON = {"namen": "blau", "neue_ordner": "blau", "doppelt": "gelb", "unklar": "rot"}


class AufraeumBote(QObject):
    stand = Signal(int, int, str)
    eintrag = Signal(object)
    fertig = Signal(object)
    erledigt = Signal(object)          # Funktion, die nach einer Hintergrundarbeit im Hauptthread läuft


# ---------------------------------------------------------------- kleine Bausteine

def _polieren(w) -> None:
    w.style().unpolish(w); w.style().polish(w)


def _eigenschaft(w, name: str, wert) -> None:
    """Eigenschaft fürs Stylesheet setzen (zustand, an, art …) und neu zeichnen lassen."""
    if w.property(name) != wert:
        w.setProperty(name, wert); _polieren(w)


def _label(text: str = "", name: str | None = None, wrap: bool = True, rich: bool = False) -> QLabel:
    lab = QLabel(text)
    if name:
        lab.setObjectName(name)
    lab.setWordWrap(wrap)
    lab.setTextFormat(Qt.RichText if rich else Qt.PlainText)
    return lab


def _klein(text: str = "", rich: bool = False) -> QLabel:
    return _label(text, "klein", rich=rich)


def _titel(text: str) -> QLabel:
    return _label(text, "kartentitel", wrap=False)


def _link(text: str, slot=None) -> QPushButton:
    b = QPushButton(text); b.setProperty("link", True); b.setCursor(Qt.PointingHandCursor)
    if slot:
        b.clicked.connect(slot)
    return b


def _karte(abstand: int = 6) -> tuple[QFrame, QVBoxLayout]:
    k = QFrame(); k.setObjectName("karte")
    v = QVBoxLayout(k); v.setContentsMargins(16, 14, 16, 14); v.setSpacing(abstand)
    return k, v


def _mono() -> QFont:
    f = QFontDatabase.systemFont(QFontDatabase.FixedFont)
    f.setPointSizeF(max(9.0, QApplication.font().pointSizeF() * 0.92))
    return f


def _kurz(pfad) -> str:
    p, h = str(pfad), str(Path.home())
    return "~" + p[len(h):] if p == h or p.startswith(h + os.sep) else p


def _h(t) -> str:
    return html.escape(str(t), quote=False)


def _zahl(n: int) -> str:
    return f"{n:,}".replace(",", ".")


def _anzahl(n: int, eins: str, viele: str) -> str:
    return f"{_zahl(n)} {eins if n == 1 else viele}"


def _iso(iso: str | None) -> datetime | None:
    try:
        return datetime.fromisoformat((iso or "")[:19])
    except ValueError:
        return None


def _wann(iso: str | None, jetzt: datetime | None = None) -> str:
    """„Heute 13:25“, „Gestern 18:10“, sonst „02.12. 18:10“ (anderes Jahr mit Jahr)."""
    d = _iso(iso)
    if d is None:
        return (iso or "")[:16].replace("T", " ")
    jetzt = jetzt or datetime.now()
    if d.date() == jetzt.date():
        return f"Heute {d:%H:%M}"
    if d.date() == (jetzt - timedelta(days=1)).date():
        return f"Gestern {d:%H:%M}"
    return f"{d:%d.%m.} {d:%H:%M}" if d.year == jetzt.year else f"{d:%d.%m.%Y} {d:%H:%M}"


def _zeit_kurz(iso: str | None) -> str:
    d = _iso(iso)
    return f"{d:%d.%m.} {d:%H:%M}" if d else (iso or "")[:16]


def _leeren(layout) -> None:
    """Alle Widgets (auch in Unterlayouts) aus einem Layout nehmen und löschen."""
    while layout.count():
        it = layout.takeAt(0)
        w = it.widget()
        if w is not None:
            w.hide(); w.setParent(None); w.deleteLater()
        elif it.layout() is not None:
            _leeren(it.layout()); it.layout().deleteLater()


def _aufzaehlung(namen: list, bis: int = 4) -> str:
    teile = [f"„{n}“" for n in namen[:bis]]
    return ", ".join(teile) + (" …" if len(namen) > bis else "")


class FlussLayout(QLayout):
    """Chips nebeneinander, die in die nächste Zeile umbrechen (Qt hat dafür kein fertiges Layout)."""

    def __init__(self, parent=None, abstand: int = 6):
        super().__init__(parent)
        self._items: list = []
        self._abstand = abstand
        self.setContentsMargins(0, 0, 0, 0)

    def addItem(self, item):
        self._items.append(item)

    def count(self):
        return len(self._items)

    def itemAt(self, i):
        return self._items[i] if 0 <= i < len(self._items) else None

    def takeAt(self, i):
        return self._items.pop(i) if 0 <= i < len(self._items) else None

    def expandingDirections(self):
        return Qt.Orientation(0)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, breite):
        return self._ordnen(QRect(0, 0, breite, 0), True)

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self._ordnen(rect, False)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        s = QSize()
        for it in self._items:
            s = s.expandedTo(it.minimumSize())
        return s

    def _ordnen(self, r: QRect, nur_messen: bool) -> int:
        x, y, zeile = r.x(), r.y(), 0
        for it in self._items:
            if it.isEmpty():
                continue
            g = it.sizeHint()
            if x > r.x() and x + g.width() > r.right() + 1:
                x, y, zeile = r.x(), y + zeile + self._abstand, 0
            if not nur_messen:
                it.setGeometry(QRect(QPoint(x, y), g))
            x += g.width() + self._abstand
            zeile = max(zeile, g.height())
        return y + zeile - r.y()


class Klickbar(QFrame):
    """Karte, die wie ein Knopf wirkt (Kacheln, Anbieter, Schritte)."""
    geklickt = Signal()

    def __init__(self, name: str):
        super().__init__()
        self.setObjectName(name)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)

    def mouseReleaseEvent(self, ev):
        if ev.button() == Qt.LeftButton and self.rect().contains(ev.position().toPoint()) and self.isEnabled():
            self.geklickt.emit()
        super().mouseReleaseEvent(ev)

    def keyPressEvent(self, ev):
        if ev.key() in (Qt.Key_Space, Qt.Key_Return, Qt.Key_Enter) and self.isEnabled():
            self.geklickt.emit(); return
        super().keyPressEvent(ev)

    def an(self, wert: bool) -> None:
        _eigenschaft(self, "an", bool(wert))


class Schalter(QAbstractButton):
    """Schalter wie in macOS (an/aus) — Farben aus dem aktuellen Modus, beim Zeichnen gelesen."""

    def __init__(self, text: str = ""):
        super().__init__()
        self.setCheckable(True); self.setCursor(Qt.PointingHandCursor); self.setText(text)

    def sizeHint(self):
        fm = self.fontMetrics()
        return QSize(38 + (8 + fm.horizontalAdvance(self.text()) if self.text() else 0), max(24, fm.height() + 4))

    def minimumSizeHint(self):
        return self.sizeHint()

    def paintEvent(self, _ev):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        y = (self.height() - 22) / 2
        bahn = QColor(modusfarbe("primaer" if self.isChecked() else "linie_stark"))
        if not self.isEnabled():
            bahn.setAlpha(110)
        p.setPen(Qt.NoPen); p.setBrush(bahn); p.drawRoundedRect(QRectF(0, y, 38, 22), 11, 11)
        p.setBrush(QColor(modusfarbe("schalterknopf")))
        p.drawEllipse(QRectF(19 if self.isChecked() else 3, y + 3, 16, 16))
        if self.text():
            p.setPen(QColor(modusfarbe("text" if self.isEnabled() else "blass")))
            p.drawText(QRect(46, 0, self.width() - 46, self.height()), Qt.AlignVCenter | Qt.AlignLeft, self.text())
        p.end()


class Schrittleiste(QWidget):
    """Ablauf als nummerierte Chips: ① Auswählen › ② Vorschlag prüfen › ③ Erledigt & Verlauf — anklickbar."""
    gewaehlt = Signal(int)

    def __init__(self, titel: tuple):
        super().__init__()
        h = QHBoxLayout(self); h.setContentsMargins(0, 0, 0, 0); h.setSpacing(8)
        self.chips: list = []
        for i, t in enumerate(titel):
            if i:
                pfeil = QLabel("›"); pfeil.setObjectName("schrittpfeil"); h.addWidget(pfeil)
            c = Klickbar("schritt")
            ch = QHBoxLayout(c); ch.setContentsMargins(6, 5, 14, 5); ch.setSpacing(8)
            nr = QLabel(str(i + 1)); nr.setObjectName("schrittnr"); nr.setFixedSize(22, 22); nr.setAlignment(Qt.AlignCenter)
            tx = QLabel(t); tx.setObjectName("schritttext")
            for lab in (nr, tx):
                lab.setAttribute(Qt.WA_TransparentForMouseEvents)
            ch.addWidget(nr); ch.addWidget(tx)
            c.geklickt.connect(lambda i=i: self.gewaehlt.emit(i))
            h.addWidget(c)
            self.chips.append((c, nr, tx))
        h.addStretch()

    def setzen(self, aktuell: int) -> None:
        for i, (c, nr, tx) in enumerate(self.chips):
            z = "an" if i == aktuell else "fertig" if i < aktuell else ""
            for w in (c, nr, tx):
                _eigenschaft(w, "zustand", z)


class RollenWahl(QFrame):
    """Dreifach-Umschalter je Ordner: Aufräumen · Ablage · Nicht anfassen (bei den losen Dateien nur Aufräumen · Nicht anfassen)."""
    geaendert = Signal(str)

    def __init__(self, rollen=ROLLEN):
        super().__init__()
        self.setObjectName("wahl")
        h = QHBoxLayout(self); h.setContentsMargins(0, 0, 0, 0); h.setSpacing(0)
        self.gruppe = QButtonGroup(self); self.gruppe.setExclusive(True)
        self.knoepfe: dict = {}
        for k, r in enumerate(rollen):
            b = QPushButton(ROLLE_TEXT[r]); b.setCheckable(True); b.setProperty("wahl", r)
            b.setProperty("pos", "erst" if k == 0 else "letzt" if k == len(rollen) - 1 else "")
            b.setCursor(Qt.PointingHandCursor)
            self.gruppe.addButton(b); self.knoepfe[r] = b; h.addWidget(b)
        self.gruppe.buttonClicked.connect(lambda b: self.geaendert.emit(b.property("wahl")))

    def rolle(self) -> str:
        b = self.gruppe.checkedButton()
        return b.property("wahl") if b else ""

    def setzen(self, rolle: str) -> None:
        b = self.knoepfe.get(rolle)
        if b is not None and not b.isChecked():
            b.setChecked(True)


class Rollbereich(QScrollArea):
    """Scrollbarer Inhalt eines Schritts. Kleine Wunschhöhe: die Seite außen soll nicht mitscrollen, nur dieser Bereich —
    die Leiste unten bleibt so immer sichtbar."""

    def __init__(self, inhalt: QWidget):
        super().__init__()
        self.setWidget(inhalt); self.setWidgetResizable(True); self.setFrameShape(QFrame.NoFrame)

    def sizeHint(self):
        return QSize(600, 220)


class AendernDialog(QDialog):
    """Stift einer Zeile: Zielordner und (bei Dateien) neuen Namen ändern. Prüft über das Fenster, bevor er schließt."""

    def __init__(self, fenster: "AufraeumFenster", i: int, ziele: list):
        super().__init__(fenster)
        self.f, self.i = fenster, i
        e = fenster.eintraege[i]
        self.mail = "uid" in e
        self.setWindowTitle("Ziel oder Name ändern")
        self.setMinimumWidth(520)
        v = QVBoxLayout(self)
        v.addWidget(_label(e.get("betreff") or e["pfad"] if self.mail else e["pfad"], "betreff"))
        g = QGridLayout(); g.setHorizontalSpacing(10); g.setVerticalSpacing(8)
        self.ordner = QComboBox(); self.ordner.setEditable(True)
        self.ordner.addItems(ziele)
        self.ordner.setEditText(e.get("ordner_ungueltig") or e.get("ordner") or "")
        self.ordner.setToolTip("Ordner im Postfach, Ebenen mit „/“." if self.mail else "Ordner im Startordner, Ebenen mit „/“ — leer = oberste Ebene.")
        g.addWidget(QLabel("Zielordner:"), 0, 0); g.addWidget(self.ordner, 0, 1)
        self.name = QLineEdit()
        if not self.mail:
            stamm = Path(e["pfad"]).stem if Path(e["pfad"]).suffix else Path(e["pfad"]).name
            self.name.setText(e.get("name_ungueltig") or e.get("name") or "")
            self.name.setPlaceholderText(f"(bleibt „{stamm}“)")
            endung = Path(e["pfad"]).suffix if Path(e["pfad"]).stem else ""
            zeile = QHBoxLayout(); zeile.addWidget(self.name, 1)
            if endung:
                zeile.addWidget(_klein(endung))
            g.addWidget(QLabel("Neuer Name:"), 1, 0); g.addLayout(zeile, 1, 1)
        v.addLayout(g)
        self.fehler = _label("", wrap=True); ton(self.fehler, ROT); v.addWidget(self.fehler)
        knoepfe = QDialogButtonBox(QDialogButtonBox.Cancel | QDialogButtonBox.Ok)
        knoepfe.button(QDialogButtonBox.Ok).setText("Übernehmen"); knoepfe.button(QDialogButtonBox.Cancel).setText("Abbrechen")
        knoepfe.accepted.connect(self.uebernehmen); knoepfe.rejected.connect(self.reject)
        v.addWidget(knoepfe)

    def uebernehmen(self):
        """Erst beide Angaben prüfen, dann übernehmen — nichts halb geändert."""
        e = self.f.eintraege[self.i]
        if not self.mail and self.name.text().strip():
            endung = Path(e["pfad"]).suffix if Path(e["pfad"]).stem else ""
            if af.name_normalisieren(self.name.text().strip(), endung) is None:
                self.fehler.setText(UNGUELTIG_NAME); return
        fehler = self.f.ziel_setzen(self.i, self.ordner.currentText(), neu_aufbauen=False)
        if not fehler and not self.mail:
            fehler = self.f.name_setzen(self.i, self.name.text(), neu_aufbauen=False)
        if fehler:
            self.fehler.setText(fehler); return
        self.accept()


class VorschlagZeile(QFrame):
    """Eine Datei bzw. Mail im Vorschlag: Häkchen „ausführen“, links alter Pfad und „neuer Name“ (bzw. Betreff, Absender, Datum),
    rechts Ziel mit Begründung (unklar: Auswahl „— Ordner wählen —“), Stift zum Ändern (Doppelklick geht auch)."""

    def __init__(self, fenster: "AufraeumFenster", i: int, ziele: list):
        super().__init__()
        self.setObjectName("vzeile")
        self.f, self.i = fenster, i
        e = fenster.eintraege[i]
        self.mail = "uid" in e
        h = QHBoxLayout(self); h.setContentsMargins(14, 9, 14, 9); h.setSpacing(10)
        self.an = QCheckBox(); self.an.setToolTip("ausführen — aus: mit diesem Eintrag passiert nichts")
        self.an.clicked.connect(lambda c: fenster.zeile_an(self.i, c))
        h.addWidget(self.an, 0, Qt.AlignTop)
        links = QVBoxLayout(); links.setSpacing(3)
        self.name_haken = None
        if self.mail:
            self.titel = _label(e.get("betreff") or "(ohne Betreff)", "betreff")
            d = _iso(e.get("datum"))
            self.unter = _klein(" · ".join(x for x in (absender_kurz(e.get("absender") or ""), f"{d:%d.%m.}" if d else "") if x))
            links.addWidget(self.titel); links.addWidget(self.unter)
        else:
            self.titel = _label(e["pfad"], "altpfad"); self.titel.setFont(_mono()); ton(self.titel, GRAU)
            links.addWidget(self.titel)
            z = QHBoxLayout(); z.setSpacing(6)
            self.name_text = _klein("neuer Name:")
            self.name_haken = QCheckBox(); self.name_haken.setObjectName("neuername")
            self.name_haken.clicked.connect(lambda c: fenster.name_an(self.i, c))
            z.addWidget(self.name_text); z.addWidget(self.name_haken, 1)
            links.addLayout(z)
        links.addStretch()
        rechts = QVBoxLayout(); rechts.setSpacing(2)
        self.ziel_wahl = None
        if e.get("status") in ("unklar", "fehler") and not e.get("ordner"):
            self.ziel_wahl = QComboBox(); self.ziel_wahl.addItem("— Ordner wählen —", None)
            for z_ in ziele:
                self.ziel_wahl.addItem(z_, z_)
            self.ziel_wahl.setSizeAdjustPolicy(QComboBox.AdjustToContents)
            self.ziel_wahl.activated.connect(self._gewaehlt)
            zz = QHBoxLayout(); zz.addWidget(self.ziel_wahl); zz.addStretch(); rechts.addLayout(zz)
        else:
            self.ziel = _label("", rich=True); rechts.addWidget(self.ziel)
        self.grund = _klein(); rechts.addWidget(self.grund); rechts.addStretch()
        self.stift = QToolButton(); self.stift.setObjectName("stift"); self.stift.setCursor(Qt.PointingHandCursor)
        self.stift.setIcon(symbol("stift", "leise", 16)); self.stift.setIconSize(QSize(16, 16))
        self.stift.setToolTip("Ziel oder Name ändern"); self.stift.clicked.connect(lambda: fenster.zeile_aendern(self.i))
        for spalte, anteil in ((links, 100), (rechts, 115)):            # feste Anteile wie im Klick-Dummy (1fr : 1,15fr)
            w = QWidget(); w.setLayout(spalte); spalte.setContentsMargins(0, 0, 0, 0)
            w.setSizePolicy(QSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred))
            h.addWidget(w, anteil)
        h.addWidget(self.stift, 0, Qt.AlignTop)
        self.setToolTip(self._details(e))
        self.auffrischen()

    def _gewaehlt(self, k: int):
        o = self.ziel_wahl.itemData(k)
        if o:
            fehler = self.f.ziel_setzen(self.i, o)
            if fehler:
                self.f._meldung(fehler, ROT)  # noqa: SLF001

    @staticmethod
    def _details(e: dict) -> str:
        if "uid" in e:
            return (f"{e.get('betreff') or '(ohne Betreff)'}\nVon: {e.get('absender') or ''}\n{(e.get('datum') or '')[:16].replace('T', ' ')}, "
                    f"{af.groesse_text(e.get('groesse') or 0)} · liegt in „{pf.ordner_titel(e.get('liegt_in') or '')}“"
                    + (f"\nAnhänge: {'; '.join(e['anhaenge'][:8])}" if e.get("anhaenge") else "")
                    + (f"\nGleiche Mail: {e['gleich_wie']}" if e.get("gleich_wie") else "")
                    + (f"\n\nGelesen:\n{e['text'][:300]}" if e.get("text") else ""))
        datum = datetime.fromtimestamp(e.get("geaendert") or 0).strftime("%d.%m.%Y")
        return (f"{e['pfad']}\n{e.get('art', '')}, {af.groesse_text(e.get('groesse') or 0)}, geändert am {datum}"
                + (f"\nGleiche Datei: {e['gleich_wie']}" if e.get("gleich_wie") else "")
                + (f"\n\nGelesen:\n{e['text'][:300]}" if e.get("text") else ""))

    def auffrischen(self):
        e = self.f.eintraege[self.i]
        self.an.setChecked(af.zeile_aktiv(e))
        self.an.setEnabled(af.zeile_waehlbar(e) or af.zeile_aktiv(e))
        if self.name_haken is not None:
            endung = Path(e["pfad"]).suffix if Path(e["pfad"]).stem else ""
            name = e.get("name_ungueltig") or e.get("name") or ""
            sichtbar = bool(name)
            self.name_text.setVisible(sichtbar); self.name_haken.setVisible(sichtbar)
            if sichtbar:
                self.name_haken.setText(f"{name}{endung}")
                self.name_haken.setChecked(bool(e.get("umbenennen")) and not e.get("name_ungueltig"))
                self.name_haken.setEnabled(af.kann_setzen(e, "umbenennen") and (af.zeile_aktiv(e) or e.get("status") == "bleibt"))
                self.name_haken.setToolTip(UNGUELTIG_NAME if e.get("name_ungueltig") else "Neuen Namen übernehmen (die Endung bleibt)")
        if self.ziel_wahl is None:
            if e.get("ordner_ungueltig"):
                self.ziel.setText(f"→ <b>{_h(e['ordner_ungueltig'])}</b>"); ton(self.ziel, ROT)
            else:
                o = e.get("ordner") or ""
                if not self.mail and not o:
                    o = f"(oberste Ebene von „{self.f.wurzel.name if self.f.wurzel else ''}“)"
                if af.zeile_aktiv(e) and not e.get("verschieben"):
                    o = f"bleibt in „{af.liegt_in(e) or (self.f.wurzel.name if self.f.wurzel else '')}“"
                self.ziel.setText(f"→ <b>{_h(o)}</b>")
                if self.ziel.property("ton") is not None:
                    self.ziel.setProperty("ton", None); _polieren(self.ziel)
        grund = e.get("ordner_grund") if e.get("ordner_ungueltig") else e.get("grund") or ""
        if e.get("status") == "bleibt":
            grund = grund or "liegt schon richtig"
        self.grund.setText(grund)
        self.grund.setVisible(bool(grund))

    def mouseDoubleClickEvent(self, ev):
        self.f.zeile_aendern(self.i)
        super().mouseDoubleClickEvent(ev)


# ---------------------------------------------------------------- ① Konto (Postfach)

class KontoFormular(QWidget):
    """Postfach verbinden: Anbieter-Kacheln, je Anbieter eine nummerierte Anleitung und die Felder, rechts „Prüfen und verbinden“
    (meldet sich einmal an und liest die Ordnerliste — erst dann landet das Konto in der Liste, das Geheimnis im Schlüsselbund).
    Outlook: Anmeldung im Browser bei Microsoft. Auch zum Ändern eines Kontos (Passwort erneuern, neu anmelden …)."""

    def __init__(self, fenster: "AufraeumFenster"):
        super().__init__()
        self.fenster, self.konto_alt, self.ergebnis = fenster, None, None
        self._abbruch = threading.Event()
        self.bote = AufraeumBote(self); self.bote.erledigt.connect(lambda f: f())
        v = QVBoxLayout(self); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(14)
        k1, k1v = _karte()
        self.form_titel = _titel("Postfach verbinden"); k1v.addWidget(self.form_titel)
        k1v.addWidget(_klein("Welcher Anbieter? Die Zugangsdaten liegen danach nur im Schlüsselbund dieses Macs."))
        reihe = QHBoxLayout(); reihe.setSpacing(10)
        self.kacheln: dict = {}
        for k, a in pf.ANBIETER.items():
            c = Klickbar("anbieterkachel")
            cv = QVBoxLayout(c); cv.setContentsMargins(12, 12, 12, 12); cv.setSpacing(3)
            n = _label(KACHEL_TITEL.get(k, a["name"]), "anbietername", wrap=False); n.setAttribute(Qt.WA_TransparentForMouseEvents)
            t = _klein(a["kurz"]); t.setAttribute(Qt.WA_TransparentForMouseEvents)
            cv.addWidget(n); cv.addWidget(t)
            c.geklickt.connect(lambda k=k: self.anbieter_setzen(k))
            reihe.addWidget(c, 1); self.kacheln[k] = c
        k1v.addSpacing(4); k1v.addLayout(reihe)
        v.addWidget(k1)

        zwei = QHBoxLayout(); zwei.setSpacing(16); fenster._zwei.append(zwei)
        k2, k2v = _karte(8)
        self.anb_titel = _titel(""); k2v.addWidget(self.anb_titel)
        self.anleitung = QVBoxLayout(); self.anleitung.setSpacing(6); k2v.addLayout(self.anleitung)
        g = QGridLayout(); g.setHorizontalSpacing(10); g.setVerticalSpacing(8)
        self.adresse = QLineEdit(); self.adresse.setPlaceholderText("name@icloud.com")
        self.passwort = QLineEdit(); self.passwort.setEchoMode(QLineEdit.Password)
        self.host = QLineEdit(); self.host.setPlaceholderText("imap.beispiel.de")
        self.port = QSpinBox(); self.port.setRange(1, 65535); self.port.setValue(993)
        kein_wischen(self.port)
        self.sicherheit = QComboBox(); self.sicherheit.addItem("SSL/TLS (meist Port 993)", "ssl"); self.sicherheit.addItem("STARTTLS (meist 143)", "starttls")
        self.benutzer = QLineEdit(); self.benutzer.setPlaceholderText("(wie die Adresse)")
        self.client_id = QLineEdit(); self.client_id.setPlaceholderText("z. B. 1a2b3c4d-… (siehe README)")
        self.adresse_titel, self.passwort_titel = QLabel("E-Mail"), QLabel("Passwort")
        self.host_titel, self.port_titel = QLabel("Server"), QLabel("Port")
        self.sicherheit_titel, self.benutzer_titel = QLabel("Verschlüsselung"), QLabel("Benutzername")
        self.client_titel = QLabel("Client-ID")
        g.addWidget(self.adresse_titel, 0, 0); g.addWidget(self.adresse, 0, 1); g.addWidget(self.passwort_titel, 0, 2); g.addWidget(self.passwort, 0, 3)
        g.addWidget(self.host_titel, 1, 0); g.addWidget(self.host, 1, 1); g.addWidget(self.port_titel, 1, 2); g.addWidget(self.port, 1, 3)
        g.addWidget(self.sicherheit_titel, 2, 0); g.addWidget(self.sicherheit, 2, 1); g.addWidget(self.benutzer_titel, 2, 2); g.addWidget(self.benutzer, 2, 3)
        g.addWidget(self.client_titel, 3, 0); g.addWidget(self.client_id, 3, 1, 1, 3)
        g.setColumnStretch(1, 1); g.setColumnStretch(3, 1)
        k2v.addSpacing(4); k2v.addLayout(g)
        self.hinweis = _klein(rich=True); self.hinweis.setOpenExternalLinks(True); k2v.addWidget(self.hinweis)
        zwei.addWidget(k2, 135, Qt.AlignTop)

        k3, k3v = _karte(8)
        k3v.addWidget(_titel("Prüfen"))
        k3v.addWidget(_klein("„Prüfen und verbinden“ meldet sich einmal an und liest die Ordner. Es wird nichts verändert und keine Mail "
                             "als gelesen markiert."))
        z = QHBoxLayout()
        self.ok_knopf = QPushButton("Prüfen und verbinden"); primaer(self.ok_knopf); self.ok_knopf.clicked.connect(self.pruefen)
        self.abbruch_knopf = _link("Abbrechen", self.abbrechen); self.abbruch_knopf.hide()
        z.addWidget(self.ok_knopf); z.addSpacing(10); z.addWidget(self.abbruch_knopf); z.addStretch()
        k3v.addLayout(z)
        self.status = _label(""); ton(self.status, GRAU); self.status.hide(); k3v.addWidget(self.status)
        zwei.addWidget(k3, 100, Qt.AlignTop)
        v.addLayout(zwei)
        self._anbieter = "icloud"
        self.anbieter_setzen("icloud")

    # ---- Anbieter
    def anbieter(self) -> str:
        return self._anbieter

    def anbieter_setzen(self, k: str) -> None:
        if k not in pf.ANBIETER:
            return
        self._anbieter = k
        a = pf.ANBIETER[k]
        for kk, c in self.kacheln.items():
            c.an(kk == k)
        oauth, anders = a["anmeldung"] == "oauth", k == "anders"
        self.anb_titel.setText(KARTEN_TITEL.get(k, a["name"]))
        _leeren(self.anleitung)
        for n, schritt in enumerate(a.get("anleitung") or [], 1):
            zeile = QHBoxLayout(); zeile.setSpacing(8)
            nr = QLabel(str(n)); nr.setObjectName("nummer"); nr.setFixedSize(22, 22); nr.setAlignment(Qt.AlignCenter)
            t = _label(schritt, rich=True); t.setOpenExternalLinks(True)
            zeile.addWidget(nr, 0, Qt.AlignTop); zeile.addWidget(t, 1)
            self.anleitung.addLayout(zeile)
        for w, sichtbar in (((self.passwort_titel, self.passwort), not oauth), ((self.host_titel, self.host, self.port_titel, self.port), anders),
                            ((self.sicherheit_titel, self.sicherheit, self.benutzer_titel, self.benutzer), anders),
                            ((self.client_titel, self.client_id), oauth)):
            for x in w:
                x.setVisible(sichtbar)
        self.passwort_titel.setText(a.get("passwort_titel", "Passwort"))
        self.adresse.setPlaceholderText({"icloud": "name@icloud.com", "webde": "name@web.de", "gmail": "name@gmail.com",
                                         "outlook": "name@outlook.de"}.get(k, "name@beispiel.de"))
        self.passwort.setPlaceholderText("leer lassen = gespeichertes Passwort behalten" if self.konto_alt and
                                         self.konto_alt.get("anbieter") == k else
                                         {"icloud": "xxxx-xxxx-xxxx-xxxx", "gmail": "xxxx xxxx xxxx xxxx"}.get(k, ""))
        self.hinweis.setText(a.get("hinweis") or ""); self.hinweis.setVisible(bool(a.get("hinweis")))
        self.ok_knopf.setText(("Bei Microsoft anmelden und " + ("speichern" if self.konto_alt else "verbinden")) if oauth else
                              ("Prüfen und speichern" if self.konto_alt else "Prüfen und verbinden"))

    def bearbeiten(self, konto: dict | None) -> None:
        """Konto ändern (vorbelegt) bzw. mit None ein neues verbinden."""
        self.konto_alt, self.ergebnis = konto, None
        self.form_titel.setText("Postfach ändern" if konto else ("Weiteres Postfach verbinden" if self.fenster.konten else "Postfach verbinden"))
        for f_ in (self.adresse, self.passwort, self.host, self.benutzer, self.client_id):
            f_.clear()
        self.port.setValue(993); self.sicherheit.setCurrentIndex(0)
        if konto:
            self.adresse.setText(konto.get("adresse") or "")
            if konto.get("benutzer") and konto.get("benutzer") != konto.get("adresse"):
                self.benutzer.setText(konto["benutzer"])
            self.host.setText(konto.get("host") or ""); self.port.setValue(int(konto.get("port") or 993))
            self.sicherheit.setCurrentIndex(max(0, self.sicherheit.findData(konto.get("sicherheit"))))
            self.client_id.setText(konto.get("client_id") or "")
        self.abbruch_knopf.setVisible(bool(konto))
        self._status("")
        self.anbieter_setzen((konto or {}).get("anbieter") or self._anbieter)

    def konto_daten(self) -> dict:
        d = {"anbieter": self._anbieter, "adresse": self.adresse.text(), "benutzer": self.benutzer.text(), "host": self.host.text(),
             "port": self.port.value(), "sicherheit": self.sicherheit.currentData(), "client_id": self.client_id.text()}
        if self.konto_alt:
            d["id"] = self.konto_alt["id"]
        return d

    def _status(self, text: str, farbe: str = GRAU) -> None:
        self.status.setText(text); ton(self.status, farbe); self.status.setVisible(bool(text))

    def pruefen(self):
        try:
            konto = pf.konto_ordnen(self.konto_daten())
        except pf.PostfachFehler as ex:
            self._status(str(ex), ROT); return
        oauth = konto["anmeldung"] == "oauth"
        pw = pf.geheimnis_ordnen(konto["anbieter"], self.passwort.text())
        behalten = bool(self.konto_alt) and not oauth and not pw and self.konto_alt.get("anbieter") == konto["anbieter"]
        if not oauth and not pw and not behalten:
            self._status("Bitte das Passwort eintragen.", ROT); return
        f = self.fenster
        self._abbruch.clear()
        self.ok_knopf.setEnabled(False); self.abbruch_knopf.setVisible(True)
        self._status("Browser geöffnet — bitte bei Microsoft anmelden und zustimmen. Danach geht es hier von selbst weiter …" if oauth
                     else "Verbinde und melde an …")

        def arbeit():
            token = None
            if oauth:
                token = f.ms_anmelden(konto["client_id"], konto["adresse"], abbruch=self._abbruch)
                if not token.get("refresh_token"):
                    raise pf.PostfachFehler("Microsoft hat keinen Erneuerungsschlüssel geschickt (Berechtigung „offline_access“ fehlt?).")
                p = pf.verbinden(konto, f.sb, oeffnen=f.imap_oeffnen, zugang=token["access_token"])
            else:
                p = pf.verbinden(konto, f.sb, oeffnen=f.imap_oeffnen, zugang=pw or None)
            try:
                n = len([o for o in p.ordner() if o["waehlbar"]])
            finally:
                p.abmelden()
            return konto, (token["refresh_token"] if oauth else pw), n, token

        def lauf():
            try:
                erg, fehler = arbeit(), None
            except Exception as ex:  # noqa: BLE001
                erg, fehler = None, ex
            self.bote.erledigt.emit(lambda: self._fertig(erg, fehler, pw))
        threading.Thread(target=lauf, daemon=True).start()

    def _fertig(self, erg, fehler, pw):
        self.ok_knopf.setEnabled(True); self.abbruch_knopf.setVisible(bool(self.konto_alt))
        if fehler is not None:
            self._status(sbund.bereinigen(fehler, pw or self.passwort.text()), ROT); return
        konto, geheim, n, token = erg
        try:
            if geheim:
                pf.konto_hinzufuegen(self.fenster.pf_prot, konto, self.fenster.sb, geheim)
            else:
                pf.konten_speichern(self.fenster.pf_prot, [x for x in pf.konten_laden(self.fenster.pf_prot) if x["id"] != konto["id"]] + [konto])
        except (pf.PostfachFehler, sbund.SchluesselbundFehler, OSError) as ex:
            self._status(f"Speichern ging nicht: {ex}", ROT); return
        if token:
            pf._TOKENS[konto["id"]] = {"access_token": token["access_token"], "laeuft_ab": token["laeuft_ab"]}  # noqa: SLF001
        ergebnis = {**konto, "ordner_anzahl": n}
        self.bearbeiten(None)                             # Formular leer für ein weiteres Postfach (Passwort ist schon weg)
        self.ergebnis = ergebnis
        self.fenster._konto_hinzugefuegt(ergebnis)  # noqa: SLF001

    def abbrechen(self):
        """Wartende Microsoft-Anmeldung abbrechen bzw. „Ändern“ verlassen."""
        self._abbruch.set()
        self.ok_knopf.setEnabled(True)
        self.bearbeiten(None)


# ---------------------------------------------------------------- Das Fenster

class AufraeumFenster(QWidget):
    """engine_holen() → laufende Engine oder None. protokoll_ordner: Protokolle der Läufe, die Auswahl je Startordner und der
    zuletzt erstellte Vorschlag (Postfach: Unterordner „postfach“ mit Konten ohne Geheimnisse, Vorschlag und Läufen).
    Für Tests: schluesselbund, imap_oeffnen(konto) → imaplib-Objekt, ms_anmelden(client_id, adresse, abbruch=…), ms_post.
    `untertitel_neu` meldet den Untertitel der Seite je Quelle (app.py setzt ihn unter den Titel „Aufräumen“)."""
    untertitel_neu = Signal(str)

    def __init__(self, engine_holen, protokoll_ordner: Path | None = None, schluesselbund=None, imap_oeffnen=None, ms_anmelden=None,
                 ms_post=None):
        super().__init__()
        self.engine_holen = engine_holen
        self.prot = Path(protokoll_ordner or einstellungen.ORDNER / "aufraeumen")
        self.pf_prot = self.prot / "postfach"
        self.sb = schluesselbund or sbund.standard()
        self.imap_oeffnen, self.ms_post = imap_oeffnen, ms_post
        self.ms_anmelden = ms_anmelden or microsoft.anmelden
        self.wurzel: Path | None = None
        self._eintraege: dict = {ORDNER: [], POSTFACH: []}
        self.vorhanden: list = []
        self.frueher = {"quellen": [], "befuellt": []}
        self.vorschlag_auswahl = af.auswahl_ordnen({})    # womit der Vorschlag gemacht wurde (gilt fürs Ausführen)
        self.lauf = None                                  # Vorschlagslauf (Dateien oder Mails)
        self.arbeit: str | None = None                    # andere Hintergrundarbeit (Ordner laden, Mails verschieben …)
        self.quelle = ORDNER
        self.kachel = {ORDNER: "alle", POSTFACH: "alle"}
        self.schritt = {ORDNER: 0, POSTFACH: 0}
        self._ergebnis: dict = {ORDNER: None, POSTFACH: None}
        self._fertig_gelaufen = {ORDNER: False, POSTFACH: False}
        self.konten = pf.konten_laden(self.pf_prot)
        self.konto_id: str | None = None
        self.pf_ordner: list = []
        self.pf_anzahl: dict = {}
        self.pf_quelle: str | None = None
        self.pf_tage_wert = 90
        self.pf_zahl = None                               # Mails, die „Vorschlag erstellen“ lesen würde (None = unbekannt)
        self.pf_zaehlt = False
        self._zaehl_nr = 0
        self.pf_meta: dict = {}                           # womit der Mail-Vorschlag gemacht wurde
        self.pf_vorhanden: list = []
        self.pf_archiv: Path | None = None
        self._zahlen: dict = {}
        self._zeilen: dict = {}
        self._symbole: list = []
        self._symbole_geplant = False
        self._zwei: list = []                             # zwei Spalten je Schritt — im schmalen Fenster untereinander
        self._modell_bereit = None
        self._modell_prueft = False
        self._lauf_beginn = 0.0
        self._baum_fuellen = False
        self._ordner_laden_lassen = False
        self.bote = AufraeumBote(self)
        self.bote.stand.connect(self._stand); self.bote.eintrag.connect(self._eintrag); self.bote.fertig.connect(self._fertig)
        self.bote.erledigt.connect(lambda f: f())
        self._gruppen_uhr = QTimer(self); self._gruppen_uhr.setSingleShot(True); self._gruppen_uhr.setInterval(250)
        self._gruppen_uhr.timeout.connect(self._gruppen_aufbauen)
        self._zaehl_uhr = QTimer(self); self._zaehl_uhr.setSingleShot(True); self._zaehl_uhr.setInterval(400)
        self._zaehl_uhr.timeout.connect(self._mails_zaehlen)
        self._modell_uhr = QTimer(self); self._modell_uhr.setInterval(3000); self._modell_uhr.timeout.connect(self._modell_pruefen)

        lay = QVBoxLayout(self); lay.setContentsMargins(0, 0, 0, 0); lay.setSpacing(12)
        # Quelle
        self.quell_leiste = QFrame(); self.quell_leiste.setObjectName("quellleiste")
        qh = QHBoxLayout(self.quell_leiste); qh.setContentsMargins(3, 3, 3, 3); qh.setSpacing(3)
        self.quelle_gruppe = QButtonGroup(self); self.quelle_gruppe.setExclusive(True)
        self.quelle_knoepfe: dict = {}
        for k, t, sym in ((ORDNER, "Ordner auf dem Mac", "aufraeumen"), (POSTFACH, "Postfach", "mail")):
            b = QPushButton(t); b.setCheckable(True); b.setProperty("quelle", k); b.setCursor(Qt.PointingHandCursor)
            self._symbol_knopf(b, sym)
            self.quelle_gruppe.addButton(b); self.quelle_knoepfe[k] = b; qh.addWidget(b)
        qh.addStretch()
        self.quelle_gruppe.buttonClicked.connect(lambda b: self.quelle_setzen(b.property("quelle")))
        lay.addWidget(self.quell_leiste)
        # Schritte
        self.schritt_leisten = {q: Schrittleiste(SCHRITTE[q]) for q in (ORDNER, POSTFACH)}
        for q, s in self.schritt_leisten.items():
            s.gewaehlt.connect(lambda nr: self.schritt_setzen(nr, laden=True))
            lay.addWidget(s)
        self.stand_text = _label(""); self.stand_text.hide()
        lay.addWidget(self.stand_text)
        # Seiten
        self.stapel = QStackedWidget()
        self.seiten_index: dict = {}
        for name, bauen in (("ordner_auswahl", self._seite_ordner_auswahl), ("konto", self._seite_konto),
                            ("mail_auswahl", self._seite_mail_auswahl), ("vorschlag", self._seite_vorschlag),
                            ("erledigt", self._seite_erledigt)):
            self.seiten_index[name] = self.stapel.addWidget(bauen())
        lay.addWidget(self.stapel, 1)

        self._aufgebaut = True
        self._ordner_einstellung_laden()
        self._vorschlag_laden()
        self._postfach_einstellung_laden()
        self._postfach_vorschlag_laden()
        e = self._pf_einstellung()
        quelle = e.get("quelle") if e.get("quelle") in (ORDNER, POSTFACH) else ORDNER
        self.schritt[ORDNER] = 1 if self._eintraege[ORDNER] else 0
        self.schritt[POSTFACH] = 2 if self._eintraege[POSTFACH] else (1 if self._konto() else 0)
        self.quelle = quelle
        self._quelle_anzeigen(laden=False)                  # beim App-Start nichts übers Netz — erst auf Knopfdruck

    # ---------- Eintraege je Quelle ----------
    @property
    def eintraege(self) -> list:
        return self._eintraege[self.quelle]

    @eintraege.setter
    def eintraege(self, wert: list) -> None:
        self._eintraege[self.quelle] = wert

    @property
    def start_knopf(self) -> QPushButton:
        return self.p_start_knopf if self.quelle == POSTFACH else self.o_start_knopf

    def untertitel(self) -> str:
        return UNTERTITEL[self.quelle]

    def _prot_aktuell(self) -> Path:
        return self.pf_prot if self.quelle == POSTFACH else self.prot

    def _vh(self) -> list:
        return self.pf_vorhanden if self.quelle == POSTFACH else self.vorhanden

    # ---------- Symbole (folgen dem Modus hell/dunkel) ----------
    def _symbol_knopf(self, knopf, name: str, farbe: str = "leise", groesse: int = 16):
        self._symbole.append((knopf, name, farbe, groesse))
        knopf.setIcon(symbol(name, farbe, groesse)); knopf.setIconSize(QSize(groesse, groesse))
        return knopf

    def _symbol_label(self, name: str, farbe: str = "leise", groesse: int = 16) -> QLabel:
        lab = QLabel(); lab.setFixedSize(groesse, groesse)
        self._symbole.append((lab, name, farbe, groesse))
        lab.setPixmap(symbol(name, farbe, groesse).pixmap(groesse, groesse))
        return lab

    def _symbole_auffrischen(self):
        self._symbole_geplant = False
        for w, name, farbe, groesse in self._symbole:
            try:
                if isinstance(w, QLabel):
                    w.setPixmap(symbol(name, farbe, groesse).pixmap(groesse, groesse))
                else:
                    w.setIcon(symbol(name, farbe, groesse))
            except RuntimeError:
                pass
        if self.stapel.currentIndex() == self.seiten_index.get("vorschlag"):
            self._gruppen_aufbauen()                       # Stifte der Zeilen neu zeichnen

    def changeEvent(self, ev):
        super().changeEvent(ev)
        if ev.type() in (QEvent.PaletteChange, QEvent.StyleChange) and getattr(self, "_aufgebaut", False) and not self._symbole_geplant:
            self._symbole_geplant = True
            QTimer.singleShot(0, self._symbole_auffrischen)

    def _sicher(self, texte) -> QWidget:
        w = QWidget(); fl = FlussLayout(w, 6)
        for t in texte:
            c = QFrame(); c.setObjectName("sicher")
            h = QHBoxLayout(c); h.setContentsMargins(9, 3, 10, 3); h.setSpacing(5)
            h.addWidget(self._symbol_label("haken", "gruen", 13)); h.addWidget(QLabel(t))
            fl.addWidget(c)
        return w

    # ---------- Sichtbarkeit: Modellzustand im Hintergrund prüfen ----------
    def showEvent(self, ev):
        super().showEvent(ev)
        self._modell_uhr.start(); self._modell_pruefen()
        if self.quelle == POSTFACH and SCHRITT_SEITEN[POSTFACH][self.schritt[POSTFACH]] == "mail_auswahl":
            self._mail_auswahl_zeigen(laden=True)

    def hideEvent(self, ev):
        super().hideEvent(ev)
        self._modell_uhr.stop()

    def _modell_pruefen(self):
        """Läuft das Modell? (HTTP an llama-server — deshalb im Hintergrund, nie im Oberflächen-Thread.)"""
        if self._modell_prueft:
            return
        self._modell_prueft = True
        holen = self.engine_holen

        def lauf():
            try:
                e = holen()
                ok = bool(e) and bool(e.bereit())
            except Exception:  # noqa: BLE001
                ok = False
            self.bote.erledigt.emit(lambda: self._modell_stand(ok))
        threading.Thread(target=lauf, daemon=True).start()

    def _modell_stand(self, ok: bool):
        self._modell_prueft = False
        if ok != self._modell_bereit:
            self._modell_bereit = ok
            self._knoepfe()

    # ---------- Aufbau der Seiten ----------
    def _seite(self, inhalt: QWidget, leiste: QWidget | None) -> QWidget:
        inhalt.setObjectName("seite")
        s = QWidget(); v = QVBoxLayout(s); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(0)
        v.addWidget(Rollbereich(inhalt), 1)
        if leiste is not None:
            v.addWidget(leiste)
        return s

    def _leiste(self) -> tuple[QFrame, QHBoxLayout]:
        f = QFrame(); f.setObjectName("unten")
        h = QHBoxLayout(f); h.setContentsMargins(0, 12, 0, 2); h.setSpacing(14)
        return f, h

    def _seite_ordner_auswahl(self) -> QWidget:
        inhalt = QWidget(); aussen = QVBoxLayout(inhalt); aussen.setContentsMargins(0, 0, 0, 12)
        zwei = QHBoxLayout(); zwei.setSpacing(16); self._zwei.append(zwei)
        links, lv = _karte(8)
        kopf = QHBoxLayout(); kopf.setSpacing(10)
        kopf.addWidget(_titel("Startordner"))
        self.ordner_text = _label("noch keiner", "pfad", wrap=False); self.ordner_text.setFont(_mono())
        self.ordner_knopf = QPushButton("Startordner wählen …"); self.ordner_knopf.clicked.connect(self.ordner_waehlen)
        kopf.addWidget(self.ordner_text); kopf.addWidget(self.ordner_knopf); kopf.addStretch()
        lv.addLayout(kopf)
        lv.addWidget(_klein("Für jeden Ordner eine Rolle: <b>Aufräumen</b> = diese Dateien werden einsortiert · <b>Ablage</b> = hierhin "
                            "darf einsortiert werden · <b>Nicht anfassen</b> = die KI sieht ihn gar nicht.", rich=True))
        self.auswahl_baum = QTreeWidget(); self.auswahl_baum.setObjectName("rollenbaum")
        self.auswahl_baum.setColumnCount(3); self.auswahl_baum.setHeaderLabels(["ORDNER", "DATEIEN", "ROLLE"])
        k = self.auswahl_baum.header(); k.setStretchLastSection(False); k.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        k.setSectionResizeMode(AW_NAME, QHeaderView.Stretch)
        k.setSectionResizeMode(AW_DATEIEN, QHeaderView.ResizeToContents); k.setSectionResizeMode(AW_ROLLE, QHeaderView.ResizeToContents)
        self.auswahl_baum.headerItem().setTextAlignment(AW_DATEIEN, Qt.AlignRight | Qt.AlignVCenter)
        self.auswahl_baum.setSelectionMode(QTreeWidget.NoSelection); self.auswahl_baum.setFocusPolicy(Qt.NoFocus)
        self.auswahl_baum.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.auswahl_baum.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.auswahl_baum.setIndentation(16); self.auswahl_baum.setUniformRowHeights(False); self.auswahl_baum.setWordWrap(True)
        self.auswahl_baum.itemExpanded.connect(self._aufgeklappt)
        self.auswahl_baum.itemCollapsed.connect(lambda _it: self._baum_hoehe())
        self.auswahl_baum.setFixedHeight(40)
        lv.addWidget(self.auswahl_baum)
        self.baum_leer = _klein("Noch kein Startordner gewählt — z. B. Dokumente, Downloads oder ein Ordner in iCloud Drive. "
                                "Zum Ausprobieren erst eine Kopie nehmen.")
        lv.addWidget(self.baum_leer)
        self.zusammen = _label("", "zusammen", rich=True); self.zusammen.hide()
        lv.addWidget(self.zusammen)
        zwei.addWidget(links, 135, Qt.AlignTop)

        rechts, rv = _karte(8)
        rv.addWidget(_titel("So läuft es ab"))
        rv.addWidget(_label("1. Die KI liest jede Datei (Name, Datum, bei PDFs und Bildern auch den Text).<br>"
                            "2. Sie schlägt einen Ablage-Ordner und einen besseren Namen vor — mit Begründung.<br>"
                            "3. Du prüfst, änderst und führst aus. Erst dann wird etwas verschoben.", rich=True))
        rv.addWidget(self._sicher(("nie löschen", "nie überschreiben", "jeder Lauf rückgängig", "bleibt auf diesem Mac")))
        self.genauer_knopf = _link("Genauer einstellen ›", lambda: self._genauer(self.genauer_box, self.genauer_knopf))
        zg = QHBoxLayout(); zg.addWidget(self.genauer_knopf); zg.addStretch(); rv.addLayout(zg)
        self.genauer_box = QWidget(); gv = QVBoxLayout(self.genauer_box); gv.setContentsMargins(0, 0, 0, 0); gv.setSpacing(6)
        self.inhalt = QCheckBox("Inhalt lesen (genauer, langsamer)"); self.inhalt.setChecked(True)
        self.inhalt.setToolTip("Aus: nur nach Name, Typ und Datum einordnen — viel schneller, aber ungenauer.")
        self.unterordner = QCheckBox("Unterordner der Aufräumen-Ordner einbeziehen"); self.unterordner.setChecked(True)
        self.seiten = QSpinBox(); self.seiten.setRange(1, 10); self.seiten.setValue(2)
        kein_wischen(self.seiten)
        self.seiten.setToolTip("So viele Seiten liest die App je PDF (Textebene bzw. Texterkennung).")
        self.max_dateien = QSpinBox(); self.max_dateien.setRange(1, 5000); self.max_dateien.setValue(300); self.max_dateien.setSingleStep(50)
        kein_wischen(self.max_dateien)
        self.max_dateien.setToolTip("Gilt nur für die Dateien, die aufgeräumt werden. Die KI braucht je Datei einige Sekunden.")
        gv.addWidget(self.inhalt); gv.addWidget(self.unterordner)
        z = QHBoxLayout(); z.setSpacing(6)
        z.addWidget(QLabel("PDF: erste")); z.addWidget(self.seiten); z.addWidget(QLabel("Seiten")); z.addSpacing(16)
        z.addWidget(QLabel("höchstens")); z.addWidget(self.max_dateien); z.addWidget(QLabel("Dateien")); z.addStretch()
        gv.addLayout(z)
        self.genauer_box.hide(); rv.addWidget(self.genauer_box)
        for w in (self.inhalt, self.unterordner):
            w.toggled.connect(lambda _c: (self._ordner_einstellung_merken(), self._auswahl_hinweis()))
        for w in (self.seiten, self.max_dateien):
            w.valueChanged.connect(lambda _v: (self._ordner_einstellung_merken(), self._auswahl_hinweis()))
        self.o_dauer = _klein(rich=True); rv.addSpacing(4); rv.addWidget(self.o_dauer)
        zwei.addWidget(rechts, 100, Qt.AlignTop)
        aussen.addLayout(zwei); aussen.addStretch()

        leiste, h = self._leiste()
        self.o_info = _label("", rich=True); ton(self.o_info, GRAU)
        self.o_grund = _label("", wrap=False); ton(self.o_grund, GELB)
        self.o_start_knopf = QPushButton("Vorschlag erstellen"); primaer(self.o_start_knopf); self.o_start_knopf.setProperty("gross", True)
        self.o_start_knopf.clicked.connect(self.vorschlag_starten)
        h.addWidget(self.o_info, 1); h.addWidget(self.o_grund); h.addWidget(self.o_start_knopf)
        return self._seite(inhalt, leiste)

    def _genauer(self, box: QWidget, knopf: QPushButton):
        box.setVisible(not box.isVisible())
        knopf.setText("Genauer einstellen ‹" if box.isVisible() else "Genauer einstellen ›")

    def _seite_konto(self) -> QWidget:
        inhalt = QWidget(); v = QVBoxLayout(inhalt); v.setContentsMargins(0, 0, 0, 12); v.setSpacing(14)
        self.konten_karte, kv = _karte(8)
        kv.addWidget(_titel("Verbundene Postfächer"))
        self.konten_box = QVBoxLayout(); self.konten_box.setSpacing(0); kv.addLayout(self.konten_box)
        v.addWidget(self.konten_karte)
        self.konto_form = KontoFormular(self)
        v.addWidget(self.konto_form)
        v.addStretch()
        return self._seite(inhalt, None)

    def _seite_mail_auswahl(self) -> QWidget:
        inhalt = QWidget(); aussen = QVBoxLayout(inhalt); aussen.setContentsMargins(0, 0, 0, 12)
        zwei = QHBoxLayout(); zwei.setSpacing(16); self._zwei.append(zwei)
        links, lv = _karte(8)
        kr = QHBoxLayout(); kr.setSpacing(12)
        self.avatar = QLabel("?"); self.avatar.setObjectName("avatar"); self.avatar.setFixedSize(36, 36); self.avatar.setAlignment(Qt.AlignCenter)
        kt = QVBoxLayout(); kt.setSpacing(0)
        self.konto_adresse = _label("", "kartentitel", wrap=False); self.konto_text = _klein()
        kt.addWidget(self.konto_adresse); kt.addWidget(self.konto_text)
        self.konto_wechseln = QPushButton("Konto wechseln"); self.konto_wechseln.clicked.connect(lambda: self.schritt_setzen(0))
        kr.addWidget(self.avatar); kr.addLayout(kt, 1); kr.addWidget(self.konto_wechseln)
        lv.addLayout(kr); lv.addSpacing(6)
        z = QHBoxLayout(); z.addWidget(_titel("Welcher Ordner wird aufgeräumt?")); z.addStretch()
        self.pf_ordner_knopf = _link("Ordner neu laden", self.ordner_laden); z.addWidget(self.pf_ordner_knopf)
        lv.addLayout(z)
        self.pf_ordner_feld = QWidget(); self.pf_ordner_fluss = FlussLayout(self.pf_ordner_feld, 6)
        self.pf_ordner_gruppe = QButtonGroup(self); self.pf_ordner_gruppe.setExclusive(True)
        lv.addWidget(self.pf_ordner_feld); lv.addSpacing(6)
        lv.addWidget(_titel("Welche Mails?"))
        tage = QWidget(); tf = FlussLayout(tage, 6)
        self.pf_tage_gruppe = QButtonGroup(self); self.pf_tage_gruppe.setExclusive(True)
        self.pf_tage_knoepfe: dict = {}
        for wert, text in TAGE_WAHL:
            b = QPushButton(text); b.setCheckable(True); b.setProperty("chip", True); b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _c=False, w=wert: self._tage_gewaehlt(w))
            self.pf_tage_gruppe.addButton(b); self.pf_tage_knoepfe[wert] = b; tf.addWidget(b)
        lv.addWidget(tage)
        z = QHBoxLayout(); z.setSpacing(6)
        self.pf_ungelesen = Schalter("Ungelesene nicht anfassen"); self.pf_ungelesen.setChecked(True)
        self.pf_ungelesen.setToolTip("Ungelesene Mails bekommen keinen Vorschlag und bleiben, wo sie sind.")
        self.pf_ungelesen.toggled.connect(lambda _c: self._mail_auswahl_geaendert(zaehlen=True))
        self.pf_max = QSpinBox(); self.pf_max.setRange(1, 5000); self.pf_max.setValue(300); self.pf_max.setSingleStep(50)
        kein_wischen(self.pf_max)
        self.pf_max.setToolTip("Die KI braucht je Mail einige Sekunden.")
        self.pf_max.valueChanged.connect(lambda _v: self._mail_auswahl_geaendert())
        z.addWidget(self.pf_ungelesen); z.addSpacing(16); z.addWidget(QLabel("höchstens")); z.addWidget(self.pf_max); z.addWidget(QLabel("Mails"))
        z.addStretch(); lv.addLayout(z)
        self.pf_genauer_knopf = _link("Genauer einstellen ›", lambda: self._genauer(self.pf_genauer_box, self.pf_genauer_knopf))
        z = QHBoxLayout(); z.addWidget(self.pf_genauer_knopf); z.addStretch(); lv.addLayout(z)
        self.pf_genauer_box = QWidget(); gv = QVBoxLayout(self.pf_genauer_box); gv.setContentsMargins(0, 0, 0, 0); gv.setSpacing(6)
        z = QHBoxLayout(); z.setSpacing(8)
        self.pf_archiv_haken = QCheckBox("zusätzlich als Datei (.eml) auf dem Mac sichern")
        self.pf_archiv_haken.setToolTip("Vor dem Verschieben wird jede Mail als Datei (.eml) in den gewählten Ordner kopiert — "
                                        "immer ein neuer Dateiname, nie überschrieben.")
        self.pf_archiv_haken.toggled.connect(lambda _c: self._pf_einstellung_merken())
        self.pf_archiv_knopf = QPushButton("Ordner wählen …"); self.pf_archiv_knopf.clicked.connect(self.archiv_waehlen)
        self.pf_archiv_text = _klein("—"); self.pf_archiv_text.setWordWrap(False)
        z.addWidget(self.pf_archiv_haken); z.addWidget(self.pf_archiv_knopf); z.addWidget(self.pf_archiv_text, 1)
        gv.addLayout(z)
        self.pf_aelteste = QCheckBox("älteste zuerst"); self.pf_aelteste.toggled.connect(lambda _c: self._pf_einstellung_merken())
        gv.addWidget(self.pf_aelteste)
        self.pf_genauer_box.hide(); lv.addWidget(self.pf_genauer_box)
        zwei.addWidget(links, 135, Qt.AlignTop)

        rechts, rv = _karte(8)
        rv.addWidget(_titel("Wohin darf einsortiert werden?"))
        rv.addWidget(_klein("In vorhandene Ordner des Postfachs; neue Ordner nur, wenn keiner passt. Papierkorb, Spam, Gesendet und "
                            "Entwürfe sind nie Ziel."))
        self.pf_ziele_feld = QWidget(); self.pf_ziele_fluss = FlussLayout(self.pf_ziele_feld, 6)
        rv.addWidget(self.pf_ziele_feld)
        rv.addSpacing(4)
        rv.addWidget(self._sicher(("nur verschieben", "bleibt ungelesen", "jeder Lauf rückgängig")))
        self.p_dauer = _klein(rich=True); rv.addSpacing(4); rv.addWidget(self.p_dauer)
        zwei.addWidget(rechts, 100, Qt.AlignTop)
        aussen.addLayout(zwei); aussen.addStretch()

        leiste, h = self._leiste()
        self.p_info = _label("", rich=True); ton(self.p_info, GRAU)
        self.p_grund = _label("", wrap=False); ton(self.p_grund, GELB)
        self.p_start_knopf = QPushButton("Vorschlag erstellen"); primaer(self.p_start_knopf); self.p_start_knopf.setProperty("gross", True)
        self.p_start_knopf.clicked.connect(self.vorschlag_starten)
        h.addWidget(self.p_info, 1); h.addWidget(self.p_grund); h.addWidget(self.p_start_knopf)
        return self._seite(inhalt, leiste)

    def _seite_vorschlag(self) -> QWidget:
        inhalt = QWidget(); v = QVBoxLayout(inhalt); v.setContentsMargins(0, 0, 0, 12); v.setSpacing(12)
        self.v_lauf, lv = _karte(6)
        z = QHBoxLayout(); z.setSpacing(8)
        self.v_lauf_titel = _label("", "kartentitel", wrap=False); self.v_lauf_text = _klein(); self.v_lauf_text.setWordWrap(False)
        self.v_lauf_text.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        z.addWidget(self.v_lauf_titel); z.addWidget(self.v_lauf_text, 1); lv.addLayout(z)
        self.balken = QProgressBar(); self.balken.setRange(0, 1); self.balken.setValue(0); self.balken.setTextVisible(False)
        self.balken.setFixedHeight(8); lv.addWidget(self.balken)
        hinweis = _klein("Fertige Vorschläge erscheinen schon unten."); hinweis.setWordWrap(False)
        z = QHBoxLayout(); z.addWidget(hinweis)
        self.abbruch_knopf = _link("Anhalten", self.abbrechen); z.addWidget(self.abbruch_knopf); z.addStretch(); lv.addLayout(z)
        self.v_lauf.hide(); v.addWidget(self.v_lauf)
        reihe = QHBoxLayout(); reihe.setSpacing(10)
        self.kachel_knoepfe: list = []
        for _ in range(5):
            c = Klickbar("filterkachel")
            cv = QVBoxLayout(c); cv.setContentsMargins(14, 10, 14, 10); cv.setSpacing(0)
            zahl = _label("0", "kachelzahl", wrap=False); text = _klein(); text.setWordWrap(False)
            for lab in (zahl, text):
                lab.setAttribute(Qt.WA_TransparentForMouseEvents)
            cv.addWidget(zahl); cv.addWidget(text)
            c.geklickt.connect(lambda c=c: self.kachel_setzen(c.property("schluessel")))
            reihe.addWidget(c, 1); self.kachel_knoepfe.append((c, zahl, text))
        v.addLayout(reihe)
        self.v_leer = _klein("Noch kein Vorschlag — im Schritt „Auswählen“ auf „Vorschlag erstellen“ klicken. Dabei wird nichts verändert.")
        v.addWidget(self.v_leer)
        self.v_gruppen = QWidget(); self.v_gruppen_lay = QVBoxLayout(self.v_gruppen)
        self.v_gruppen_lay.setContentsMargins(0, 0, 0, 0); self.v_gruppen_lay.setSpacing(10)
        v.addWidget(self.v_gruppen); v.addStretch()
        leiste, h = self._leiste()
        self.v_info = _label("", wrap=False, rich=True); ton(self.v_info, GRAU)
        self.zurueck_schritt_knopf = QPushButton("Zurück"); self.zurueck_schritt_knopf.clicked.connect(lambda: self.schritt_setzen(self._schritt_von("vorschlag") - 1))
        self.ausfuehren_knopf = QPushButton("Ausführen"); primaer(self.ausfuehren_knopf); self.ausfuehren_knopf.setProperty("gross", True)
        self.ausfuehren_knopf.clicked.connect(self.ausfuehren)
        h.addWidget(self.v_info); h.addWidget(self.zurueck_schritt_knopf); h.addStretch(); h.addWidget(self.ausfuehren_knopf)
        return self._seite(inhalt, leiste)

    def _seite_erledigt(self) -> QWidget:
        inhalt = QWidget(); v = QVBoxLayout(inhalt); v.setContentsMargins(0, 0, 0, 12); v.setSpacing(14)
        self.e_ergebnis = QFrame(); self.e_ergebnis.setObjectName("ergebnis")
        h = QHBoxLayout(self.e_ergebnis); h.setContentsMargins(16, 14, 16, 14); h.setSpacing(14)
        h.addWidget(self._symbol_label("erledigt", "primaer", 28), 0, Qt.AlignVCenter)
        t = QVBoxLayout(); t.setSpacing(2)
        self.e_titel = _label("", "ergebnistitel"); self.e_text = _label(""); self.e_details = _klein()
        t.addWidget(self.e_titel); t.addWidget(self.e_text); t.addWidget(self.e_details)
        h.addLayout(t, 1)
        self.zurueck_knopf = QPushButton("Rückgängig"); self.zurueck_knopf.clicked.connect(lambda: self.rueckgaengig())
        h.addWidget(self.zurueck_knopf, 0, Qt.AlignVCenter)
        self.e_ergebnis.hide(); v.addWidget(self.e_ergebnis)
        zwei = QHBoxLayout(); zwei.setSpacing(16); self._zwei.append(zwei)
        self.e_verlauf, ev = _karte(0)
        ev.addWidget(_titel("Verlauf")); ev.addSpacing(6)
        self.e_verlauf_box = QVBoxLayout(); self.e_verlauf_box.setSpacing(0); ev.addLayout(self.e_verlauf_box)
        zwei.addWidget(self.e_verlauf, 135, Qt.AlignTop)
        self.e_todo, tv = _karte(8)
        tv.addWidget(_titel("Noch zu tun")); self.e_todo_text = _klein(); tv.addWidget(self.e_todo_text)
        self.e_todo_knopf = QPushButton("Zu den unklaren Dateien"); self.e_todo_knopf.clicked.connect(self._zu_den_unklaren)
        z = QHBoxLayout(); z.addWidget(self.e_todo_knopf); z.addStretch(); tv.addLayout(z)
        zwei.addWidget(self.e_todo, 100, Qt.AlignTop)
        v.addLayout(zwei); v.addStretch()
        leiste, h = self._leiste()
        self.e_info = _label(""); ton(self.e_info, GRAU)
        self.neuer_lauf_knopf = QPushButton("Neuer Lauf"); self.neuer_lauf_knopf.clicked.connect(self._neuer_lauf)
        h.addWidget(self.e_info, 1); h.addWidget(self.neuer_lauf_knopf)
        self.verlauf_knoepfe: dict = {}
        self._verlauf: list = []
        return self._seite(inhalt, leiste)

    # ---------- Quelle und Schritte ----------
    def quelle_setzen(self, quelle: str, laden: bool = True):
        if quelle == self.quelle:
            self.quelle_knoepfe[quelle].setChecked(True); return
        if self.lauf is not None or self.arbeit:
            self.quelle_knoepfe[self.quelle].setChecked(True); return
        self._speichern()
        self.quelle = quelle
        self._meldung("")
        self._quelle_anzeigen(laden=laden)
        self._pf_einstellung_merken()

    def _quelle_anzeigen(self, laden: bool):
        self.quelle_knoepfe[self.quelle].setChecked(True)
        for q, s in self.schritt_leisten.items():
            s.setVisible(q == self.quelle)
        self.untertitel_neu.emit(UNTERTITEL[self.quelle])
        self.schritt_setzen(self.schritt[self.quelle], laden=laden)

    def _schritt_von(self, seite: str) -> int:
        return SCHRITT_SEITEN[self.quelle].index(seite)

    def schritt_setzen(self, nr: int, laden: bool = True):
        liste = SCHRITT_SEITEN[self.quelle]
        nr = max(0, min(int(nr), len(liste) - 1))
        self.schritt[self.quelle] = nr
        self.schritt_leisten[self.quelle].setzen(nr)
        seite = liste[nr]
        self.stapel.setCurrentIndex(self.seiten_index[seite])
        if seite == "vorschlag":
            self._vorschlag_zeigen()
        elif seite == "erledigt":
            self.laeufe_zeigen()
        elif seite == "mail_auswahl":
            self._mail_auswahl_zeigen(laden=laden)
        elif seite == "konto":
            self._konten_zeigen()
        elif seite == "ordner_auswahl":
            self._auswahl_hinweis()
        self._knoepfe()
        QApplication.sendPostedEvents(None, QEvent.LayoutRequest)     # die neue Seite gleich fertig auslegen (nichts gestaucht)

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        richtung = QHBoxLayout.LeftToRight if self.width() >= 900 else QHBoxLayout.TopToBottom
        for z in self._zwei:
            if z.direction() != richtung:
                z.setDirection(richtung)

    def _neuer_lauf(self):
        self.schritt_setzen(0 if self.quelle == ORDNER else 1)

    def _zu_den_unklaren(self):
        self.kachel[self.quelle] = "unklar"
        self.schritt_setzen(self._schritt_von("vorschlag"))

    # ---------- Zustand ----------
    def _knoepfe(self):
        if not getattr(self, "_aufgebaut", False):          # beim Aufbau des Fensters gibt es noch nicht alle Knöpfe
            return
        laeuft = self.lauf is not None or bool(self.arbeit)
        for b in self.quelle_knoepfe.values():
            b.setEnabled(not laeuft)
        for w in (self.ordner_knopf, self.inhalt, self.unterordner, self.seiten, self.max_dateien, self.auswahl_baum,
                  self.konto_wechseln, self.pf_ordner_feld, self.pf_max, self.pf_ungelesen, self.pf_archiv_haken, self.pf_archiv_knopf,
                  self.pf_aelteste, self.konto_form, self.konten_karte, *self.pf_tage_knoepfe.values()):
            w.setEnabled(not laeuft)
        self.pf_ordner_knopf.setEnabled(not laeuft and self._konto() is not None)
        grund = self._ordner_grund()
        self.o_start_knopf.setEnabled(grund is None)
        self.o_grund.setText(grund or ""); self.o_grund.setVisible(bool(grund))
        grund = self._mail_grund()
        self.p_start_knopf.setEnabled(grund is None)
        self.p_grund.setText(grund or ""); self.p_grund.setVisible(bool(grund))
        self.abbruch_knopf.setEnabled(self.lauf is not None)
        self.zurueck_schritt_knopf.setEnabled(not laeuft or self.lauf is not None)
        self.ausfuehren_knopf.setEnabled(not laeuft and af.auswahl_zaehlen(self.eintraege)["gewaehlt"] > 0)
        self.v_gruppen.setEnabled(not self.arbeit)
        self.zurueck_knopf.setEnabled(not laeuft)
        self.neuer_lauf_knopf.setEnabled(not laeuft)
        for b in self.verlauf_knoepfe.values():
            b.setEnabled(not laeuft and bool(b.property("aktiv")))

    def _ordner_grund(self) -> str | None:
        """Warum „Vorschlag erstellen“ (Ordner) gerade nicht geht — steht neben dem Knopf."""
        if self.lauf is not None:
            return "Ein Vorschlag läuft gerade."
        if self.arbeit:
            return self.arbeit
        if self.wurzel is None:
            return "Erst einen Startordner wählen."
        a = self.auswahl()
        if af.ganzer_ordner(a):
            return "Bei mindestens einem Ordner „Aufräumen“ wählen."
        n, mehr = self._datei_anzahl(a)
        if not n and not mehr:
            return "In den Ordnern mit „Aufräumen“ liegen keine Dateien."
        if self._modell_bereit is False:
            return MODELL_AUS
        return None

    def _mail_grund(self) -> str | None:
        if self.lauf is not None:
            return "Ein Vorschlag läuft gerade."
        if self.arbeit:
            return self.arbeit
        if not self._konto():
            return "Erst ein Postfach verbinden."
        if not self.pf_quelle:
            return "Erst die Ordner laden („Ordner neu laden“)."
        if self.pf_zahl == 0:
            return f"Keine passenden Mails in „{self._quelle_titel()}“."
        if self._modell_bereit is False:
            return MODELL_AUS
        return None

    def _meldung(self, text: str, farbe: str = GRAU):
        self.stand_text.setText(text); ton(self.stand_text, farbe); self.stand_text.setVisible(bool(text))

    def _speichern(self):
        einstellung = {"filter": self.kachel[self.quelle]}
        try:
            if self.quelle == POSTFACH:
                if self.pf_meta.get("konto_id"):
                    pf.vorschlag_speichern(self.pf_prot, {**self.pf_meta, "vorhanden": self.pf_vorhanden}, self.eintraege, einstellung)
            elif self.wurzel is not None:
                af.vorschlag_speichern(self.prot, self.wurzel, self.eintraege, {"auswahl": self.vorschlag_auswahl, **einstellung})
        except OSError:
            pass

    @staticmethod
    def _filter_laden(einst: dict, kacheln: dict) -> str:
        f = einst.get("filter") or "alle"
        return f if f in kacheln else af.ALT_FILTER.get(f, "alle")

    def _vorschlag_laden(self):
        v = af.vorschlag_laden(self.prot)
        if not v or not v.get("eintraege"):
            return
        einst = v.get("einstellung") or {}
        self._startordner_uebernehmen(Path(v["wurzel"]))
        self._eintraege[ORDNER] = v["eintraege"]
        self.vorschlag_auswahl = af.auswahl_ordnen(einst.get("auswahl"))      # Vorschlag aus 0.1.20: keine → ganzer Ordner
        self.kachel[ORDNER] = self._filter_laden(einst, af.KACHELN_DATEI)

    def _postfach_vorschlag_laden(self):
        v = pf.vorschlag_laden(self.pf_prot)
        if not v or not v.get("eintraege"):
            return
        self.pf_meta = {k: v.get(k) for k in ("konto_id", "konto", "quelle", "quelle_anzeige", "uidvalidity", "gesperrt", "trenner",
                                              "ungelesen")}
        self.pf_vorhanden = v.get("vorhanden") or []
        self._eintraege[POSTFACH] = v["eintraege"]
        self.kachel[POSTFACH] = self._filter_laden(v.get("einstellung") or {}, af.KACHELN_MAIL)

    # ---------- Ordner: Einstellungen ----------
    def _ordner_einstellung_laden(self):
        try:
            e = json.loads((self.prot / "einstellung.json").read_text("utf-8"))
            e = e if isinstance(e, dict) else {}
        except (OSError, ValueError):
            e = {}
        self._baum_fuellen = True
        self.inhalt.setChecked(bool(e.get("inhalt", True))); self.unterordner.setChecked(bool(e.get("unterordner", True)))
        self.seiten.setValue(int(e.get("seiten") or 2)); self.max_dateien.setValue(int(e.get("max") or 300))
        self._baum_fuellen = False
        start = e.get("startordner")
        if start and Path(start).is_dir() and not af.ordner_pruefen(start, app_ordner=einstellungen.ORDNER):
            self._startordner_uebernehmen(Path(start))

    def _ordner_einstellung_merken(self):
        if self._baum_fuellen or not getattr(self, "_aufgebaut", False):
            return
        try:
            af._schreiben(self.prot / "einstellung.json", {  # noqa: SLF001
                "startordner": str(self.wurzel) if self.wurzel else None, "inhalt": self.inhalt.isChecked(),
                "unterordner": self.unterordner.isChecked(), "seiten": self.seiten.value(), "max": self.max_dateien.value()})
        except OSError:
            pass

    # ---------- Ordner ①: Startordner und Rollen ----------
    def ordner_waehlen(self):
        start = self.wurzel or (Path.home() / "Documents")
        pfad = QFileDialog.getExistingDirectory(self, "Startordner wählen (z. B. Dokumente)", str(start))
        if pfad:
            self.ordner_setzen(pfad)

    def ordner_setzen(self, pfad) -> bool:
        fehler = af.ordner_pruefen(pfad, app_ordner=einstellungen.ORDNER)
        if fehler:
            QMessageBox.warning(self, "Aufräumen", fehler)
            return False
        neu = Path(os.path.realpath(pfad))
        if self._eintraege[ORDNER] and neu != self.wurzel:
            if QMessageBox.question(self, "Aufräumen", "Den bisherigen Vorschlag verwerfen und einen anderen Ordner wählen?") != QMessageBox.Yes:
                return False
            self._eintraege[ORDNER] = []; af.vorschlag_verwerfen(self.prot)
        self._startordner_uebernehmen(neu)
        self._ordner_einstellung_merken()
        self._knoepfe()
        return True

    def _startordner_uebernehmen(self, neu: Path):
        self.wurzel = neu
        self.ordner_text.setText(_kurz(neu)); self.ordner_text.setToolTip(str(neu))
        self.ordner_knopf.setText("Ändern …")
        self.frueher = af.fruehere_laeufe(self.prot, neu)
        self.vorhanden = af.vorhandene_ordner(neu)
        self.auswahl_aufbauen()

    def _zeile_auswahl(self, o: dict) -> QTreeWidgetItem:
        it = QTreeWidgetItem()
        zusatz = []
        if o.get("frueher_befuellt"):
            zusatz.append("aus früheren Läufen")
        if o.get("frueher_quelle"):
            zusatz.append("früher aufgeräumt")
        it.setText(AW_NAME, o["name"] + (f"  ·  {', '.join(zusatz)}" if zusatz else ""))
        f = it.font(AW_NAME); f.setBold(True); it.setFont(AW_NAME, f)
        it.setData(AW_NAME, Qt.UserRole, o["pfad"]); it.setToolTip(AW_NAME, o["pfad"])
        it.setData(AW_NAME, ROLLE, "ablage")
        it.setText(AW_DATEIEN, "–" if o.get("anderes_laufwerk") else f"{_zahl(o['dateien'])}{'+' if o.get('mehr') else ''}")
        it.setTextAlignment(AW_DATEIEN, Qt.AlignRight | Qt.AlignVCenter)
        it.setSizeHint(AW_NAME, QSize(0, ZEILENHOEHE))
        self._zahlen[o["pfad"]] = (o["dateien"], bool(o.get("mehr")))
        if o.get("anderes_laufwerk"):
            it.setFlags(Qt.ItemIsEnabled); it.setData(AW_NAME, ANDERES, True); it.setText(AW_ROLLE, "anderes Laufwerk — ausgelassen")
            it.setToolTip(AW_NAME, f"{o['pfad']} liegt auf einem anderen Laufwerk — wird nie angefasst und ist kein Ziel.")
            return it
        it.setFlags(Qt.ItemIsEnabled)
        if o.get("hat_unterordner"):
            ph = QTreeWidgetItem([""]); ph.setData(AW_NAME, Qt.UserRole, PLATZHALTER); it.addChild(ph)
        return it

    def _rollen_widget(self, it: QTreeWidgetItem, rollen=ROLLEN):
        """Dreifach-Umschalter in die Spalte „Rolle“ (nach dem Einhängen des Eintrags in den Baum)."""
        if it.data(AW_NAME, ANDERES):
            return
        rw = RollenWahl(rollen)
        rw.setzen(it.data(AW_NAME, ROLLE) or "ablage")
        rw.geaendert.connect(lambda r, it=it: self._rolle_gewaehlt(it, r))
        zelle = QWidget(); h = QHBoxLayout(zelle); h.setContentsMargins(4, 5, 4, 5); h.addWidget(rw); h.addStretch()
        zelle.rw = rw
        self.auswahl_baum.setItemWidget(it, AW_ROLLE, zelle)

    def _rw(self, it: QTreeWidgetItem):
        z = self.auswahl_baum.itemWidget(it, AW_ROLLE)
        return getattr(z, "rw", None) if z is not None else None

    def auswahl_aufbauen(self):
        """Liste „Ordner · Dateien · Rolle“ für den Startordner, vorbelegt mit der gemerkten Auswahl dieses Ordners."""
        self._baum_fuellen = True
        self.auswahl_baum.clear(); self._zahlen = {}
        if self.wurzel is None:
            self._baum_fuellen = False
            self._baum_hoehe(); self._auswahl_hinweis()
            return
        gemerkt = af.auswahl_laden(self.prot, self.wurzel)
        n_lose = af.lose_dateien_zaehlen(self.wurzel)
        lose = QTreeWidgetItem([f"Lose Dateien direkt in „{self.wurzel.name}“", _zahl(n_lose), ""])
        f = lose.font(AW_NAME); f.setItalic(True); lose.setFont(AW_NAME, f)
        lose.setData(AW_NAME, Qt.UserRole, LOSE); lose.setFlags(Qt.ItemIsEnabled)
        lose.setTextAlignment(AW_DATEIEN, Qt.AlignRight | Qt.AlignVCenter); lose.setSizeHint(AW_NAME, QSize(0, ZEILENHOEHE))
        # Vorbelegung: nichts gemerkt und lose Dateien da → die losen Dateien aufräumen (wie im Klick-Dummy)
        lose.setData(AW_NAME, ROLLE, "auf" if gemerkt["lose"] or (af.ganzer_ordner(gemerkt) and n_lose) else "nie")
        self._zahlen[LOSE] = (n_lose, False)
        self.auswahl_baum.addTopLevelItem(lose); self._rollen_widget(lose, ("auf", "nie"))
        for o in af.ordner_zur_auswahl(self.wurzel, "", self.frueher):
            it = self._zeile_auswahl(o)
            self.auswahl_baum.addTopLevelItem(it); self._rollen_widget(it)
        for pfad in gemerkt["ordner"] + gemerkt["auslassen"]:
            it = self._finden(pfad, laden=True)
            if it is not None and not it.data(AW_NAME, ANDERES):
                self._rolle_item(it, "auf" if pfad in gemerkt["ordner"] else "nie")
        self._abhaengige_setzen()
        self._baum_fuellen = False
        self._baum_hoehe(); self._auswahl_hinweis(); self._knoepfe()

    def _baum_hoehe(self):
        """Der Baum scrollt nicht selbst — er ist so hoch wie seine Zeilen, die Seite scrollt."""
        n = 0
        stapel = [self.auswahl_baum.topLevelItem(i) for i in range(self.auswahl_baum.topLevelItemCount())]
        while stapel:
            it = stapel.pop()
            if it.data(AW_NAME, Qt.UserRole) == PLATZHALTER:
                continue
            n += 1
            if it.isExpanded():
                stapel += [it.child(i) for i in range(it.childCount())]
        kopf = self.auswahl_baum.header().sizeHint().height()
        self.auswahl_baum.setFixedHeight(kopf + n * (ZEILENHOEHE + 1) + 6)
        self.auswahl_baum.setVisible(self.wurzel is not None)
        self.baum_leer.setVisible(self.wurzel is None)

    def _finden(self, pfad: str, laden: bool = False):
        if pfad == LOSE:
            return self.auswahl_baum.topLevelItem(0)
        teile = pfad.split("/")
        kinder = [self.auswahl_baum.topLevelItem(i) for i in range(self.auswahl_baum.topLevelItemCount())]
        it = None
        for k in range(len(teile)):
            ziel = "/".join(teile[:k + 1])
            it = next((c for c in kinder if c.data(AW_NAME, Qt.UserRole) == ziel), None)
            if it is None:
                return None
            if k < len(teile) - 1:
                if laden:
                    self._kinder_laden(it); it.setExpanded(True)
                kinder = [it.child(i) for i in range(it.childCount())]
        return it

    def _kinder_laden(self, it: QTreeWidgetItem):
        if it.childCount() == 1 and it.child(0).data(AW_NAME, Qt.UserRole) == PLATZHALTER:
            vorher = self._baum_fuellen
            self._baum_fuellen = True
            it.takeChild(0)
            for o in af.ordner_zur_auswahl(self.wurzel, it.data(AW_NAME, Qt.UserRole), self.frueher):
                c = self._zeile_auswahl(o)
                f = c.font(AW_NAME); f.setBold(False); c.setFont(AW_NAME, f)
                it.addChild(c); self._rollen_widget(c)
            self._abhaengige_setzen()
            self._baum_fuellen = vorher

    def _aufgeklappt(self, it: QTreeWidgetItem):
        if self.wurzel is not None:
            self._kinder_laden(it)
        self._baum_hoehe()

    def _rolle(self, it: QTreeWidgetItem) -> str:
        return it.data(AW_NAME, ROLLE) or "ablage"

    def _rolle_item(self, it: QTreeWidgetItem, rolle: str, geerbt: bool = False):
        it.setData(AW_NAME, ROLLE, rolle); it.setData(AW_NAME, GEERBT, geerbt)
        rw = self._rw(it)
        if rw is not None:
            rw.setzen(rolle); rw.setEnabled(not geerbt)
            rw.setToolTip("Kommt vom Ordner darüber." if geerbt else "")

    def _abhaengige_setzen(self):
        """Unter einem Ordner mit „Aufräumen“ bzw. „Nicht anfassen“ gilt dasselbe für alle Unterordner (grau, nicht änderbar).
        Wird der Ordner darüber wieder „Ablage“, sind die Unterordner wieder frei (und Ablage)."""
        def setzen(it, erbe):
            p = it.data(AW_NAME, Qt.UserRole)
            if p in (PLATZHALTER, LOSE) or it.data(AW_NAME, ANDERES):
                return
            if erbe:
                self._rolle_item(it, erbe, geerbt=True)
            elif it.data(AW_NAME, GEERBT):
                self._rolle_item(it, "ablage", geerbt=False)
            r = self._rolle(it)
            for i in range(it.childCount()):
                setzen(it.child(i), r if r in ("auf", "nie") else None)
        for i in range(self.auswahl_baum.topLevelItemCount()):
            setzen(self.auswahl_baum.topLevelItem(i), None)

    def _rolle_gewaehlt(self, it: QTreeWidgetItem, rolle: str):
        if self._baum_fuellen or self.wurzel is None or it.data(AW_NAME, GEERBT):
            return
        it.setData(AW_NAME, ROLLE, rolle)
        self._abhaengige_setzen()
        try:
            af.auswahl_speichern(self.prot, self.wurzel, self.auswahl())
        except OSError:
            pass
        self._auswahl_hinweis(); self._knoepfe()

    def auswahl(self) -> dict:
        """Aktuelle Auswahl: {lose, ordner (Aufräumen), auslassen (Nicht anfassen)} — nur die obersten Ordner einer Rolle."""
        a = {"lose": False, "ordner": [], "auslassen": []}

        def lesen(it):
            p = it.data(AW_NAME, Qt.UserRole)
            if p == PLATZHALTER or it.data(AW_NAME, ANDERES):
                return
            if p == LOSE:
                a["lose"] = self._rolle(it) == "auf"
                return
            if it.data(AW_NAME, GEERBT):
                return
            r = self._rolle(it)
            if r == "auf":
                a["ordner"].append(p); return
            if r == "nie":
                a["auslassen"].append(p); return
            for i in range(it.childCount()):
                lesen(it.child(i))
        for i in range(self.auswahl_baum.topLevelItemCount()):
            lesen(self.auswahl_baum.topLevelItem(i))
        return af.auswahl_ordnen(a)

    def rolle_setzen(self, pfad: str, rolle: str) -> None:
        """Für Tests und Skripte: Rolle eines Ordners (oder LOSE) setzen — wie ein Klick auf den Umschalter."""
        it = self._finden(pfad, laden=True)
        if it is None:
            raise KeyError(pfad)
        if pfad == LOSE and rolle == "ablage":
            rolle = "nie"
        self._rolle_item(it, rolle)
        self._rolle_gewaehlt(it, rolle)

    def auswahl_setzen(self, pfad: str, aufraeumen: bool | None = None, kein_ziel: bool | None = None):
        """Wie bis 0.1.33 (zwei Häkchen): aufraeumen=True → „Aufräumen“, aufraeumen=False → „Ablage“, kein_ziel=True →
        „Nicht anfassen“, kein_ziel=False → „Ablage“."""
        it = self._finden(pfad, laden=True)
        if it is None:
            raise KeyError(pfad)
        if aufraeumen is not None:
            self.rolle_setzen(pfad, "auf" if aufraeumen else ("nie" if pfad == LOSE else "ablage"))
        if kein_ziel is not None and self._rolle(it) != "auf":
            self.rolle_setzen(pfad, "nie" if kein_ziel else "ablage")

    def _datei_anzahl(self, a: dict | None = None) -> tuple[int, bool]:
        a = a or self.auswahl()
        n, mehr = (self._zahlen.get(LOSE, (0, False))[0] if a["lose"] else 0), False
        for p in a["ordner"]:
            k, m = self._zahlen.get(p, (0, False))
            n += k; mehr = mehr or m
        return n, mehr

    def _auswahl_hinweis(self):
        """Der eine Satz unter der Liste, die Zahl in der Leiste unten und die geschätzte Dauer."""
        if not getattr(self, "_aufgebaut", False) and not hasattr(self, "o_info"):
            return
        if self.wurzel is None:
            self.zusammen.hide(); self.o_info.setText("Noch wird nichts verändert."); self.o_dauer.setText("")
            return
        a = self.auswahl()
        n, mehr = self._datei_anzahl(a)
        if af.ganzer_ordner(a):
            self.zusammen.setText("Bei keinem Ordner steht „Aufräumen“ — wähle es bei den Dateien, die einsortiert werden sollen "
                                  "(z. B. „Lose Dateien“ oder „unaufgeräumt 1“).")
        else:
            quellen = (["lose Dateien"] if a["lose"] else []) + a["ordner"]
            ablage = sum(1 for i in range(self.auswahl_baum.topLevelItemCount())
                         if (it := self.auswahl_baum.topLevelItem(i)).data(AW_NAME, Qt.UserRole) != LOSE
                         and not it.data(AW_NAME, ANDERES) and self._rolle(it) == "ablage")
            ziel = (f"in <b>{_anzahl(ablage, 'Ablage-Ordner', 'Ablage-Ordner')}</b> einsortiert" if ablage else "in neue Ordner einsortiert")
            t = (f"<b>{_zahl(n)}{'+' if mehr else ''} {'Datei' if n == 1 and not mehr else 'Dateien'}</b> aus "
                 f"{_h(_aufzaehlung(quellen, 6))} {'wird' if n == 1 and not mehr else 'werden'} {ziel}")
            if a["auslassen"]:
                t += f" · nicht angefasst: {_h(_aufzaehlung(a['auslassen'], 6))}"
            self.zusammen.setText(t + ".")
        self.zusammen.show()
        hoechst = self.max_dateien.value()
        k = min(n, hoechst)
        if n > hoechst or (mehr and n >= hoechst):
            self.o_info.setText(f"<b>{_zahl(hoechst)} von {_zahl(n)}{'+' if mehr else ''} Dateien</b> werden vorgeschlagen (höchstens "
                                f"{_zahl(hoechst)}) · noch wird nichts verändert")
        else:
            self.o_info.setText(f"<b>{_anzahl(k, 'Datei', 'Dateien')}{'+' if mehr else ''}</b> "
                                f"{'wird' if k == 1 else 'werden'} vorgeschlagen · noch wird nichts verändert")
        art = "datei" if self.inhalt.isChecked() else "datei_ohne_inhalt"
        self.o_dauer.setText(f"Geschätzte Dauer: <b>{af.dauer_text(k * af.tempo(self.prot, art))}</b> für {_anzahl(k, 'Datei', 'Dateien')}."
                             if k else "")

    # ---------- Postfach ①: Konten ----------
    def _postfach_einstellung_laden(self):
        e = self._pf_einstellung()
        felder = (self.pf_max, self.pf_aelteste, self.pf_ungelesen, self.pf_archiv_haken)
        for w in felder:                                   # beim Laden nichts merken und nichts zählen
            w.blockSignals(True)
        self.pf_max.setValue(int(e.get("max") or 300))
        tage = e.get("tage")
        self.pf_tage_wert = int(tage) if tage in (0, 30, 90, 365) else 90
        self.pf_tage_knoepfe[self.pf_tage_wert].setChecked(True)
        self.pf_aelteste.setChecked(not e.get("neueste", True))
        self.pf_ungelesen.setChecked(bool(e.get("ungelesen", True)))
        if e.get("archiv") and Path(e["archiv"]).is_dir():
            self.pf_archiv = Path(e["archiv"]); self.pf_archiv_text.setText(_kurz(self.pf_archiv))
        self.pf_archiv_haken.setChecked(bool(e.get("archiv_an")) and self.pf_archiv is not None)
        for w in felder:
            w.blockSignals(False)
        ids = [k["id"] for k in self.konten]
        self.konto_id = e.get("konto_id") if e.get("konto_id") in ids else (ids[0] if ids else None)
        self.pf_quelle = e.get("ordner") if self.konto_id else None
        self._konto_zeile()

    def _pf_einstellung(self) -> dict:
        try:
            e = json.loads((self.pf_prot / "einstellung.json").read_text("utf-8"))
            return e if isinstance(e, dict) else {}
        except (OSError, ValueError):
            return {}

    def _pf_einstellung_merken(self):
        if not getattr(self, "_aufgebaut", False):
            return
        try:
            af._schreiben(self.pf_prot / "einstellung.json", {  # noqa: SLF001
                "quelle": self.quelle, "konto_id": self.konto_id, "ordner": self.pf_quelle, "max": self.pf_max.value(),
                "tage": self.pf_tage_wert, "neueste": not self.pf_aelteste.isChecked(), "ungelesen": self.pf_ungelesen.isChecked(),
                "archiv": str(self.pf_archiv) if self.pf_archiv else None, "archiv_an": self.pf_archiv_haken.isChecked()})
        except OSError:
            pass

    def _konto(self, konto_id: str | None = None) -> dict | None:
        kid = konto_id or self.konto_id
        return next((k for k in self.konten if k["id"] == kid), None)

    def _verbinder(self, konto: dict):
        return lambda: pf.verbinden(konto, self.sb, oeffnen=self.imap_oeffnen, post=self.ms_post)

    def _konten_zeigen(self):
        self.konten = pf.konten_laden(self.pf_prot)
        _leeren(self.konten_box)
        for n, k in enumerate(self.konten):
            if n:
                t = QFrame(); t.setObjectName("trenner"); t.setFixedHeight(1); self.konten_box.addWidget(t)
            zeile = QWidget(); h = QHBoxLayout(zeile); h.setContentsMargins(0, 8, 0, 8); h.setSpacing(12)
            av = QLabel((k.get("adresse") or "?")[:1].upper()); av.setObjectName("avatar"); av.setFixedSize(36, 36); av.setAlignment(Qt.AlignCenter)
            t = QVBoxLayout(); t.setSpacing(0)
            t.addWidget(_label(k["adresse"], "kartentitel", wrap=False))
            t.addWidget(_klein(f"{self._anbieter_name(k)} · verbunden" + (" · gewählt" if k["id"] == self.konto_id else "")))
            h.addWidget(av); h.addLayout(t, 1)
            for text, slot in (("Auswählen", lambda _c=False, k=k: self.konto_waehlen(k["id"])),
                               ("Ändern …", lambda _c=False, k=k: self.konto_form.bearbeiten(k)),
                               ("Entfernen", lambda _c=False, k=k: self.konto_entfernen(k["id"]))):
                b = QPushButton(text); b.clicked.connect(slot); h.addWidget(b)
            self.konten_box.addWidget(zeile)
        self.konten_karte.setVisible(bool(self.konten))
        if self.konto_form.konto_alt is None:
            self.konto_form.form_titel.setText("Weiteres Postfach verbinden" if self.konten else "Postfach verbinden")

    @staticmethod
    def _anbieter_name(k: dict) -> str:
        return KACHEL_TITEL.get(k.get("anbieter"), pf.ANBIETER.get(k.get("anbieter"), {}).get("name", ""))

    def konto_waehlen(self, konto_id: str):
        if konto_id != self.konto_id:
            self.konto_id = konto_id
            self.pf_ordner, self.pf_anzahl, self.pf_quelle, self.pf_zahl = [], {}, None, None
            self._pf_einstellung_merken()
        self._konto_zeile()
        self.schritt_setzen(1, laden=True)

    def _konto_hinzugefuegt(self, konto: dict):
        self.konten = pf.konten_laden(self.pf_prot)
        self.konto_id = konto["id"]
        self.pf_ordner, self.pf_anzahl, self.pf_quelle, self.pf_zahl = [], {}, None, None
        self._meldung(f"Konto „{konto['adresse']}“ verbunden ({konto.get('ordner_anzahl', '?')} Ordner). Jetzt den Ordner wählen und "
                      "„Vorschlag erstellen“.", GRUEN)
        self._pf_einstellung_merken()
        self._konto_zeile()
        self.schritt_setzen(1, laden=False)
        self.ordner_laden()

    def konto_entfernen(self, konto_id: str | None = None):
        k = self._konto(konto_id)
        if not k:
            return
        if QMessageBox.question(self, "Postfach", f"Konto „{k['adresse']}“ aus der App entfernen?\n\nDas Passwort bzw. die Microsoft-"
                                "Anmeldung wird aus dem Schlüsselbund gelöscht. Im Postfach selbst ändert sich nichts; frühere Läufe "
                                "bleiben im Protokoll (Rückgängig geht erst wieder, wenn das Konto neu hinzugefügt wird).") != QMessageBox.Yes:
            return
        try:
            pf.konto_entfernen(self.pf_prot, k["id"], self.sb)
        except (sbund.SchluesselbundFehler, OSError) as ex:
            QMessageBox.warning(self, "Postfach", str(ex)); return
        self.konten = pf.konten_laden(self.pf_prot)
        if self.konto_id == k["id"]:
            self.konto_id = self.konten[0]["id"] if self.konten else None
            self.pf_ordner, self.pf_anzahl, self.pf_quelle, self.pf_zahl = [], {}, None, None
        self._pf_einstellung_merken(); self._konto_zeile(); self._konten_zeigen(); self._knoepfe()

    def _konto_zeile(self):
        k = self._konto()
        if not k:
            self.avatar.setText("?"); self.konto_adresse.setText("Kein Postfach verbunden"); self.konto_text.setText("")
            return
        self.avatar.setText((k.get("adresse") or "?")[:1].upper())
        self.konto_adresse.setText(k["adresse"])
        n = sum(1 for o in self.pf_ordner if o.get("waehlbar"))
        self.konto_text.setText(f"{self._anbieter_name(k)} · verbunden" + (f" · {_anzahl(n, 'Ordner', 'Ordner')}" if self.pf_ordner else ""))

    # ---------- Postfach ②: Ordner, Zeitraum ----------
    def _mail_auswahl_zeigen(self, laden: bool):
        self._konto_zeile()
        self._pf_ordner_zeigen()
        if laden and self._konto() and not self.pf_ordner and not self.arbeit and self.lauf is None:
            self.ordner_laden()
        elif self.pf_quelle and self.pf_zahl is None and self.pf_ordner:
            self._zaehl_uhr.start()
        self._mail_info()

    def ordner_laden(self):
        konto = self._konto()
        if not konto or self.arbeit or self.lauf is not None:
            return
        verbinden = self._verbinder(konto)

        def arbeit():
            p = verbinden()
            try:
                ordner = p.ordner()
                return ordner, p.anzahlen([o["roh"] for o in ordner if pf.ist_quelle(o)])
            finally:
                p.abmelden()

        def fertig(erg, fehler):
            if fehler is not None:
                self._meldung(f"Ordner laden ging nicht: {fehler}", ROT); return
            self.pf_ordner, self.pf_anzahl = erg
            quellen = [o["roh"] for o in self.pf_ordner if pf.ist_quelle(o)]
            if self.pf_quelle not in quellen:
                self.pf_quelle = next((r for r in quellen if str(r).upper() == "INBOX"), quellen[0] if quellen else None)
            self.pf_zahl = None
            self._meldung("")
            self._konto_zeile(); self._pf_ordner_zeigen(); self._pf_einstellung_merken()
            self._zaehl_uhr.start()
        self._im_hintergrund("Ordner des Kontos werden geladen …", arbeit, fertig)

    def _quelle_titel(self) -> str:
        o = next((x for x in self.pf_ordner if x["roh"] == self.pf_quelle), None)
        return pf.ordner_titel(o) if o else pf.ordner_titel(pf.utf7_dekodieren(self.pf_quelle or ""))

    def _pf_ordner_zeigen(self):
        _leeren(self.pf_ordner_fluss)
        for b in self.pf_ordner_gruppe.buttons():
            self.pf_ordner_gruppe.removeButton(b)
        quellen = [o for o in self.pf_ordner if pf.ist_quelle(o)]
        quellen.sort(key=lambda o: (str(o["roh"]).upper() != "INBOX", pf.ordner_titel(o).casefold()))
        if not quellen and self.pf_quelle:                     # beim Start: gemerkter Ordner ohne Serverabfrage
            quellen = [{"roh": self.pf_quelle, "name": pf.utf7_dekodieren(self.pf_quelle)}]
        for o in quellen:
            n = self.pf_anzahl.get(o["roh"])
            b = QPushButton(pf.ordner_titel(o) + (f" · {_zahl(n)}" if n is not None else ""))
            b.setCheckable(True); b.setProperty("chip", True); b.setProperty("roh", o["roh"]); b.setCursor(Qt.PointingHandCursor)
            b.setChecked(o["roh"] == self.pf_quelle)
            b.clicked.connect(lambda _c=False, r=o["roh"]: self.pf_quelle_waehlen(r))
            self.pf_ordner_gruppe.addButton(b); self.pf_ordner_fluss.addWidget(b)
        if not quellen:
            lab = _klein("Ordner werden geladen …" if self.arbeit else "Noch keine Ordner — „Ordner neu laden“.")
            self.pf_ordner_fluss.addWidget(lab)
        self.pf_ordner_feld.updateGeometry()
        self._pf_ziele_zeigen()

    def _pf_ziele_zeigen(self):
        _leeren(self.pf_ziele_fluss)
        ziele = sorted((pf.ordner_titel(o) for o in self.pf_ordner if pf.ist_ziel(o, self.pf_quelle)), key=str.casefold)
        for t in ziele[:24]:
            lab = QLabel(t); lab.setObjectName("chip"); self.pf_ziele_fluss.addWidget(lab)
        if len(ziele) > 24:
            self.pf_ziele_fluss.addWidget(_klein(f"+ {len(ziele) - 24} weitere"))
        if not ziele:
            self.pf_ziele_fluss.addWidget(_klein("(nach dem Laden der Ordner)" if not self.pf_ordner else "Noch keine — die KI legt passende Ordner an."))
        self.pf_ziele_feld.updateGeometry()

    def pf_quelle_waehlen(self, roh: str):
        if roh == self.pf_quelle:
            return
        self.pf_quelle = roh
        for b in self.pf_ordner_gruppe.buttons():
            b.setChecked(b.property("roh") == roh)
        self._pf_ziele_zeigen()
        self._mail_auswahl_geaendert(zaehlen=True)

    def _tage_gewaehlt(self, wert: int):
        self.pf_tage_wert = wert
        self._mail_auswahl_geaendert(zaehlen=True)

    def _mail_auswahl_geaendert(self, zaehlen: bool = False):
        if not getattr(self, "_aufgebaut", False):
            return
        if zaehlen:
            self.pf_zahl = None
            self._zaehl_uhr.start()
        self._pf_einstellung_merken(); self._mail_info(); self._knoepfe()

    def _mails_zaehlen(self):
        """Wie viele Mails „Vorschlag erstellen“ lesen würde — im Hintergrund, nur lesen (EXAMINE + SEARCH)."""
        konto, quelle = self._konto(), self.pf_quelle
        if not konto or not quelle or not self.pf_ordner or self.lauf is not None or self.arbeit:
            return                                         # erst nach „Ordner laden“ (beim Start nichts übers Netz)
        self._zaehl_nr += 1
        nr, ungelesen, tage = self._zaehl_nr, self.pf_ungelesen.isChecked(), self.pf_tage_wert
        verbinden = self._verbinder(konto)
        self.pf_zaehlt = True; self._mail_info()

        def lauf():
            try:
                n = pf.mails_zaehlen(verbinden, quelle, ungelesene_auslassen=ungelesen, seit_tage=tage or None)
            except Exception:  # noqa: BLE001 — nur eine Anzeige; „Vorschlag erstellen“ meldet Fehler selbst
                n = None
            self.bote.erledigt.emit(lambda: self._gezaehlt(nr, n))
        threading.Thread(target=lauf, daemon=True).start()

    def _gezaehlt(self, nr: int, n):
        if nr != self._zaehl_nr:
            return
        self.pf_zaehlt, self.pf_zahl = False, n
        self._mail_info(); self._knoepfe()

    def _mail_info(self):
        if not self._konto():
            self.p_info.setText("Noch wird nichts verändert."); self.p_dauer.setText(""); return
        q = self._quelle_titel() if self.pf_quelle else ""
        zeitraum = dict(TAGE_WAHL).get(self.pf_tage_wert, "alle")
        if not q:
            self.p_info.setText("Noch wird nichts verändert."); self.p_dauer.setText(""); return
        hoechst = self.pf_max.value()
        if isinstance(self.pf_zahl, int):
            k = min(self.pf_zahl, hoechst)
            menge = (f"<b>{_zahl(hoechst)} von {_zahl(self.pf_zahl)} Mails</b>" if self.pf_zahl > hoechst else
                     f"<b>{_anzahl(k, 'Mail', 'Mails')}</b>")
            self.p_info.setText(f"{menge} aus „{_h(q)}“, {zeitraum} · noch wird nichts verändert")
            self.p_dauer.setText(f"Geschätzte Dauer: <b>{af.dauer_text(k * af.tempo(self.prot, 'mail'))}</b> für {_anzahl(k, 'Mail', 'Mails')}."
                                 if k else "")
        else:
            self.p_info.setText(f"{'Mails werden gezählt … · ' if self.pf_zaehlt else ''}Mails aus „{_h(q)}“, {zeitraum} · "
                                "noch wird nichts verändert")
            self.p_dauer.setText("")

    def archiv_waehlen(self):
        start = self.pf_archiv or (Path.home() / "Documents")
        pfad = QFileDialog.getExistingDirectory(self, "Ordner für die .eml-Kopien wählen", str(start))
        if pfad:
            self.archiv_setzen(pfad)

    def archiv_setzen(self, pfad) -> bool:
        fehler = af.ordner_pruefen(pfad, app_ordner=einstellungen.ORDNER)
        if fehler:
            QMessageBox.warning(self, "Postfach", fehler); return False
        self.pf_archiv = Path(os.path.realpath(pfad)); self.pf_archiv_text.setText(_kurz(self.pf_archiv))
        self.pf_archiv_haken.setChecked(True); self._pf_einstellung_merken()
        return True

    def _im_hintergrund(self, text: str, arbeit, fertig):
        """arbeit() im Hintergrund, danach fertig(ergebnis, fehler) im Hauptthread."""
        self.arbeit = text; self._knoepfe(); self._meldung(text)
        if self.stapel.currentIndex() == self.seiten_index["mail_auswahl"]:
            self._pf_ordner_zeigen()

        def lauf():
            try:
                erg, fehler = arbeit(), None
            except Exception as ex:  # noqa: BLE001 — jede Störung als Text in die Oberfläche
                erg, fehler = None, ex
            self.bote.erledigt.emit(lambda: self._hintergrund_fertig(fertig, erg, fehler))
        threading.Thread(target=lauf, daemon=True).start()

    def _hintergrund_fertig(self, fertig, erg, fehler):
        self.arbeit = None
        if self.stand_text.text() and not fehler:
            self._meldung("")
        try:
            fertig(erg, fehler)
        finally:
            self._knoepfe()
            if self.stapel.currentIndex() == self.seiten_index["mail_auswahl"]:
                self._pf_ordner_zeigen(); self._mail_info()

    # ---------- Vorschlag erstellen ----------
    def _engine_bereit(self):
        engine = self.engine_holen()
        if not engine or not engine.bereit():
            self._modell_bereit = False
            self._meldung(f"{MODELL_AUS} (und warten, bis „bereit“ dasteht). Bis dahin wird nichts gelesen und nichts verändert.", ROT)
            self._knoepfe()
            return None
        self._modell_bereit = True
        return engine

    def vorschlag_starten(self):
        if self.quelle == POSTFACH:
            return self._mail_vorschlag_starten()
        if self.wurzel is None or self.lauf is not None:
            return
        engine = self._engine_bereit()
        if not engine:
            return
        if not self.wurzel.is_dir():
            self._meldung(f"Den Ordner „{_kurz(self.wurzel)}“ gibt es nicht mehr.", ROT); return
        auswahl = self.auswahl()
        if af.ganzer_ordner(auswahl):
            self._meldung("Bei mindestens einem Ordner „Aufräumen“ wählen — nur deren Dateien werden einsortiert.", ROT); return
        if self.eintraege and QMessageBox.question(self, "Aufräumen", "Den bisherigen Vorschlag verwerfen und neu erstellen?") != QMessageBox.Yes:
            return
        self.eintraege = []; self.kachel[ORDNER] = "alle"
        self.vorschlag_auswahl = auswahl
        self.frueher = af.fruehere_laeufe(self.prot, self.wurzel)
        self.lauf = af.Vorschlagslauf(self.wurzel, lambda s, t: engine.json_fragen(s, t), auswahl=self.vorschlag_auswahl,
                                      frueher=self.frueher, unterordner=self.unterordner.isChecked(),
                                      max_dateien=self.max_dateien.value(), seiten=self.seiten.value(), inhalt=self.inhalt.isChecked(),
                                      stand=self.bote.stand.emit, eintrag=self.bote.eintrag.emit)
        self._tempo_art = "datei" if self.inhalt.isChecked() else "datei_ohne_inhalt"
        self._lauf_starten()

    def _mail_vorschlag_starten(self):
        konto, quelle = self._konto(), self.pf_quelle
        if not konto or not quelle or self.lauf is not None or self.arbeit:
            return
        engine = self._engine_bereit()
        if not engine:
            return
        if self.eintraege and QMessageBox.question(self, "Postfach", "Den bisherigen Vorschlag verwerfen und neu erstellen?") != QMessageBox.Yes:
            return
        self.eintraege = []; self.kachel[POSTFACH] = "alle"
        o = next((x for x in self.pf_ordner if x["roh"] == quelle), None)
        self.pf_meta = {"konto_id": konto["id"], "konto": {x: konto.get(x) for x in ("id", "adresse", "anbieter")}, "quelle": quelle,
                        "quelle_anzeige": (o.get("anzeige") or o.get("name")) if o else pf.utf7_dekodieren(quelle), "uidvalidity": None,
                        "ungelesen": self.pf_ungelesen.isChecked()}
        self._pf_einstellung_merken()
        self.lauf = pf.MailVorschlagslauf(self._verbinder(konto), quelle, lambda s, t: engine.json_fragen(s, t),
                                          frueher=pf.fruehere_ziele(self.pf_prot, konto["id"]), max_mails=self.pf_max.value(),
                                          neueste_zuerst=not self.pf_aelteste.isChecked(), seit_tage=self.pf_tage_wert or None,
                                          ungelesene_auslassen=self.pf_ungelesen.isChecked(),
                                          stand=self.bote.stand.emit, eintrag=self.bote.eintrag.emit)
        self._tempo_art = "mail"
        self._lauf_starten()

    def _lauf_starten(self):
        self._lauf_beginn = time.monotonic()
        self._meldung("")
        self.v_lauf_titel.setText("Startet …"); self.v_lauf_text.setText(""); self.balken.setRange(0, 0)
        self.v_lauf.show()
        self.schritt_setzen(self._schritt_von("vorschlag"))
        lauf = self.lauf

        def arbeit():
            try:
                erg = lauf.laufen()
            except Exception as e:  # noqa: BLE001 — jede Störung als Text in die Oberfläche
                erg = {"eintraege": [], "abgebrochen": False, "zu_viele": False, "gesamt": 0, "fehler": str(e)}
            self.bote.fertig.emit(erg)
        threading.Thread(target=arbeit, daemon=True).start()
        self._knoepfe()

    def abbrechen(self):
        if self.lauf:
            self.lauf.abbrechen(); self.v_lauf_titel.setText("Wird nach dem aktuellen Eintrag angehalten …")

    def _stand(self, i: int, n: int, text: str):
        if not n:
            self.balken.setRange(0, 0); self.v_lauf_titel.setText(text); self.v_lauf_text.setText("")
            return
        self.balken.setRange(0, n); self.balken.setValue(min(i, n))
        if text == "fertig":
            return
        vergangen = time.monotonic() - self._lauf_beginn
        je = vergangen / i if i > 0 else af.tempo(self.prot, getattr(self, "_tempo_art", "datei"))
        self.v_lauf_titel.setText(f"Die KI liest … {i + 1} von {n}")
        self.v_lauf_text.setText(f"· {text} · {af.rest_text(je * (n - i))}")

    def _eintrag(self, e: dict):
        self.eintraege.append(e)
        if not self._gruppen_uhr.isActive():
            self._gruppen_uhr.start()
        self._kacheln_auffrischen(); self._vorschlag_info()
        if len(self.eintraege) % 10 == 0:
            self._speichern()

    def _fertig(self, erg: dict):
        self.lauf = None
        self.v_lauf.hide()
        mail = self.quelle == POSTFACH
        if mail:
            for k in ("uidvalidity", "quelle_anzeige", "gesperrt", "trenner"):
                if erg.get(k) is not None:
                    self.pf_meta[k] = erg[k]
            if erg.get("vorhanden"):
                self.pf_vorhanden = erg["vorhanden"]
        elif erg.get("vorhanden") is not None:
            self.vorhanden = erg["vorhanden"]
        if not erg.get("abgebrochen") and not erg.get("fehler") and self.eintraege:
            af.tempo_merken(self.prot, getattr(self, "_tempo_art", "datei"), (time.monotonic() - self._lauf_beginn) / len(self.eintraege))
        z = af.kacheln_zaehlen(self.eintraege, self._vh())
        einheit = ("Mail", "Mails") if mail else ("Datei", "Dateien")
        teile = [f"{_anzahl(z['einsortieren'], 'Vorschlag', 'Vorschläge')}"] + [
            f"{z[k]} {t}" for k, t in (("unklar", "unklar"), ("doppelt", "doppelt")) if z[k]]
        satz = ("Angehalten — " if erg.get("abgebrochen") else "Fertig — ") + ", ".join(teile) + "."
        if erg.get("zu_viele"):
            if mail:
                satz += f" Es gibt mehr Mails, als „höchstens“ erlaubt — nur {self.pf_max.value()} sind dabei. Nach dem Ausführen einfach noch einmal."
            else:
                satz += " Weitere Dateien übrig — nach dem Ausführen einfach noch einmal „Vorschlag erstellen“."
        if erg.get("meldungen"):
            satz += " " + " · ".join(erg["meldungen"][:3]) + "."
        if not erg.get("gesamt") and not erg.get("fehler"):
            satz = ("Hier gibt es keine passenden Mails (ungelesene und als gelöscht markierte werden ausgelassen)." if mail else
                    "Hier gibt es keine Dateien zum Aufräumen (versteckte Dateien, Verweise und Pakete werden ausgelassen).")
        if erg.get("fehler"):
            self._meldung(f"{satz} {erg['fehler']}", ROT)
        else:
            self._meldung(satz + f" Jetzt prüfen und „Ausführen“ — {einheit[1]} ohne Häkchen bleiben, wo sie sind." if self.eintraege
                          else satz, GRUEN if self.eintraege else GRAU)
        self._gruppen_uhr.stop()
        self._vorschlag_zeigen()
        self._speichern(); self._knoepfe()

    # ---------- ② Vorschlag prüfen ----------
    def _vorschlag_zeigen(self):
        self.v_lauf.setVisible(self.lauf is not None)
        self._kacheln_auffrischen(); self._gruppen_aufbauen(); self._vorschlag_info()

    def kachel_setzen(self, schluessel: str):
        if not schluessel:
            return
        self.kachel[self.quelle] = schluessel
        self._kacheln_auffrischen(); self._gruppen_aufbauen()
        if self.lauf is None:
            self._speichern()

    def _kacheln_auffrischen(self):
        mail = self.quelle == POSTFACH
        titel = af.KACHELN_MAIL if mail else af.KACHELN_DATEI
        z = af.kacheln_zaehlen(self.eintraege, self._vh())
        for (c, zahl, text), k in zip(self.kachel_knoepfe, titel):
            c.setProperty("schluessel", k)
            zahl.setText(_zahl(z.get(k, 0))); text.setText(titel[k])
            _eigenschaft(zahl, "ton", KACHEL_TON.get(k))
            c.an(self.kachel[self.quelle] == k)

    def _vorschlag_info(self):
        a = af.auswahl_zaehlen(self.eintraege)
        t = f"<b>{_zahl(a['gewaehlt'])} von {_zahl(a['gesamt'])}</b> ausgewählt"
        if self.quelle == ORDNER and a["namen"]:
            t += f" · <b>{_zahl(a['namen'])}</b> {'bekommt' if a['namen'] == 1 else 'bekommen'} einen neuen Namen"
        self.v_info.setText(t)
        self.v_leer.setVisible(not self.eintraege and self.lauf is None)
        if getattr(self, "_aufgebaut", False):
            self.ausfuehren_knopf.setEnabled(self.lauf is None and not self.arbeit and a["gewaehlt"] > 0)

    def _ziele_zur_wahl(self) -> list:
        if self.quelle == POSTFACH:
            gesperrt = self.pf_meta.get("gesperrt") or []
            quelle = (self.pf_meta.get("quelle_anzeige") or "").casefold()
            return [o for o in af.ziele_zur_wahl(self.eintraege, self.pf_vorhanden, gesperrt)
                    if o.casefold() != quelle and not pf.mail_ziel_sperre(o, gesperrt, self.pf_meta.get("trenner"))]
        return af.ziele_zur_wahl(self.eintraege, self.vorhanden, self._gesperrt())

    def _gruppen_aufbauen(self):
        """Den Vorschlag nach Zielordner gruppiert zeigen (gefiltert nach der gewählten Kachel)."""
        self._gruppen_uhr.stop()
        _leeren(self.v_gruppen_lay); self._zeilen = {}
        mail = self.quelle == POSTFACH
        ziele = self._ziele_zur_wahl()
        einheit = ("Mail", "Mails") if mail else ("Datei", "Dateien")
        for g in af.gruppen_bilden(self.eintraege, self._vh(), self.kachel[self.quelle]):
            rahmen = QFrame(); rahmen.setObjectName("gruppe")
            v = QVBoxLayout(rahmen); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(0)
            kopf = QFrame(); kopf.setObjectName("gruppenkopf")
            h = QHBoxLayout(kopf); h.setContentsMargins(14, 10, 14, 10); h.setSpacing(10)
            alle = QCheckBox(); alle.setToolTip("Alle in dieser Gruppe ausführen bzw. keine")
            alle.clicked.connect(lambda _c=False, ind=list(g["indizes"]): self.gruppe_setzen(ind))
            h.addWidget(alle)
            if g["art"] == "unklar":
                titel, plakette = "Nicht zugeordnet", ("unklar · bitte wählen", "rot")
            elif g["art"] == "doppelt":
                titel, plakette = ("Doppelt (gleiche Nachricht)" if mail else "Doppelt (gleicher Inhalt)"), ("doppelt", "gelb")
            else:
                titel = g["titel"] or (f"(oberste Ebene von „{self.wurzel.name}“)" if self.wurzel else "(oberste Ebene)")
                plakette = ("neuer Ordner", "neu") if g["neu"] else None
            h.addWidget(_label(titel, "gruppentitel", wrap=False))
            h.addWidget(_klein(_anzahl(len(g["indizes"]), *einheit)))
            if plakette:
                p = QLabel(plakette[0]); p.setObjectName("plakette"); p.setProperty("art", plakette[1]); h.addWidget(p)
            h.addStretch()
            if g["art"] == "ziel":
                h.addWidget(_link("Ordner umbenennen", lambda _c=False, alt=g["titel"]: self._gruppe_umbenennen_fragen(alt)))
            v.addWidget(kopf)
            for i in g["indizes"]:
                z = VorschlagZeile(self, i, ziele)
                v.addWidget(z); self._zeilen[i] = z
            rahmen.alle = alle; rahmen.indizes = g["indizes"]
            self._gruppenkopf_haken(rahmen)
            self.v_gruppen_lay.addWidget(rahmen)
        self.v_leer.setVisible(not self.eintraege and self.lauf is None)

    def _gruppenkopf_haken(self, rahmen):
        e = [self.eintraege[i] for i in rahmen.indizes]
        aktiv = [af.zeile_aktiv(x) for x in e]
        rahmen.alle.setEnabled(any(af.zeile_waehlbar(x) or af.zeile_aktiv(x) for x in e))
        rahmen.alle.setCheckState(Qt.Checked if aktiv and all(aktiv) else Qt.PartiallyChecked if any(aktiv) else Qt.Unchecked)

    def _gruppenkoepfe(self):
        for i in range(self.v_gruppen_lay.count()):
            w = self.v_gruppen_lay.itemAt(i).widget()
            if w is not None and hasattr(w, "alle"):
                self._gruppenkopf_haken(w)

    def _nach_aenderung(self, neu_aufbauen: bool = False, indizes=()):
        if neu_aufbauen:
            self._gruppen_aufbauen()
        else:
            for i in indizes:
                if i in self._zeilen:
                    self._zeilen[i].auffrischen()
            self._gruppenkoepfe()
        self._kacheln_auffrischen(); self._vorschlag_info()
        if self.lauf is None:
            self._speichern()
        self._knoepfe()

    def zeile_an(self, i: int, an: bool):
        af.zeile_setzen(self.eintraege[i], an)
        self._nach_aenderung(indizes=(i,))

    def name_an(self, i: int, an: bool):
        e = self.eintraege[i]
        if an and not af.kann_setzen(e, "umbenennen"):
            return
        e["umbenennen"] = bool(an)
        self._nach_aenderung(indizes=(i,))

    def gruppe_setzen(self, indizes: list):
        """Häkchen im Gruppenkopf: alle aktiv → alle aus, sonst alle an (wo es geht)."""
        alle_an = all(af.zeile_aktiv(self.eintraege[i]) for i in indizes)
        for i in indizes:
            af.zeile_setzen(self.eintraege[i], not alle_an)
        self._nach_aenderung(indizes=indizes)

    def _gesperrt(self) -> list:
        return self.vorschlag_auswahl["ordner"] + self.vorschlag_auswahl["auslassen"]

    def _ziel_sperre(self, o: str) -> str | None:
        """Warum dieser Zielordner nicht geht — Dateien: aufzuräumende/ausgeschlossene Ordner; Mails: Sonderordner (Papierkorb …)."""
        if not o:
            return None
        if self.quelle == POSTFACH:
            return pf.mail_ziel_sperre(o, self.pf_meta.get("gesperrt") or [], self.pf_meta.get("trenner"))
        return af.ziel_gesperrt(o, self._gesperrt())

    def ziel_setzen(self, i: int, text: str, neu_aufbauen: bool = True) -> str | None:
        """Zielordner eines Eintrags ändern (Stift, „— Ordner wählen —“). Ungültig → Fehlertext, nichts geändert."""
        e = self.eintraege[i]
        mail = self.quelle == POSTFACH
        t = (text or "").strip()
        if mail and not t:
            e.pop("ordner_ungueltig", None); e.pop("ordner_grund", None)            # Mails: leer = kein Ziel (bleibt liegen)
            e["ordner"], e["verschieben"] = "", False
        else:
            o = af.ordner_normalisieren(t, leer_erlaubt=not mail)
            sperre = self._ziel_sperre(o) if o else None
            if o is None or sperre:
                return sperre or UNGUELTIG_ORDNER
            e.pop("ordner_ungueltig", None); e.pop("ordner_grund", None)
            if o != e.get("ordner") or e.get("status") in ("unklar", "fehler"):
                e["ordner"] = o
                if e.get("status") in ("unklar", "fehler") and (o or not mail):
                    e["status"], e["grund"] = "hand", "Zielordner von dir"
                e["verschieben"] = bool(o) or e.get("status") not in ("unklar", "fehler")
                af.status_auffrischen(e)
        if neu_aufbauen:
            self._nach_aenderung(neu_aufbauen=True)
        return None

    def name_setzen(self, i: int, text: str, neu_aufbauen: bool = True) -> str | None:
        """Neuen Dateinamen ändern (ohne Endung — sie bleibt immer gleich). Leer = Name bleibt."""
        e = self.eintraege[i]
        text = (text or "").strip()
        endung = Path(e["pfad"]).suffix if Path(e["pfad"]).stem else ""
        n = af.name_normalisieren(text, endung) if text else ""
        if n is None:
            return UNGUELTIG_NAME
        e.pop("name_ungueltig", None)
        if n != e.get("name"):
            e["name"] = n
            e["umbenennen"] = bool(n) and (af.zeile_aktiv(e) or e.get("status") == "bleibt" or bool(e.get("verschieben")))
        if neu_aufbauen:
            self._nach_aenderung(neu_aufbauen=True)
        return None

    def zeile_aendern(self, i: int):
        if self.arbeit:
            return
        d = AendernDialog(self, i, self._ziele_zur_wahl())
        if d.exec() == QDialog.Accepted:
            self._nach_aenderung(neu_aufbauen=True)

    def _gruppe_umbenennen_fragen(self, alt: str):
        n = sum(1 for e in self.eintraege if (e.get("ordner") or "") == alt or (e.get("ordner") or "").startswith(alt + "/"))
        neu, ok = QInputDialog.getText(self, "Ordner umbenennen", f"Neuer Name für „{alt}“ — gilt für alle {n} Einträge darin:", text=alt)
        if ok:
            fehler = self.gruppe_umbenennen(alt, neu)
            if fehler:
                QMessageBox.warning(self, "Aufräumen", fehler)

    def gruppe_umbenennen(self, alt: str, neu_text: str) -> str | None:
        """Einen vorgeschlagenen Ordner umbenennen — gilt für alle Einträge, die dorthin sollen (z. B. „Rechnung“ und „Rechnungen“
        zusammenlegen). Ungültig → Fehlertext."""
        neu = af.ordner_normalisieren(neu_text)
        sperre = self._ziel_sperre(neu) if neu else None
        if neu is None or sperre:
            return sperre or UNGUELTIG_ORDNER
        if neu != alt:
            af.ordner_umbenennen(self.eintraege, alt, neu)
        self._nach_aenderung(neu_aufbauen=True)
        return None

    def sichtbare_indizes(self) -> list[int]:
        """Indizes der Einträge, die die gewählte Kachel gerade zeigt."""
        return [i for g in af.gruppen_bilden(self.eintraege, self._vh(), self.kachel[self.quelle]) for i in g["indizes"]]

    # ---------- Ausführen ----------
    def ausfuehren(self):
        if self.quelle == POSTFACH:
            return self._mail_ausfuehren()
        if self.wurzel is None or self.lauf is not None:
            return
        n, ungueltig = 0, 0
        for e in self.eintraege:
            try:
                n += af.aktion(e) is not None
            except af.AufraeumFehler:
                ungueltig += 1
        if not n:
            self._meldung("Nichts ausgewählt — bei den Dateien „ausführen“ anhaken.", GELB); return
        frage = (f"{n} Dateien in „{_kurz(self.wurzel)}“ verschieben bzw. umbenennen?\n\n"
                 "Es wird nichts gelöscht und nichts überschrieben — gibt es den Namen schon, kommt „ (2)“ dazu. Jede Aktion steht "
                 "im Protokoll; „Rückgängig“ stellt alles wieder her.")
        if ungueltig:
            frage += f"\n\n{ungueltig} Einträge mit ungültigem Ordner oder Namen werden übersprungen."
        if QMessageBox.question(self, "Aufräumen", frage) != QMessageBox.Yes:
            return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            erg = af.ausfuehren(self.wurzel, self.eintraege, self.prot, auswahl=self.vorschlag_auswahl)
        except Exception as ex:  # noqa: BLE001 — z. B. Protokoll nicht schreibbar: dann wurde die betroffene Datei NICHT verschoben
            QApplication.restoreOverrideCursor()
            self.laeufe_zeigen()
            QMessageBox.warning(self, "Aufräumen", f"Angehalten: {ex}\n\nOhne Protokoll wird nichts verschoben. Bereits Erledigtes steht "
                                                   "im Protokoll und lässt sich rückgängig machen.")
            return
        QApplication.restoreOverrideCursor()
        erledigt = set(erg["erledigt"])
        self.eintraege = [e for i, e in enumerate(self.eintraege) if i not in erledigt]
        self.vorhanden = af.vorhandene_ordner(self.wurzel)
        self.frueher = af.fruehere_laeufe(self.prot, self.wurzel)
        self.auswahl_aufbauen()
        self._speichern()
        self._ergebnis[ORDNER] = self._ergebnis_dateien(erg)
        self._fertig_gelaufen[ORDNER] = True
        self._meldung("")
        self.schritt_setzen(self._schritt_von("erledigt"))

    def _lauf(self, prot: Path, lauf_id: str | None) -> dict | None:
        return next((l for l in af.laeufe(prot) if l["id"] == lauf_id), None) if lauf_id else None

    def _unklar_text(self, mail: bool) -> str | None:
        unklar = [e for e in self.eintraege if e.get("status") in ("unklar", "fehler")]
        if not unklar:
            return None
        if mail:
            wo = Counter(pf.ordner_titel(e.get("liegt_in") or "") for e in unklar).most_common()
            return f"{_anzahl(len(unklar), 'unklare bleibt', 'unklare bleiben')} im {wo[0][0]}" if len(wo) == 1 and wo[0][0] == "Posteingang" \
                else f"{_anzahl(len(unklar), 'unklare bleibt', 'unklare bleiben')} in {_aufzaehlung([w for w, _ in wo], 3)}"
        wo = Counter(af.liegt_in(e) or (self.wurzel.name if self.wurzel else "") for e in unklar).most_common()
        return f"{_anzahl(len(unklar), 'unklare liegt', 'unklare liegen')} weiter in {_aufzaehlung([w for w, _ in wo], 3)}"

    def _ergebnis_dateien(self, erg: dict) -> dict:
        n = erg["anzahl"]
        zus = af.lauf_zusammenfassung(self._lauf(self.prot, erg.get("lauf")) or {}) if erg.get("lauf") else {"angelegt": []}
        if erg["verschoben"]:
            titel = f"{_anzahl(n, 'Datei', 'Dateien')} einsortiert"
        elif n:
            titel = f"{_anzahl(n, 'Datei', 'Dateien')} umbenannt"
        else:
            titel = "Nichts verändert"
        teile = []
        angelegt = zus.get("angelegt") or []
        if angelegt:
            teile.append(f"1 neuer Ordner angelegt („{angelegt[0]}“)" if len(angelegt) == 1 else
                         f"{len(angelegt)} neue Ordner angelegt ({', '.join(angelegt[:4])}{' …' if len(angelegt) > 4 else ''})")
        if erg["verschoben"] and erg["umbenannt"]:
            teile.append(f"{_anzahl(erg['umbenannt'], 'Datei', 'Dateien')} umbenannt")
        if erg["zusatz"]:
            teile.append(f"{erg['zusatz']} mit Zusatz „(2)“, weil der Name schon belegt war")
        unklar = self._unklar_text(False)
        if unklar:
            teile.append(unklar)
        leer = erg.get("leere_ordner") or []
        if len(leer) == 1:
            teile.append(f"„{leer[0]}“ ist jetzt leer und bleibt stehen")
        elif leer:
            teile.append(f"{len(leer)} Ordner sind jetzt leer und bleiben stehen ({', '.join(leer[:4])}{' …' if len(leer) > 4 else ''})")
        details = []
        if erg["fehler"]:
            details = [f"{len(erg['fehler'])} übersprungen:"] + [f"• {t}" for _p, t in erg["fehler"][:12]]
            if len(erg["fehler"]) > 12:
                details.append(f"… und {len(erg['fehler']) - 12} weitere")
        return {"titel": titel, "text": " · ".join(teile) + ("." if teile else ""), "details": "\n".join(details),
                "lauf": erg.get("lauf")}

    def _mail_ausfuehren(self):
        if self.lauf is not None or self.arbeit:
            return
        plan, ungueltig = pf.plan_mails(self.eintraege)
        if not plan:
            self._meldung("Nichts ausgewählt — bei den Mails „ausführen“ anhaken.", GELB); return
        konto = self._konto(self.pf_meta.get("konto_id"))
        if not konto:
            QMessageBox.warning(self, "Postfach", "Das Konto dieses Vorschlags ist nicht mehr eingerichtet — bitte erst wieder hinzufügen."); return
        archiv = None
        if self.pf_archiv_haken.isChecked():
            if not self.pf_archiv or not self.pf_archiv.is_dir():
                QMessageBox.warning(self, "Postfach", "Für die .eml-Kopien zuerst einen Ordner wählen (oder das Häkchen entfernen)."); return
            archiv = self.pf_archiv
        frage = (f"{len(plan)} Mails im Konto „{konto['adresse']}“ verschieben?\n\nEs wird nichts gelöscht — die Mails kommen nur in andere "
                 "Ordner (Papierkorb, Spam, Gesendet und Entwürfe sind nie Ziel). Fehlende Ordner werden angelegt. Jede Aktion steht im "
                 "Protokoll; „Rückgängig“ holt die Mails zurück.")
        if archiv:
            frage += f"\n\nVorher kommt je Mail eine Kopie (.eml) nach „{_kurz(archiv)}“."
        if ungueltig:
            frage += f"\n\n{len(ungueltig)} Einträge ohne gültigen Zielordner werden übersprungen."
        if QMessageBox.question(self, "Postfach", frage) != QMessageBox.Yes:
            return
        eintraege, meta = self.eintraege, {**self.pf_meta, "konto": konto}
        verbinden = self._verbinder(konto)

        def arbeit():
            return pf.mail_ausfuehren(verbinden, meta, eintraege, self.pf_prot, archiv=archiv,
                                      melden=lambda i, n: self.bote.erledigt.emit(lambda: self._meldung(f"Mails werden verschoben … {i} von {n}")))

        def fertig(erg, fehler):
            if fehler is not None:
                self._meldung(f"Angehalten: {fehler}", ROT)
                QMessageBox.warning(self, "Postfach", f"Angehalten: {fehler}\n\nBereits Erledigtes steht im Protokoll und lässt sich "
                                                      "rückgängig machen.")
                self.laeufe_zeigen()
                return
            erledigt = set(erg["erledigt"])
            self._eintraege[POSTFACH] = [e for i, e in enumerate(eintraege) if i not in erledigt]
            self.pf_vorhanden = sorted(set(self.pf_vorhanden) | set(erg["ordner_angelegt"]), key=str.casefold)
            self._speichern()
            self._ergebnis[POSTFACH] = self._ergebnis_mails(erg, meta)
            self._fertig_gelaufen[POSTFACH] = True
            self.pf_ordner, self.pf_anzahl, self.pf_zahl = [], {}, None          # Anzahlen haben sich geändert
            self._meldung("")
            self.schritt_setzen(self._schritt_von("erledigt"))
        self._im_hintergrund("Mails werden verschoben …", arbeit, fertig)

    def _ergebnis_mails(self, erg: dict, meta: dict) -> dict:
        n = erg["anzahl"]
        titel = f"{_anzahl(n, 'Mail', 'Mails')} verschoben" if n else "Nichts verschoben"
        teile = []
        angelegt = erg.get("ordner_angelegt") or []
        if angelegt:
            teile.append(f"1 neuer Ordner „{angelegt[0]}“" if len(angelegt) == 1 else
                         f"{len(angelegt)} neue Ordner ({', '.join(angelegt[:4])}{' …' if len(angelegt) > 4 else ''})")
        if erg.get("archiviert"):
            teile.append(f"{_anzahl(erg['archiviert'], 'Kopie', 'Kopien')} als .eml abgelegt")
        unklar = self._unklar_text(True)
        if unklar:
            teile.append(unklar)
        teile.append("nichts gelöscht" + (", Ungelesene unberührt" if meta.get("ungelesen", True) else ""))
        details = []
        if erg["art"].get("kopiert+markiert"):
            details.append("Dein Server kann Mails nicht direkt verschieben: sie wurden kopiert und die Originale nur als gelöscht "
                           "markiert (endgültig entfernt das erst dein Mailprogramm).")
        if erg["fehler"]:
            details += [f"{len(erg['fehler'])} übersprungen:"] + [f"• {p}: {t}" for p, t in erg["fehler"][:12]]
            if len(erg["fehler"]) > 12:
                details.append(f"… und {len(erg['fehler']) - 12} weitere")
        return {"titel": titel, "text": " · ".join(teile) + ".", "details": "\n".join(details), "lauf": erg.get("lauf")}

    # ---------- ③/④ Erledigt & Verlauf ----------
    def laeufe_zeigen(self):
        mail = self.quelle == POSTFACH
        laeufe = af.laeufe(self._prot_aktuell())
        if not mail:
            laeufe = [l for l in laeufe if l["art"] != POSTFACH]
        neuester = next((l["id"] for l in laeufe if not l["rueckgaengig"]), None)
        # Ergebnis-Karte
        erg = self._ergebnis[self.quelle]
        if erg is None and laeufe:
            l = laeufe[0]
            zus = af.lauf_zusammenfassung(l)
            n = zus["anzahl"] if mail else l["anzahl"]
            if l["rueckgaengig"]:
                erg = {"titel": "Letzter Lauf zurückgenommen", "text": f"{_wann(l['beginn'])} · zurückgenommen am {_zeit_kurz(l['rueckgaengig'])}.",
                       "details": "", "lauf": None}
            else:
                teile = [_wann(l["beginn"])]
                if zus["angelegt"]:
                    teile.append(_anzahl(len(zus["angelegt"]), "neuer Ordner", "neue Ordner") + f" ({', '.join(zus['angelegt'][:4])})")
                if not mail and zus["umbenannt"]:
                    teile.append(f"{_anzahl(zus['umbenannt'], 'Datei', 'Dateien')} umbenannt")
                erg = {"titel": f"Letzter Lauf: {_anzahl(n, 'Mail', 'Mails')} verschoben" if mail else
                       f"Letzter Lauf: {_anzahl(n, 'Datei', 'Dateien')} einsortiert", "text": " · ".join(teile) + ".", "details": "",
                       "lauf": l["id"]}
        if erg:
            self.e_titel.setText(erg["titel"]); self.e_text.setText(erg["text"])
            self.e_details.setText(erg.get("details") or ""); self.e_details.setVisible(bool(erg.get("details")))
            self.zurueck_knopf.setVisible(bool(erg.get("lauf")) and erg.get("lauf") == neuester)
        self.e_ergebnis.setVisible(bool(erg))
        # Verlauf
        _leeren(self.e_verlauf_box); self.verlauf_knoepfe = {}; self._verlauf = []
        for n_, l in enumerate(laeufe[:20]):
            if n_:
                t = QFrame(); t.setObjectName("trenner"); t.setFixedHeight(1); self.e_verlauf_box.addWidget(t)
            zeile = QWidget(); h = QHBoxLayout(zeile); h.setContentsMargins(0, 9, 0, 9); h.setSpacing(10)
            tv = QVBoxLayout(); tv.setSpacing(1)
            if l["art"] == POSTFACH:
                zus = af.lauf_zusammenfassung(l)
                text = (f"<b>{_h(_wann(l['beginn']))}</b> · {_h(l['konto'])} · {_h(pf.ordner_titel(l['quelle_anzeige']))} · "
                        f"{_anzahl(zus['anzahl'], 'Mail', 'Mails')}")
                zweite = ""
            else:
                zus = af.lauf_zusammenfassung(l)
                text = (f"<b>{_h(_wann(l['beginn']))}</b> · {_h(_kurz(l['wurzel']))} · {_anzahl(l['anzahl'], 'Datei', 'Dateien')}")
                ziele = [f"{o or '(oberste Ebene)'} ({k})" for o, k in zus["ziele"]]
                zweite = ", ".join(ziele[:8]) + (" …" if len(ziele) > 8 else "")
            if l["rueckgaengig"]:
                zweite = f"zurückgenommen am {_zeit_kurz(l['rueckgaengig'])}"
            tv.addWidget(_label(text, rich=True))
            if zweite:
                tv.addWidget(_klein(zweite))
            h.addLayout(tv, 1)
            if l["rueckgaengig"]:
                p = QLabel("zurückgenommen"); p.setObjectName("plakette"); p.setProperty("art", "gruen"); h.addWidget(p, 0, Qt.AlignVCenter)
            else:
                b = QPushButton("Rückgängig"); aktiv = l["id"] == neuester
                b.setProperty("aktiv", aktiv); b.setEnabled(aktiv and not (self.lauf is not None or self.arbeit))
                b.setToolTip("" if aktiv else "Erst die neueren Läufe zurücknehmen")
                b.clicked.connect(lambda _c=False, lid=l["id"]: self.rueckgaengig(lid))
                h.addWidget(b, 0, Qt.AlignVCenter); self.verlauf_knoepfe[l["id"]] = b
            self.e_verlauf_box.addWidget(zeile)
            self._verlauf.append({"id": l["id"], "text": f"{text} {zweite}", "offen": not l["rueckgaengig"], "aktiv": l["id"] == neuester})
        if len(laeufe) > 20:
            self.e_verlauf_box.addWidget(_klein(f"… und {len(laeufe) - 20} ältere (im Protokollordner)"))
        if not laeufe:
            self.e_verlauf_box.addWidget(_klein("Noch kein Lauf ausgeführt."))
        # Noch zu tun
        unklar = [e for e in self.eintraege if e.get("status") in ("unklar", "fehler")]
        self.e_todo.setVisible(bool(unklar))
        if unklar:
            self.e_todo_text.setText(f"{_anzahl(len(unklar), 'Mail', 'Mails') if mail else _anzahl(len(unklar), 'Datei', 'Dateien')} "
                                     f"{'hat' if len(unklar) == 1 else 'haben'} die KI nicht zuordnen können — "
                                     f"{'sie bleibt' if len(unklar) == 1 else 'sie bleiben'} unverändert liegen.")
            self.e_todo_knopf.setText("Zu den unklaren Mails" if mail else "Zu den unklaren Dateien")
        self.e_info.setText(("Fertig. " if self._fertig_gelaufen[self.quelle] else "") + f"Protokolle liegen in {_kurz(self._prot_aktuell())}")
        self._knoepfe()

    def verlauf_eintraege(self) -> list[dict]:
        """Für Tests: die Zeilen des Verlaufs ({id, text, offen, aktiv}), neueste zuerst."""
        return list(self._verlauf)

    def rueckgaengig(self, lauf_id: str | None = None):
        """Den neuesten offenen Lauf zurücknehmen (ältere erst, wenn die neueren zurückgenommen sind)."""
        if self.lauf is not None or self.arbeit:
            return
        if self.quelle == POSTFACH:
            return self._mail_rueckgaengig(lauf_id)
        offen = [l for l in af.laeufe(self.prot) if not l["rueckgaengig"] and l["art"] != POSTFACH]
        if not offen:
            return
        l = offen[0]
        if lauf_id and lauf_id != l["id"]:
            self._meldung("Erst die neueren Läufe zurücknehmen.", GELB); return
        if QMessageBox.question(self, "Rückgängig", f"Lauf vom {_wann(l['beginn'])} in „{_kurz(l['wurzel'])}“ ({l['anzahl']} Dateien) "
                                "rückgängig machen?\n\nDie Dateien kommen an ihren alten Platz und unter ihren alten Namen zurück; "
                                "dabei angelegte Ordner werden entfernt, wenn sie leer sind. Es wird nichts gelöscht oder "
                                "überschrieben.") != QMessageBox.Yes:
            return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            erg = af.rueckgaengig(self.prot, l["id"])
        except Exception as ex:  # noqa: BLE001
            QApplication.restoreOverrideCursor(); QMessageBox.warning(self, "Rückgängig", str(ex)); return
        QApplication.restoreOverrideCursor()
        if self.wurzel is not None:
            self.vorhanden = af.vorhandene_ordner(self.wurzel)
            self.frueher = af.fruehere_laeufe(self.prot, self.wurzel)
            self.auswahl_aufbauen()
        teile = []
        if erg["ordner_entfernt"]:
            teile.append(f"{_anzahl(erg['ordner_entfernt'], 'leerer Ordner', 'leere Ordner')} entfernt")
        if erg["ordner_geblieben"]:
            teile.append("nicht leer, deshalb geblieben: " + ", ".join(erg["ordner_geblieben"][:10]))
        details = ("Hinweise:\n" + "\n".join(f"• {t}" for t in erg["probleme"][:12])) if erg["probleme"] else ""
        self._ergebnis[ORDNER] = {"titel": f"{_anzahl(erg['zurueck'], 'Datei', 'Dateien')} zurückgelegt",
                                  "text": " · ".join(teile) + ("." if teile else ""), "details": details, "lauf": None}
        self._fertig_gelaufen[ORDNER] = True
        self.schritt_setzen(self._schritt_von("erledigt"))

    def _mail_rueckgaengig(self, lauf_id: str | None = None):
        offen = [l for l in af.laeufe(self.pf_prot) if not l["rueckgaengig"]]
        if not offen:
            return
        l = offen[0]
        if lauf_id and lauf_id != l["id"]:
            self._meldung("Erst die neueren Läufe zurücknehmen.", GELB); return
        if QMessageBox.question(self, "Rückgängig", f"Lauf vom {_wann(l['beginn'])} im Konto „{l['konto']}“ ({l['anzahl']} Mails) rückgängig "
                                "machen?\n\nDie Mails kommen in ihren alten Ordner zurück. Dabei angelegte Ordner bleiben stehen (es wird "
                                "nie gelöscht) — leere kannst du in deinem Mailprogramm selbst löschen.") != QMessageBox.Yes:
            return

        def verbinden_fuer(konto_id):
            k = self._konto(konto_id)
            if not k:
                raise pf.PostfachFehler("Das Konto dieses Laufs ist nicht mehr eingerichtet — bitte erst wieder hinzufügen.")
            return self._verbinder(k)()

        def fertig(erg, fehler):
            if fehler is not None:
                self._meldung(f"Rückgängig ging nicht: {fehler}", ROT)
                QMessageBox.warning(self, "Rückgängig", str(fehler)); self.laeufe_zeigen(); return
            teile = []
            if erg["ordner_geblieben"]:
                teile.append("angelegte Ordner bleiben stehen (leer kannst du sie selbst löschen): " + ", ".join(erg["ordner_geblieben"][:10]))
            details = ("Hinweise:\n" + "\n".join(f"• {t}" for t in erg["probleme"][:12])) if erg["probleme"] else ""
            self._ergebnis[POSTFACH] = {"titel": f"{_anzahl(erg['zurueck'], 'Mail', 'Mails')} zurückgelegt",
                                        "text": " · ".join(teile) + ("." if teile else ""), "details": details, "lauf": None}
            self._fertig_gelaufen[POSTFACH] = True
            self.pf_ordner, self.pf_anzahl, self.pf_zahl = [], {}, None
            self.schritt_setzen(self._schritt_von("erledigt"))
        self._im_hintergrund("Mails werden zurückgelegt …", lambda: pf.mail_rueckgaengig(self.pf_prot, verbinden_fuer, l["id"]), fertig)
