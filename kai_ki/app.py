"""Oberfläche der App „KAI KI“: koppeln, Modell wählen, Stand und erledigte Aufträge sehen. Läuft weiter im Hintergrund
(Symbol oben in der Menüleiste), solange die App offen ist."""
import sys
import threading

from PySide6.QtCore import QEvent, QObject, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QIcon, QPixmap, QPainter, QColor
from PySide6.QtWidgets import (QAbstractScrollArea, QAbstractSpinBox, QApplication, QComboBox, QFormLayout, QFrame, QGridLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QMainWindow, QMenu, QMessageBox, QPushButton, QScrollArea, QSizePolicy,
                               QStackedWidget, QSystemTrayIcon, QToolButton, QVBoxLayout, QWidget)

from . import __version__
from .arbeiter import Arbeiter
from .aussehen import MODI, anwenden as aussehen_anwenden, primaer, symbol, ton
from .aktivitaet import Protokoll
from .aktivitaetfenster import AktivitaetFenster
from .aufraeumfenster import AufraeumFenster
from .chatfenster import ChatFenster
from .trainingfenster import TrainingFenster
from .einstellungen import MODELLE, VORGABE_MODELL, bezeichnung, laden, modelle_verfuegbar, speichern, verbindungen
from .engine import PID_CHAT, PORT_CHAT, Engine, ram_gb
from .kai import Kai, KaiFehler, adresse_ordnen
from . import modelle
from . import rechner
from .lader import ABGEBROCHEN, Lader
from .modellliste import ModellListe
from .engine import parallel_plaetze
from .heimnetz import HeimnetzDienst
from .heimnetzfenster import HeimnetzGruppe, Schalter, plakette
from .sprecher_wahl import STIMME_NAME, VORLADEN_AB_GB, SprecherWahl, braucht as stimme_braucht, vorladen_an

STATUS_TEXT = {"aus": "nicht gestartet", "startet": "Modell wird geladen …", "bereit": "bereit – wartet auf Aufträge",
               "arbeitet": "liest gerade eine Seite …", "spricht": "spricht gerade einen Text …", "chattet": "beantwortet eine Frage aus dem KI-Chat …", "hoert": "erkennt gesprochene Sprache …", "getrennt": "KAI nicht erreichbar", "fehler": "Fehler"}
STATUS_FARBE = {"bereit": "#2e7d5b", "arbeitet": "#1f6e9c", "spricht": "#1f6e9c", "chattet": "#1f6e9c", "hoert": "#1f6e9c", "startet": "#b07a17", "getrennt": "#b3412f", "fehler": "#b3412f", "aus": "#8a8f8c"}


class Bote(QObject):
    """Nachrichten aus dem Arbeits-Thread in die Oberfläche (Qt verlangt das über Signale)."""
    meldung = Signal(str)
    erledigt = Signal(dict)
    status = Signal(str, str)        # Verbindung („Test“/„Produktion“), Status
    begonnen = Signal(dict)          # Auftrag hat begonnen (Aktivität)


def punkt(farbe: str) -> QIcon:
    pm = QPixmap(32, 32); pm.fill(Qt.transparent)
    p = QPainter(pm); p.setRenderHint(QPainter.Antialiasing); p.setBrush(QColor(farbe)); p.setPen(Qt.NoPen); p.drawEllipse(6, 6, 20, 20); p.end()
    return QIcon(pm)


MODUS_SYMBOL = {"hell": "sonne", "system": "system", "dunkel": "mond"}
MODUS_NAME = {"hell": "Hell", "system": "Wie macOS", "dunkel": "Dunkel"}


class KeinWischen(QObject):
    """Auswahlfelder ändern sich NUR per Klick (Peter 2026-12-02: „nicht einfach rüberwischen und keiner weiß es“ — ein Wischen
    über das Feld „Modell“ hatte das KAI-Modell umgestellt und 9,5 GB geladen). Das Wischen scrollt stattdessen die Seite."""

    def eventFilter(self, obj, ev):
        if ev.type() == QEvent.Wheel and isinstance(obj, (QComboBox, QAbstractSpinBox)) and not (isinstance(obj, QComboBox) and obj.view().isVisible()):
            w = obj.parentWidget()
            while w is not None and not isinstance(w, QAbstractScrollArea):
                w = w.parentWidget()
            if w is not None:
                QApplication.sendEvent(w.verticalScrollBar(), ev)
            return True
        return False


def kein_wischen(app) -> None:
    if not getattr(app, "_kein_wischen", None):
        app._kein_wischen = KeinWischen(app); app.installEventFilter(app._kein_wischen)


class Hauptbereich(QWidget):
    """Seitenleiste links (wie die Claude-App, Peter 2026-12-02) und rechts die Seiten: oben Chat · Aktivität · Training ·
    Aufräumen, darunter die Gespräche, ganz unten „Einstellungen“ (0.1.27, Klick-Dummy). Hat die Reiter-Schnittstelle von
    QTabWidget (addTab, count, tabText, setCurrentIndex, currentIndex) — Seiten zählen in der Reihenfolge des Anlegens."""
    modus_gewaehlt = Signal(str)

    def __init__(self, version: str):
        super().__init__()
        self.setObjectName("inhalt")
        lay = QHBoxLayout(self); lay.setContentsMargins(0, 0, 0, 0); lay.setSpacing(0)
        self.leiste = QWidget(); self.leiste.setObjectName("seitenleiste"); self.leiste.setFixedWidth(214)
        self.leiste.setAttribute(Qt.WA_StyledBackground, True)
        lv = QVBoxLayout(self.leiste); lv.setContentsMargins(8, 18, 8, 10); lv.setSpacing(6)
        kopf = QHBoxLayout(); kopf.setSpacing(6)
        marke = QLabel("KAI KI"); marke.setObjectName("marke")
        stand = QLabel(version); stand.setObjectName("marke_klein")
        kopf.addSpacing(12); kopf.addWidget(marke); kopf.addWidget(stand, 0, Qt.AlignBottom); kopf.addStretch()
        lv.addLayout(kopf); lv.addSpacing(12)
        self.nav = self._navliste(); lv.addWidget(self.nav)
        # darunter: Gespräche des Chats (zusatz()), sonst freier Raum
        self.mitte = QVBoxLayout(); self.mitte.setContentsMargins(0, 10, 0, 0); lv.addLayout(self.mitte, 1)
        trenner = QFrame(); trenner.setObjectName("trenner"); trenner.setFixedHeight(1); lv.addWidget(trenner)
        # Stand der KI (Punkt + kurzer Text)
        st = QHBoxLayout(); st.setSpacing(6)
        self.punkt = QLabel("●"); self.punkt.setObjectName("statuspunkt")
        self.stand = QLabel(""); self.stand.setWordWrap(True); ton(self.stand, "leise")
        st.addSpacing(12); st.addWidget(self.punkt, 0, Qt.AlignTop); st.addWidget(self.stand, 1)
        lv.addLayout(st)
        # Hell · wie macOS · Dunkel (wie der Umschalter in KAI)
        self.modusleiste = QWidget(); self.modusleiste.setObjectName("modusleiste"); self.modusleiste.setAttribute(Qt.WA_StyledBackground, True)
        ml = QHBoxLayout(self.modusleiste); ml.setContentsMargins(3, 3, 3, 3); ml.setSpacing(2)
        self.modus_knoepfe = {}
        for m in MODI:
            b = QToolButton(); b.setProperty("modus", m); b.setToolTip(MODUS_NAME[m]); b.setFixedSize(32, 24); b.setCursor(Qt.PointingHandCursor)
            b.setIconSize(QSize(16, 16)); b.clicked.connect(lambda _=False, m=m: self.modus_gewaehlt.emit(m))
            ml.addWidget(b); self.modus_knoepfe[m] = b
        zeile = QHBoxLayout(); zeile.addSpacing(8); zeile.addWidget(self.modusleiste); zeile.addStretch()
        lv.addLayout(zeile)
        # ganz unten: Einstellungen (wie in der Claude-App)
        self.nav_unten = self._navliste(); lv.addWidget(self.nav_unten)
        self.stapel = QStackedWidget()
        lay.addWidget(self.leiste); lay.addWidget(self.stapel, 1)
        self._seiten: list[tuple] = []          # je Seite (Liste, Zeile, Symbol)
        self._modus = "system"
        self.nav.currentRowChanged.connect(lambda r: self._gewaehlt(self.nav, r))
        self.nav_unten.currentRowChanged.connect(lambda r: self._gewaehlt(self.nav_unten, r))
        # Die Höhe der Seitenlisten hängt am Stylesheet (Innenabstand der Einträge) — neu rechnen, sobald es greift bzw. wechselt
        for n in (self.nav, self.nav_unten):
            n.installEventFilter(self)

    def eventFilter(self, obj, ev):
        if ev.type() in (QEvent.StyleChange, QEvent.Polish, QEvent.FontChange, QEvent.Show) and obj in (self.nav, self.nav_unten) \
                and not getattr(self, "_hoehe_geplant", False):
            self._hoehe_geplant = True
            QTimer.singleShot(0, lambda: (setattr(self, "_hoehe_geplant", False), self.nav_hoehe()))
        return False

    def _navliste(self) -> QListWidget:
        n = QListWidget(); n.setObjectName("nav"); n.setIconSize(QSize(18, 18)); n.setFocusPolicy(Qt.NoFocus)
        n.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff); n.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        return n

    def _gewaehlt(self, liste: QListWidget, zeile: int) -> None:
        if zeile < 0:
            return
        andere = self.nav_unten if liste is self.nav else self.nav
        andere.blockSignals(True); andere.setCurrentRow(-1); andere.clearSelection(); andere.blockSignals(False)
        i = next((i for i, (l, z, _s) in enumerate(self._seiten) if l is liste and z == zeile), -1)
        if i >= 0:
            self.stapel.setCurrentIndex(i)
        self.symbole_auffrischen()

    def addTab(self, w: QWidget, name: str, sym: str = "geraet", unten: bool = False) -> int:
        liste = self.nav_unten if unten else self.nav
        liste.addItem(QListWidgetItem(name)); self._seiten.append((liste, liste.count() - 1, sym)); self.stapel.addWidget(w)
        if len(self._seiten) == 1:
            liste.setCurrentRow(0)
        self.symbole_auffrischen(); self.nav_hoehe()
        return len(self._seiten) - 1

    def nav_hoehe(self) -> None:
        """Seiten-Listen so hoch wie ihre Einträge — der Rest der Leiste gehört den Gesprächen. Gemessen wird JEDE Zeile mit dem
        gerade gültigen Stylesheet (0.1.34: vorher wurde vor dem Stylesheet gerechnet — die Liste war zu niedrig, sie rollte und
        „Chat“ war oben abgeschnitten); danach wieder ganz nach oben."""
        for n in (self.nav, self.nav_unten):
            n.ensurePolished()
            n.doItemsLayout()
            hoehe = sum(max(n.sizeHintForRow(i), n.visualItemRect(n.item(i)).height(), 30) for i in range(n.count()))
            n.setFixedHeight(hoehe + 2 * n.frameWidth() + 4 * n.count() if n.count() else 0)
            n.scrollToTop()

    def zusatz(self, w: QWidget) -> None:
        """Ein Bereich unter den Seiten (die Gesprächsliste des Chats)."""
        self.mitte.addWidget(w, 1)

    def count(self) -> int:
        return len(self._seiten)

    def tabText(self, i: int) -> str:
        liste, zeile, _s = self._seiten[i]
        return liste.item(zeile).text()

    def setCurrentIndex(self, i: int) -> None:
        liste, zeile, _s = self._seiten[i]
        liste.setCurrentRow(zeile)
        self._gewaehlt(liste, zeile)

    def currentIndex(self) -> int:
        return self.stapel.currentIndex()

    def symbole_auffrischen(self, modus: str | None = None) -> None:
        """Symbole in den Farben des aktuellen Modus (nach jedem Umschalten neu)."""
        if modus:
            self._modus = modus
        aktuell = self.stapel.currentIndex() if hasattr(self, "stapel") else -1
        for i, (liste, zeile, sym) in enumerate(self._seiten):
            liste.item(zeile).setIcon(symbol(sym, "text" if i == aktuell else "leise"))
        for m, b in self.modus_knoepfe.items():
            an = m == self._modus
            b.setIcon(symbol(MODUS_SYMBOL[m], "text" if an else "leise", 16)); b.setProperty("an", an)
            b.style().unpolish(b); b.style().polish(b)

    def stand_setzen(self, text: str, farbe: str) -> None:
        self.punkt.setStyleSheet(f"color:{farbe}"); self.stand.setText(text)


def seite(titel: str, untertitel: str, inhalt: QWidget, rollen: bool = True, breite: int = 880) -> QWidget:
    """Eine Seite rechts: Titel, Untertitel, Inhalt — mittig mit Höchstbreite (wie die Claude-App), auf Wunsch scrollbar."""
    innen = QWidget(); innen.setObjectName("seite")
    v = QVBoxLayout(innen); v.setContentsMargins(30, 24, 30, 24); v.setSpacing(2)
    if titel:
        t = QLabel(titel); t.setObjectName("seitentitel"); v.addWidget(t)
    if untertitel:
        u = QLabel(untertitel); u.setObjectName("untertitel"); u.setWordWrap(True); v.addWidget(u)
    if titel or untertitel:
        v.addSpacing(8)
    v.addWidget(inhalt, 1)
    innen.setMaximumWidth(breite)
    rahmen = QWidget(); rahmen.setObjectName("seite")
    h = QHBoxLayout(rahmen); h.setContentsMargins(0, 0, 0, 0); h.addStretch(1); h.addWidget(innen, 100); h.addStretch(1)
    if not rollen:
        return rahmen
    r = QScrollArea(); r.setWidget(rahmen); r.setWidgetResizable(True); r.setFrameShape(QFrame.NoFrame)
    r.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)          # kleines Fenster: die Seite scrollt statt zu stauchen
    return r


class VorlesenGruppe(QGroupBox):
    """Einstellungen → „Vorlesen · für KAI und den Chat“ (0.1.34, Klick-Dummy „Chat & Vorlesen“): die feste Stimme, der Schalter „Stimme
    beim Start laden“ (an = beim Start laden, bleibt im Speicher; aus = erst beim ersten Vorlesen, nach 15 Minuten ohne Vorlesen wieder
    frei — Vorgabe nach Arbeitsspeicher) und der Zustand."""

    def __init__(self, fenster: "Fenster"):
        super().__init__("Vorlesen · für KAI und den Chat")
        self.f = fenster
        r = QGridLayout(self); r.setColumnMinimumWidth(0, 190); r.setColumnStretch(1, 1); r.setHorizontalSpacing(14); r.setVerticalSpacing(10)
        stimme = QLabel(f"<b>{STIMME_NAME}</b> <span style='font-size:12px'>(fest)</span>"); stimme.setTextFormat(Qt.RichText)
        r.addWidget(QLabel("Stimme"), 0, 0); r.addWidget(stimme, 0, 1)
        z = QWidget(); h = QHBoxLayout(z); h.setContentsMargins(0, 0, 0, 0)
        self.schalter = Schalter("Stimme beim Start laden"); self.schalter.setChecked(vorladen_an(fenster.cfg, fenster.ram))
        self.schalter.toggled.connect(self.umschalten)
        self.text = QLabel(""); self.text.setWordWrap(True); ton(self.text, "leise")
        h.addWidget(self.schalter, 0, Qt.AlignTop); h.addWidget(self.text, 1)
        r.addWidget(QLabel("Stimme beim Start laden"), 1, 0, Qt.AlignLeft | Qt.AlignTop); r.addWidget(z, 1, 1)
        self.zustand = QLabel("")
        z = QWidget(); h = QHBoxLayout(z); h.setContentsMargins(0, 0, 0, 0); h.addWidget(self.zustand); h.addStretch()
        r.addWidget(QLabel("Zustand"), 2, 0); r.addWidget(z, 2, 1)
        self.hinweis = QLabel(""); self.hinweis.setWordWrap(True); ton(self.hinweis, "leise")
        r.addWidget(self.hinweis, 3, 0, 1, 2)
        self.zeichnen()

    def umschalten(self, an: bool) -> None:
        self.f.cfg["vorlesen_vorladen"] = an; speichern(self.f.cfg)
        if an:
            self.f.sprecher_holen().vorladen_im_hintergrund()
            QTimer.singleShot(400, self.zeichnen)
        self.zeichnen()

    def zeichnen(self) -> None:
        an = vorladen_an(self.f.cfg, self.f.ram)
        if self.schalter.isChecked() != an:
            self.schalter.blockSignals(True); self.schalter.setChecked(an); self.schalter.blockSignals(False)
        self.text.setText("An: wird beim Start geladen und bleibt im Speicher (etwa 4 GB) — Vorlesen kommt sofort." if an else
                          "Aus: wird erst beim ersten Vorlesen geladen (das erste Mal dauert etwas) und nach 15 Minuten ohne Vorlesen "
                          "wieder freigegeben.")
        sp = self.f.sprecher_holen()
        z = sp.zustand()
        if z == "geladen":
            plakette(self.zustand, "geladen · bereit", "gruen")
        elif z == "laedt":
            plakette(self.zustand, "wird geladen …", "blau")
            if not getattr(self, "_folgt", False):                  # Stand verfolgen, bis geladen (nur ein Zeitgeber)
                self._folgt = True
                QTimer.singleShot(2000, lambda: (setattr(self, "_folgt", False), self.zeichnen()))
        elif z == "fehlt":
            plakette(self.zustand, "liegt nicht auf dem Mac — unter „Modelle auf diesem Mac“ Qwen3-TTS laden", "rot")
        else:
            plakette(self.zustand, "nicht geladen · lädt beim ersten Vorlesen" if not an else "nicht geladen", "gelb")
        if sp.fehler():
            self.zustand.setToolTip(sp.fehler())
        vorgabe = (f"Vorgabe nach Arbeitsspeicher: ab {VORLADEN_AB_GB} GB an (Mac mini), darunter aus (z. B. MacBook mit 16 GB)"
                   + (f" — dieser Mac: {self.f.ram} GB." if self.f.ram else "."))
        ml = getattr(self.f, "modellliste", None)
        alt = " Chatterbox wird nicht mehr benutzt — kann unter „Modelle auf diesem Mac“ entfernt werden." if ml and ml.da("chatterbox") else ""
        self.hinweis.setText(vorgabe + " Keine Stimmenauswahl mehr: Vorlesen in KAI, im Chat, im Heimnetz und für die Erklärvideos nutzt immer "
                             "diese Stimme." + alt)


class Fenster(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"KAI KI {__version__}")
        self.cfg = laden()
        # mehrere Verbindungen (Peter 2026-11-18: „Test und Produktion anbinden“) — je Verbindung ein Ablauf,
        # Modell, Sprecher und Hörer gibt es nur einmal auf dem Mac
        self.cfg["verbindungen"] = verbindungen(self.cfg)
        self.ablaeufe: list[Arbeiter] = []
        self.stati: dict = {}
        self.engine: Engine | None = None
        self._chat_engine: Engine | None = None      # eigenes Antwort-Modell des Chats (nur mit genug Arbeitsspeicher)
        self.ram = ram_gb()
        self._sprecher_sperre = threading.Lock()
        self._chat_sperre = threading.RLock()        # chat_engine() wird auch aus dem Heimnetz (anderer Faden) gerufen
        self.protokoll = Protokoll()                 # Aktivität: läuft gerade + erledigt (bleibt nach Neustart)
        self.lader = Lader()                         # Laden im Hintergrund (nur über Einstellungen → Modelle)
        self.mac_stand: dict = {}; self._mac_misst = False   # Zustand des Macs für die Aktivität (0.1.31)
        kein_wischen(QApplication.instance())
        self.bote = Bote()
        self.bote.meldung.connect(self.meldung)
        self.bote.erledigt.connect(self.erledigt)
        self.bote.status.connect(self.status_setzen)
        self.bote.begonnen.connect(self.begonnen)

        w = QWidget(); w.setObjectName("seite"); lay = QVBoxLayout(w); lay.setContentsMargins(0, 0, 0, 0); lay.setSpacing(4)

        g1 = QGroupBox("Geräte · Verbindungen zu KAI"); v1 = QVBoxLayout(g1)
        self.verb_liste = QListWidget(); self.verb_liste.setMinimumHeight(52); self.verb_liste.setMaximumHeight(96); v1.addWidget(self.verb_liste)
        z1 = QHBoxLayout(); self.entfernen_knopf = QPushButton("Verbindung entfernen"); self.entfernen_knopf.clicked.connect(self.verbindung_entfernen)
        z1.addStretch(); z1.addWidget(self.entfernen_knopf); v1.addLayout(z1)
        g1.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Maximum)
        lay.addWidget(g1)

        # Koppeln als eigener Block mit breiten Feldern (Peter 2026-11-18: „Anmeldefenster zu klein“ — das Formular im
        # macOS-Stil stand schmal und mittig, im zu knappen Fenster wurden die Felder bis zur Unleserlichkeit gestaucht)
        gk = QGroupBox("Neue Verbindung koppeln"); rk = QGridLayout(gk)
        rk.setColumnStretch(1, 1); rk.setHorizontalSpacing(12); rk.setVerticalSpacing(8)
        self.adresse = QLineEdit(); self.adresse.setPlaceholderText("https://kai-bsb.de  (Produktion)   oder   https://kai-bsb.de/test")
        self.code = QLineEdit(); self.code.setPlaceholderText("XXXX-XXXX")
        for feld in (self.adresse, self.code):
            feld.setMinimumHeight(30); feld.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.code.returnPressed.connect(self.koppeln)
        rk.addWidget(QLabel("KAI-Adresse"), 0, 0, Qt.AlignLeft | Qt.AlignVCenter); rk.addWidget(self.adresse, 0, 1)
        rk.addWidget(QLabel("Code"), 1, 0, Qt.AlignLeft | Qt.AlignVCenter); rk.addWidget(self.code, 1, 1)
        code_hilfe = QLabel("Den Code erzeugt KAI unter Administration → KI → Geräte („Gerät koppeln“, 30 Minuten gültig).")
        code_hilfe.setWordWrap(True); ton(code_hilfe, "leise"); rk.addWidget(code_hilfe, 2, 1)
        self.koppeln_knopf = QPushButton("Koppeln"); self.koppeln_knopf.setMinimumWidth(120); self.koppeln_knopf.clicked.connect(self.koppeln); primaer(self.koppeln_knopf)
        rk.addWidget(self.koppeln_knopf, 3, 1, Qt.AlignRight)
        self.gekoppelt = QLabel(""); self.gekoppelt.setWordWrap(True); ton(self.gekoppelt, "leise")
        rk.addWidget(self.gekoppelt, 4, 0, 1, 2)
        gk.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Maximum)
        lay.addWidget(gk)
        self.verbindungen_zeigen()

        # KAI-Dienst (0.1.27, Klick-Dummy): was KAI auf diesem Mac benutzt — wirkt erst mit „Speichern“ (Peter: „speichern sollte es geben“)
        g2 = QGroupBox("KAI-Dienst · was KAI auf diesem Mac benutzt"); f2 = QFormLayout(g2)
        # links ausgerichtet, Felder füllen die Breite (der macOS-Stil stellt ein Formular sonst schmal in die Mitte)
        f2.setFormAlignment(Qt.AlignLeft | Qt.AlignTop); f2.setLabelAlignment(Qt.AlignLeft)
        f2.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        self.modell = QComboBox()
        self.sprecher_hilfe = QLabel("Gilt für Lieferscheine lesen und den KI-Chat in KAI. Zur Wahl steht nur, was auf dem Mac liegt (sonst "
                                     "„Weitere … laden“). Der Chat in dieser App hat oben seine eigene Wahl. Gesprochen wird immer mit der festen "
                                     "Stimme (Vorlesen, unten).")
        self.sprecher_hilfe.setWordWrap(True); ton(self.sprecher_hilfe, "leise")
        self.sprecher_hilfe.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Minimum)
        f2.addRow("Modell für KAI-Aufträge", self.modell)
        f2.addRow(self.sprecher_hilfe)
        sz = QHBoxLayout(); self.speichern_knopf = QPushButton("Speichern"); primaer(self.speichern_knopf)
        self.speichern_knopf.clicked.connect(self.dienst_speichern); self.gespeichert = QLabel(""); self.gespeichert.setWordWrap(True)
        sz.addWidget(self.speichern_knopf); sz.addWidget(self.gespeichert, 1); f2.addRow(sz)
        zeile = QHBoxLayout(); self.start_knopf = QPushButton("Starten"); self.start_knopf.clicked.connect(self.starten)
        self.stopp_knopf = QPushButton("Anhalten"); self.stopp_knopf.clicked.connect(self.anhalten); self.stopp_knopf.setEnabled(False)
        self.status = QLabel(STATUS_TEXT["aus"]); self.status.setWordWrap(True)
        zeile.addWidget(self.start_knopf); zeile.addWidget(self.stopp_knopf); zeile.addWidget(self.status, 1)
        f2.addRow("Dienst", zeile)
        self.modell.activated.connect(lambda _i: self.dienst_auswahl(self.modell))
        lay.addWidget(g2)

        # Vorlesen (0.1.34, Klick-Dummy „Chat & Vorlesen“): EINE feste Stimme für KAI, den Chat und das Heimnetz
        self.vorlesen = VorlesenGruppe(self); lay.addWidget(self.vorlesen)
        # Chat im Heimnetz (0.1.34, Klick-Dummy „Chat im Heimnetz“): Chat-Seite für den Browser im eigenen WLAN
        self.heimnetz = HeimnetzDienst(self.cfg, engine_holen=self.chat_engine, sprecher_holen=self.sprecher_holen,
                                       hoerer_holen=self.hoerer_holen, ram_gb=self.ram, protokoll=self.protokoll,
                                       melden=self.bote.meldung.emit)
        self.heimnetz_karte = HeimnetzGruppe(self.heimnetz, self.cfg, speichern, self.ram); lay.addWidget(self.heimnetz_karte)

        # Modelle auf diesem Mac — nur hier wird geladen
        gm = QGroupBox("Modelle auf diesem Mac"); vm = QVBoxLayout(gm)
        self.modellliste = ModellListe(self.lader, self.benutzt_von, self.ram)
        self.modellliste.veraendert.connect(self.auswahlen_fuellen)
        vm.addWidget(self.modellliste); lay.addWidget(gm); self.modelle_karte = gm
        lay.addStretch()
        self.lader.fertig.connect(self.geladen)

        # Seiten (0.1.27, Klick-Dummy): Chat · Aktivität · Training · Aufräumen, ganz unten Einstellungen
        reiter = Hauptbereich(__version__); self.reiter = reiter
        self.chat = ChatFenster(self.chat_engine, self.hoerer_holen, self.sprecher_holen, self.cfg, speichern,
                                modelle_info=self.chat_modelle, protokoll=self.protokoll)
        self.chat.zu_modellen.connect(self.zu_modellen)
        chat_seite = reiter.addTab(seite("", "", self.chat, rollen=False, breite=900), "Chat", "chat")
        reiter.zusatz(self.chat.liste)
        self.chat.liste.oeffnen.connect(lambda _g: reiter.setCurrentIndex(chat_seite))
        self.chat.liste.neu.connect(lambda: reiter.setCurrentIndex(chat_seite))
        self.aktivitaet = AktivitaetFenster(self.protokoll, self.lader, lambda: self.status.text(), mac_holen=lambda: self.mac_stand,
                                            verbindungen_holen=self.verbindungen_stand)
        self.aktivitaet_seite = reiter.addTab(seite("Aktivität", "Was die App gerade tut und was sie erledigt hat — Aufträge aus KAI, der Chat "
                                                    "auf diesem Mac und Downloads, mit Dauer und Tokens, dazu der Zustand des Macs.",
                                                    self.aktivitaet, breite=1100), "Aktivität", "aktivitaet")
        # Zustand des Macs (0.1.31): nur messen, solange „Aktivität“ offen ist — im Hintergrund, alle 5 s
        self._mac_uhr = QTimer(self); self._mac_uhr.timeout.connect(self.mac_messen); self._mac_uhr.start(5000)
        reiter.stapel.currentChanged.connect(lambda i: i == self.aktivitaet_seite and self.mac_messen())
        # „Training“ (Weg 3, Peter 2026-11-18: Training-Zip in die App, gut für Laien): einrichten, Daten aus KAI holen, trainieren
        self.training = TrainingFenster(self.cfg, self.laeuft, self.anhalten, self.modell_verwenden)
        reiter.addTab(seite("Training", "Das Modell mit Beispielen aus KAI nachtrainieren — auf diesem Mac.", self.training), "Training", "training")
        # „Aufräumen“ (Peter 2026-11-22: „räum die Dokumente auf“): Ordner auf diesem Mac sortieren — erst Vorschlag, dann ausführen
        self.aufraeumen = AufraeumFenster(self.engine_bereit)
        s_aufr = seite("Aufräumen", self.aufraeumen.untertitel(), self.aufraeumen, rollen=False, breite=1400)   # jeder Schritt scrollt selbst
        self.aufraeumen.untertitel_neu.connect(s_aufr.findChild(QLabel, "untertitel").setText)   # Untertitel je Quelle (Ordner | Postfach)
        reiter.addTab(s_aufr, "Aufräumen", "aufraeumen")
        self.einstellungen_seite = seite("Einstellungen", "Was diese App anbietet und benutzt. Änderungen am KAI-Dienst gelten erst nach "
                                         "„Speichern“, alles andere sofort.", w)
        self.einstellungen_index = reiter.addTab(self.einstellungen_seite, "Einstellungen", "einstellungen", unten=True)
        self.auswahlen_fuellen()
        reiter.modus_gewaehlt.connect(self.aussehen_setzen)
        self.setCentralWidget(reiter)
        reiter.stand_setzen(STATUS_TEXT["aus"], STATUS_FARBE["aus"])
        # Startgröße: so hoch, dass alles ohne Scrollen passt, aber nie höher als der Bildschirm
        bild = QApplication.primaryScreen().availableGeometry() if QApplication.primaryScreen() else None
        self.resize(1000, min(900, (bild.height() - 40) if bild else 900))
        self.setMinimumSize(760, 480)
        self.aussehen_setzen(self.cfg.get("aussehen", "system"), speichern_=False)
        try:                                       # „Wie macOS“: beim Wechsel in macOS sofort mitwechseln
            QApplication.styleHints().colorSchemeChanged.connect(lambda _s: self.cfg.get("aussehen", "system") == "system" and self.aussehen_setzen("system", speichern_=False))
        except Exception:  # noqa: BLE001
            pass

        self.tray = QSystemTrayIcon(punkt(STATUS_FARBE["aus"]), self)
        menu = QMenu(); a1 = QAction("Fenster öffnen", self); a1.triggered.connect(self.zeigen); a2 = QAction("Beenden", self); a2.triggered.connect(self.beenden)
        menu.addAction(a1); menu.addAction(a2); self.tray.setContextMenu(menu); self.tray.setToolTip("KAI KI"); self.tray.show()
        if self.cfg["verbindungen"]:
            self.starten()
        # Stimme: „beim Start laden“ = gleich im Hintergrund laden; sonst nach 15 Minuten ohne Vorlesen wieder freigeben
        if vorladen_an(self.cfg, self.ram):
            self.sprecher_holen().vorladen_im_hintergrund()
            QTimer.singleShot(300, self.vorlesen.zeichnen)
        self._stimme_uhr = QTimer(self); self._stimme_uhr.timeout.connect(self.stimme_pruefen); self._stimme_uhr.start(60_000)
        if self.heimnetz.e["an"]:
            self.heimnetz.starten(); self.heimnetz_karte.zeichnen()

    def im_speicher(self) -> list[dict]:
        """Welche Modelle gerade im Arbeitsspeicher laufen (Aktivität): {name, rolle, pid}."""
        raus = []

        def dazu(name: str, rolle: str, proc) -> None:
            if proc is not None and proc.poll() is None:
                raus.append({"name": name.replace(" (empfohlen)", ""), "rolle": rolle, "pid": proc.pid})
        if self.engine:
            chat_gleich = not self._chat_engine
            dazu(self.engine.modell_name, "KAI-Dienst" + (" und Chat" if chat_gleich else ""), self.engine.proc)
        if self._chat_engine:
            dazu(self._chat_engine.modell_name, "Chat auf diesem Mac", self._chat_engine.proc)
        sp = getattr(self, "_sprecher", None)
        if sp and getattr(sp, "_qwen", None):
            dazu("Qwen3-TTS", "Vorlesen (feste Stimme)", getattr(sp._qwen, "proc", None))
        h = getattr(self, "_hoerer", None)
        if h:
            dazu("Whisper", "Hören (Mikrofon, Stimmprobe)", getattr(h, "proc", None))
        return raus

    def mac_messen(self):
        if self._mac_misst or not self.isVisible() or self.reiter.currentIndex() != self.aktivitaet_seite:
            return
        geladen = self.im_speicher(); self._mac_misst = True

        def lauf():
            try:
                self.mac_stand = {**rechner.stand([g["pid"] for g in geladen]), "geladen": geladen}
            finally:
                self._mac_misst = False
        threading.Thread(target=lauf, daemon=True).start()

    def verbindungen_stand(self) -> list[dict]:
        """Je Verbindung (Test, Produktion): läuft der Ablauf, letzter Kontakt, letzter Fehler, wartende Aufträge in KAI."""
        raus = []
        for v in self.cfg.get("verbindungen") or []:
            q = bezeichnung(v["kai_url"])
            a = next((x for x in self.ablaeufe if x.quelle == q and x.is_alive()), None)
            k = a.kai if a else None
            raus.append({"name": q, "laeuft": bool(a), "kontakt": getattr(k, "kontakt", None), "fehler": getattr(k, "fehler", None),
                         "fehler_seit": getattr(k, "fehler_seit", None), "offen": getattr(k, "offen", None)})
        return raus

    def hoerer_holen(self):
        """Whisper: EIN Hörer für alle Verbindungen und den Chat-Reiter (sonst liefe das Modell doppelt)."""
        if not getattr(self, "_hoerer", None):
            from .hoerer import Hoerer
            self._hoerer = Hoerer()
        return self._hoerer

    def sprecher_holen(self):
        """EINE feste Stimme (Männerstimme · Qwen3-TTS) für alle Verbindungen, den Chat und das Heimnetz — ein Exemplar, threadsicher."""
        with self._sprecher_sperre:
            if not getattr(self, "_sprecher", None):
                self._sprecher = SprecherWahl(self.cfg, self.hoerer_holen, ram_gb=self.ram, melden=self.bote.meldung.emit)
            return self._sprecher

    def stimme_pruefen(self):
        """Jede Minute: „beim Start laden“ aus → nach 15 Minuten ohne Vorlesen freigeben; Anzeige in Einstellungen → Vorlesen."""
        sp = getattr(self, "_sprecher", None)
        if sp:
            sp.frei_geben_wenn_ruhig()
        self.vorlesen.zeichnen()

    # ---------- Aussehen und Sprechen ----------
    def aussehen_setzen(self, modus: str, speichern_: bool = True):
        if speichern_:
            self.cfg["aussehen"] = modus; speichern(self.cfg)
        aussehen_anwenden(QApplication.instance(), modus)
        self.reiter.symbole_auffrischen(modus); self.reiter.nav_hoehe()
        if hasattr(self.chat, "aussehen_auffrischen"):
            self.chat.aussehen_auffrischen()

    # ---------- KAI-Dienst: Auswahl nur aus dem, was auf dem Mac liegt; wirkt erst mit „Speichern“ ----------
    WEITERE = "__laden"

    def _fuellen(self, combo: QComboBox, eintraege: list, gewaehlt, weitere: str) -> None:
        combo.blockSignals(True); combo.clear()
        for text, wert in eintraege:
            combo.addItem(text, wert)
        combo.addItem(weitere, self.WEITERE)
        i = combo.findData(gewaehlt)
        combo.setCurrentIndex(i if i >= 0 else 0)
        combo.blockSignals(False)

    def auswahlen_fuellen(self) -> None:
        """Auswahlfelder (KAI-Dienst und Chat) neu füllen — nur, was laut „Modelle auf diesem Mac“ da ist (Peter 2026-12-02).
        Das gespeicherte Modell bleibt sichtbar, auch wenn es (noch) nicht auf dem Mac liegt."""
        da = self.modellliste.da
        entwurf = getattr(self, "_entwurf", None) or {}
        gew_modell = entwurf.get("modell", self.cfg.get("modell", VORGABE_MODELL))
        modelle_ = [(f"{m['name']} – {m['groesse']}", k) for k, m in modelle_verfuegbar().items()
                    if da(f"llm:{k}") or k == gew_modell]
        modelle_ = [(t + ("" if da(f"llm:{k}") else " — nicht auf dem Mac"), k) for t, k in modelle_]
        self._fuellen(self.modell, modelle_, gew_modell, "Weitere Modelle laden …")
        self.dienst_stand()
        if hasattr(self, "vorlesen"):
            self.vorlesen.zeichnen()
        if hasattr(self, "heimnetz_karte"):
            self.heimnetz_karte.zeichnen()
        if hasattr(self, "chat"):
            self.chat.auswahlen_fuellen()

    def dienst_auswahl(self, combo: QComboBox) -> None:
        """Eine Auswahl im KAI-Dienst wurde angeklickt: „Weitere … laden“ führt zu den Modellen, sonst nur Entwurf (bis „Speichern“)."""
        if combo.currentData() == self.WEITERE:
            self.auswahlen_fuellen(); self.zu_modellen(); return
        self._entwurf = {"modell": self.modell.currentData()}
        self.dienst_stand()

    def dienst_geaendert(self) -> bool:
        e = getattr(self, "_entwurf", None) or {}
        return e.get("modell") is not None and e.get("modell") != self.cfg.get("modell", VORGABE_MODELL)

    def dienst_stand(self) -> None:
        if self.dienst_geaendert():
            self.speichern_knopf.setText("Speichern"); self.speichern_knopf.setEnabled(True)
            self.gespeichert.setText("Nicht gespeichert"); ton(self.gespeichert, "gelb")
        else:
            self.speichern_knopf.setText("✓ Gespeichert"); self.speichern_knopf.setEnabled(False)
            if self.gespeichert.text() == "Nicht gespeichert":
                self.gespeichert.setText("")

    def dienst_speichern(self) -> None:
        e = getattr(self, "_entwurf", None) or {}
        alt = self.cfg.get("modell", VORGABE_MODELL)
        if e.get("modell") is not None:
            self.cfg["modell"] = e["modell"]
        speichern(self.cfg); self._entwurf = None
        neu = self.cfg.get("modell", VORGABE_MODELL)
        if neu != alt and self.ablaeufe:
            self.anhalten(); self.starten()
            self.gespeichert.setText(f"KAI rechnet ab jetzt mit {MODELLE.get(neu, {}).get('name', neu)} (etwa eine Minute, bis es geladen ist).")
        else:
            self.gespeichert.setText("")
        ton(self.gespeichert, "gruen")
        self.auswahlen_fuellen(); self.modellliste.zeichnen()

    def zu_modellen(self) -> None:
        """„Weitere … laden“: zu Einstellungen → Modelle auf diesem Mac."""
        self.reiter.setCurrentIndex(self.einstellungen_index)
        r = self.einstellungen_seite
        if isinstance(r, QScrollArea):
            QTimer.singleShot(50, lambda: r.ensureWidgetVisible(self.modelle_karte, 0, 20))

    def geladen(self, mid: str, fehler: str) -> None:
        name = (modelle.eintrag(mid) or {}).get("name", mid)
        if mid == getattr(self, "_start_nach_laden", None):
            self._start_nach_laden = None
            if not fehler:
                QTimer.singleShot(0, self.starten)
            else:
                self.status_setzen("", "aus" if fehler == ABGEBROCHEN else "fehler")
        if fehler == ABGEBROCHEN:
            self.meldung(f"{name}: Laden angehalten — „Laden“ setzt später an derselben Stelle fort.")
        else:
            self.meldung(f"{name}: Laden fehlgeschlagen — {fehler}" if fehler else f"{name} liegt jetzt auf dem Mac — im Chat und beim KAI-Dienst wählbar.")
        self.auswahlen_fuellen()

    def benutzt_von(self, mid: str) -> list[str]:
        """Wer ein Modell gerade gewählt hat (Einstellungen → Modelle, Spalte „Benutzt von“; Entfernen geht nur ohne)."""
        wer = []
        kai = self.cfg.get("modell", VORGABE_MODELL)
        if mid == f"llm:{kai}":
            wer.append("KAI-Dienst")
        if mid == f"llm:{self.chat_modell_key()}":
            wer.append("Chat")
        if mid in stimme_braucht():                    # feste Stimme: KAI, Chat und Heimnetz (Chatterbox wird nicht mehr benutzt)
            wer.append("Vorlesen" if mid == "qwen-klon" else "Vorlesen (Stimme einmal erzeugen)")
        if mid == "whisper":
            wer.append("Mikrofon")
        return wer

    # ---------- Antwort-Modell des Chats ----------
    def chat_modelle(self) -> list[tuple]:
        """Für die Auswahl im Chat: [(Text, key, wählbar)] — „Wie KAI-Dienst“ und jedes geladene Modell, das neben dem KAI-Modell
        Platz hat (MacBook Air 16 GB: keins)."""
        kai = self.cfg.get("modell", VORGABE_MODELL)
        raus = [(f"Wie KAI-Dienst ({MODELLE.get(kai, {}).get('name', kai).replace(' (empfohlen)', '')})", "", True)]
        for k, m in modelle_verfuegbar().items():
            if k == kai or not self.modellliste.da(f"llm:{k}"):
                continue
            ok = modelle.parallel_passt(kai, k, self.ram)
            raus.append((m["name"] + ("" if ok else " — zu wenig Arbeitsspeicher neben dem KAI-Modell"), k, ok))
        return raus

    def chat_modell_key(self) -> str:
        """Welches Antwort-Modell der Chat wirklich nimmt: das eigene (wenn geladen und genug Platz), sonst das des KAI-Dienstes."""
        kai = self.cfg.get("modell", VORGABE_MODELL)
        k = self.cfg.get("chat_modell") or ""
        if k and k in modelle_verfuegbar() and self.modellliste.da(f"llm:{k}") and modelle.parallel_passt(kai, k, self.ram):
            return k
        return kai

    def chat_engine(self) -> Engine:
        """Engine für den Chat: die des KAI-Dienstes, wenn sie dasselbe Modell rechnet, sonst eine eigene (zweiter Anschluss).
        Startet nicht selbst — das macht der Chat beim ersten Senden."""
        with self._chat_sperre:
            key = self.chat_modell_key()
            if self.engine and self.engine.modell_key == key:
                return self.engine
            if self._chat_engine and self._chat_engine.modell_key == key:
                return self._chat_engine
            if self._chat_engine:
                self._chat_engine.stoppen()
            # ohne KAI-Dienst (z. B. Mac zu Hause, Chat im Heimnetz) darf das Chat-Modell so viele Fragen gleichzeitig rechnen wie der
            # Arbeitsspeicher trägt; neben dem KAI-Modell eine
            plaetze = parallel_plaetze(self.ram) if self.engine is None else 1
            self._chat_engine = Engine(key, melden=self.bote.meldung.emit, plaetze=plaetze, port=PORT_CHAT, pid_datei=PID_CHAT)
            return self._chat_engine

    def engine_bereit(self):
        """Für „Aufräumen“: eine laufende Engine (KAI-Dienst oder Chat) oder None."""
        for e in (self.engine, self._chat_engine):
            if e and e.bereit():
                return e
        return None

    # ---------- Aktionen ----------
    def verbindungen_zeigen(self):
        zeilen = [f"{bezeichnung(v['kai_url'])}  –  {v['kai_url']}  –  gekoppelt als „{v.get('name', '')}“  –  "
                  f"{STATUS_TEXT.get(self.stati.get(bezeichnung(v['kai_url'])), self.stati.get(bezeichnung(v['kai_url'])) or 'nicht gestartet')}" for v in self.cfg["verbindungen"]]
        if self.verb_liste.count() == len(zeilen):        # nur Texte erneuern — die Auswahl (zum Entfernen) bleibt
            for i, z in enumerate(zeilen):
                self.verb_liste.item(i).setText(z)
        else:
            self.verb_liste.clear(); self.verb_liste.addItems(zeilen)
        self.gekoppelt.setText("Noch keine Verbindung — KAI-Adresse und Code eintragen, dann „Koppeln“." if not self.cfg["verbindungen"]
                               else "Weitere Verbindung (z. B. Produktion neben Test): Adresse und neuen Code aus dieser KAI eintragen.")
        if getattr(self, "chat", None):
            self.chat.symbole_auffrischen()            # „KI-Chat in KAI öffnen“ nur mit gekoppelter KAI

    def koppeln(self):
        adresse, code = adresse_ordnen(self.adresse.text()), self.code.text().strip().upper()
        if not adresse or not code:
            QMessageBox.warning(self, "KAI KI", "Bitte KAI-Adresse und Code eintragen."); return
        try:
            r = Kai(adresse).koppeln(code)
        except KaiFehler as e:
            QMessageBox.warning(self, "KAI KI", str(e)); return
        # gleiche Adresse = Gerät neu gekoppelt (ersetzt), sonst eine weitere Verbindung
        self.cfg["verbindungen"] = [v for v in self.cfg["verbindungen"] if v["kai_url"].rstrip("/") != adresse] + [{"kai_url": adresse, "token": r["token"], "name": r["name"]}]
        for k in ("kai_url", "token", "name"):     # alte Einzel-Felder nicht mehr pflegen
            self.cfg.pop(k, None)
        speichern(self.cfg)
        self.code.clear(); self.adresse.clear(); self.verbindungen_zeigen(); self.training.auffrischen()
        self.anhalten(); self.starten()

    def verbindung_entfernen(self):
        i = self.verb_liste.currentRow()
        if i < 0 or i >= len(self.cfg["verbindungen"]):
            QMessageBox.information(self, "KAI KI", "Bitte erst eine Verbindung in der Liste auswählen."); return
        v = self.cfg["verbindungen"][i]
        if QMessageBox.question(self, "KAI KI", f"Verbindung „{bezeichnung(v['kai_url'])}“ ({v['kai_url']}) entfernen? Die App holt dort dann keine Aufträge mehr.") != QMessageBox.Yes:
            return
        self.cfg["verbindungen"].pop(i); self.cfg.pop("kai_url", None); self.cfg.pop("token", None); speichern(self.cfg)
        self.anhalten(); self.verbindungen_zeigen(); self.training.auffrischen()
        if self.cfg["verbindungen"]:
            self.starten()

    def modell_verwenden(self, key):
        """Aus dem Reiter „Training“: angepasstes Modell (key) bzw. Grundmodell (None) für den KAI-Dienst wählen und starten."""
        gewaehlt = key if key in modelle_verfuegbar() else VORGABE_MODELL
        self.cfg["modell"] = gewaehlt; speichern(self.cfg); self._entwurf = None
        self.modellliste.pruefen(); self.auswahlen_fuellen()
        self.anhalten()
        if self.cfg["verbindungen"]:
            self.starten()
        name = MODELLE.get(gewaehlt, {}).get("name", gewaehlt)
        self.tray.showMessage("KAI KI", f"Modell gewählt: {name}", QSystemTrayIcon.Information, 3000)

    def laeuft(self) -> bool:
        return any(a.is_alive() for a in self.ablaeufe)

    def starten(self):
        if not self.cfg["verbindungen"]:
            QMessageBox.information(self, "KAI KI", "Erst mit KAI koppeln."); return
        if self.laeuft():
            return
        key = self.cfg.get("modell", VORGABE_MODELL)
        mid = f"llm:{key}"
        if MODELLE.get(key, {}).get("hf") and not modelle.auf_dem_mac(mid):
            # nicht auf dem Mac: im Hintergrund laden (Einstellungen → Modelle, Aktivität), danach startet der Dienst von selbst
            self._start_nach_laden = mid; self.lader.anstellen(mid)
            self.status.setText(f"{MODELLE[key]['name']} lädt im Hintergrund — der Dienst startet danach von selbst.")
            self.start_knopf.setEnabled(False); self.stopp_knopf.setEnabled(True)
            return
        if self._chat_engine and self._chat_engine.modell_key == key:
            self._chat_engine.stoppen(); self._chat_engine = None      # gleiches Modell nur einmal im Arbeitsspeicher
        self.engine = Engine(key, melden=self.bote.meldung.emit)
        self.ablaeufe = []
        for v in self.cfg["verbindungen"]:
            q = bezeichnung(v["kai_url"])
            a = Arbeiter(Kai(v["kai_url"], v["token"]), self.engine, melden=lambda t, q=q: self.bote.meldung.emit(f"{q}: {t}"),
                         erledigt=self.bote.erledigt.emit, status=lambda st, q=q: self.bote.status.emit(q, st),
                         sprecher=self.sprecher_holen(), hoerer=self.hoerer_holen(), quelle=q, begonnen=self.bote.begonnen.emit,
                         zaehlen=self.protokoll.zaehlen)
            self.ablaeufe.append(a); a.start()
        self.start_knopf.setEnabled(False); self.stopp_knopf.setEnabled(True)

    def anhalten(self):
        for a in self.ablaeufe:
            a.stoppen()
        self.ablaeufe = []
        if self.engine:
            self.engine.stoppen(); self.engine = None
        self._start_nach_laden = None
        for k in list(self.protokoll.laufend):           # abgebrochene Aufträge nicht ewig als „läuft“ zeigen
            if not k.startswith("mac:"):
                self.protokoll.abgebrochen(k)
        self.stati = {}
        self.status_setzen("", "aus"); self.start_knopf.setEnabled(True); self.stopp_knopf.setEnabled(False)

    def zeigen(self):
        self.show(); self.raise_(); self.activateWindow()

    def beenden(self):
        self.beim_beenden()
        QApplication.quit()

    def beim_beenden(self):
        """App beenden (Menü „Beenden“, Cmd+Q, Abmelden): Abläufe, Laden, Chat-Modell, Heimnetz und Stimme beenden."""
        self.anhalten(); self.lader.anhalten()
        if self._chat_engine:
            self._chat_engine.stoppen()
        self.heimnetz.stoppen()
        if getattr(self, "_sprecher", None):
            self._sprecher.stoppen()

    def closeEvent(self, ev):          # Fenster schließen = im Hintergrund weiterarbeiten
        ev.ignore(); self.hide()
        self.tray.showMessage("KAI KI", "Läuft im Hintergrund weiter (Symbol oben in der Menüleiste).", QSystemTrayIcon.Information, 3000)

    # ---------- Rückmeldungen ----------
    def meldung(self, text: str):
        if hasattr(self, "aktivitaet"):
            self.aktivitaet.meldung(text)

    def begonnen(self, e: dict):
        self.protokoll.begonnen(f"{e.get('quelle', '')}:{e.get('id')}", e.get("quelle", ""), e.get("art", "lesen"), e.get("text", ""),
                                e.get("modell"))
        self.aktivitaet.auffrischen()

    def erledigt(self, e: dict):
        """Erledigter Auftrag aus KAI → Aktivität (bleibt nach Neustart, mit Tokens hinein/heraus)."""
        self.protokoll.beendet(f"{e.get('quelle', '')}:{e.get('id')}", {**e, "von": e.get("quelle", "")})
        self.aktivitaet.auffrischen()

    def status_setzen(self, quelle: str, s: str):
        if quelle:
            self.stati[quelle] = s
        laeuft = self.laeuft()
        if not self.stati or not laeuft:
            text = STATUS_TEXT.get(s, s); farbe = STATUS_FARBE.get(s, "#b07a17")
        else:
            text = " · ".join(f"{q}: {STATUS_TEXT.get(x, x)}" for q, x in self.stati.items())
            werte = list(self.stati.values())
            farbe = next((STATUS_FARBE[x] for x in ("fehler", "getrennt") if x in werte), None) or \
                next((STATUS_FARBE.get(x, "#b07a17") for x in werte if x != "bereit"), STATUS_FARBE["bereit"])
        self.status.setText(text)
        if not laeuft:                    # kein Ablauf mehr (Fehler beim Start): „Starten“ anbieten
            self.start_knopf.setEnabled(True); self.stopp_knopf.setEnabled(False)
        else:
            self.start_knopf.setEnabled(False); self.stopp_knopf.setEnabled(True)
        self.tray.setIcon(punkt(farbe)); self.tray.setToolTip(f"KAI KI – {text}")
        self.reiter.stand_setzen(text, farbe)
        self.verbindungen_zeigen()


def main():
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    app.setApplicationDisplayName("KAI KI")
    f = Fenster(); f.show()
    app.aboutToQuit.connect(f.beim_beenden)    # Cmd+Q / Abmelden: Rechenprogramm, Heimnetz und Stimme mit beenden (liefen sonst weiter)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
