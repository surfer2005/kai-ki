"""Oberfläche der App „KAI KI“: koppeln, Modell wählen, Stand und erledigte Aufträge sehen. Läuft weiter im Hintergrund
(Symbol oben in der Menüleiste), solange die App offen ist."""
import sys
import threading

from PySide6.QtCore import QEvent, QObject, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QIcon, QPixmap, QPainter, QColor
from PySide6.QtWidgets import (QApplication, QComboBox, QFrame, QGridLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QMainWindow, QMenu, QMessageBox, QPushButton, QScrollArea, QSizePolicy,
                               QStackedWidget, QSystemTrayIcon, QTabWidget, QToolButton, QVBoxLayout, QWidget)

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
from . import autostart
from .lader import ABGEBROCHEN, Lader
from .modellliste import ModellListe
from .engine import parallel_plaetze
from .heimnetz import HeimnetzDienst
from .heimnetzfenster import HeimnetzGruppe, Schalter, plakette
from .aktivitaet import aufgabe_text
from .aussehen import farbe
from .sprecher_wahl import STIMME_NAME, SprecherWahl, braucht as stimme_braucht, halten, kai_aufgaben, schnell_da, vorladen_an, vorlesen_gebraucht

STATUS_TEXT = {"aus": "angehalten", "ruht": "alle Aufgaben aus — nimmt keine Aufträge an", "startet": "Modell wird geladen …",
               "bereit": "bereit – wartet auf Aufträge",
               "arbeitet": "liest gerade eine Seite …", "spricht": "spricht gerade einen Text …", "chattet": "beantwortet eine Frage aus dem KI-Chat …", "hoert": "erkennt gesprochene Sprache …", "getrennt": "KAI nicht erreichbar", "fehler": "Fehler"}
STATUS_FARBE = {"ruht": "#8a8f8c", "bereit": "#2e7d5b", "arbeitet": "#1f6e9c", "spricht": "#1f6e9c", "chattet": "#1f6e9c", "hoert": "#1f6e9c", "startet": "#b07a17", "getrennt": "#b3412f", "fehler": "#b3412f", "aus": "#8a8f8c"}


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


def zeile_mit(*ws, dehnen: int | None = None) -> QWidget:
    """Mehrere Bausteine nebeneinander (ohne Rand) — für die Zeilen der Einstellungen."""
    z = QWidget(); h = QHBoxLayout(z); h.setContentsMargins(0, 0, 0, 0); h.setSpacing(8)
    for i, w in enumerate(ws):
        h.addWidget(w, 1 if i == dehnen else 0, Qt.AlignVCenter)
    if dehnen is None:
        h.addStretch()
    return z


def raster_gruppe(titel: str) -> tuple[QGroupBox, QGridLayout]:
    g = QGroupBox(titel)
    r = QGridLayout(g); r.setColumnMinimumWidth(0, 200); r.setColumnStretch(1, 1); r.setHorizontalSpacing(14); r.setVerticalSpacing(10)
    g.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Minimum)
    return g, r


def leise(text: str) -> QLabel:
    lab = QLabel(text); lab.setWordWrap(True); ton(lab, "leise")
    return lab


# Die Aufgaben, die dieser Mac für KAI übernimmt (Einstellungen → KAI, 0.1.35) — Schlüssel = Auftragsart bzw. (Sprechen) Zweck in KAI.
# 0.1.37 (Peter 2026-12-07: „Vorlesen, Vertonen … mit 2 Schaltern, weil ja grundsätzlich das Vertonen eingeschaltet sein soll“): zwei
# getrennte Schalter statt „Vorlesen / Vertonen“.
AUFGABEN = [("lesen", "Lieferscheine lesen"), ("chat", "KI-Chat beantworten"), ("hoeren", "Mikrofon (Sprache erkennen)"),
            ("vorlesen", "Vorlesen"), ("vertonen", "Vertonen")]
VORLESEN_HINWEIS = ("Antworten im <b>KI-Chat in KAI</b> vorlesen. Geht nur, wenn unter Allgemein „Stimme geladen halten“ an ist — dann "
                    "kommt der erste Satz sofort.")
VERTONUNG_HINWEIS = ("<b>Vertonung der Erklärvideos</b> und Hörprobe aus KAI — immer mit Qwen3-TTS und derselben Männerstimme. Vertonen lädt "
                     "die Stimme bei Bedarf selbst, unabhängig von „Stimme geladen halten“. Ist es hier aus, vertont KAI über diesen Mac keine Filme.")
STIMME_HINWEIS = ("Der Schalter gilt nur fürs <b>Vorlesen von Antworten</b> (Chat, Heimnetz, KI-Chat in KAI). Auf einem neu eingerichteten "
                  "Mac ist er aus und wird ausdrücklich eingeschaltet. Gehalten wird die Stimme nur, solange irgendwo Vorlesen an ist "
                  "(KAI → Vorlesen, Chat → Vorlesen oder Heimnetz → Vorlesen) — sonst ist der Speicher frei. Nach dem Laden spricht sie einmal "
                  "stumm vorab, damit schon der erste Satz sofort kommt. Liegt unten „Qwen3-TTS schnell (Vorlesen)“ auf dem Mac, liest diese "
                  "schnellere Variante vor (gleiche Männerstimme, etwa 2 GB im Arbeitsspeicher) — sonst Qwen3-TTS.<br><b>Vertonen</b> "
                  "(Erklärvideos, Hörprobe) läuft immer mit Qwen3-TTS: Die App lädt es dann selbst — beim ersten Satz dauert das gut eine "
                  "Minute, das merkt niemand, weil im Hintergrund vertont wird. Danach wird der Speicher 15 Minuten (Mac mit 16 GB und "
                  "schneller Variante: 5 Minuten) nach dem letzten Vertonungsauftrag wieder frei — es sei denn, Qwen3-TTS liest auch vor "
                  "und der Schalter ist an.")


class AutostartGruppe(QGroupBox):
    """Einstellungen → Allgemein → „Beim Anmelden starten“ (0.1.38, Peter 2026-12-09: der Mac mini soll nach einem Neustart von selbst
    weiterarbeiten). Schalter = LaunchAgent vorhanden (`autostart.py`), Vorgabe aus; wirkt ab der nächsten Anmeldung."""

    def __init__(self):
        super().__init__("Start")
        r = QGridLayout(self); r.setColumnMinimumWidth(0, 200); r.setColumnStretch(1, 1); r.setHorizontalSpacing(14); r.setVerticalSpacing(10)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Minimum)
        self.schalter = Schalter("Beim Anmelden starten"); self.schalter.setChecked(autostart.ist_an())
        self.schalter.toggled.connect(self.umschalten)
        self.text = leise("")
        r.addWidget(QLabel("Beim Anmelden starten"), 0, 0, Qt.AlignLeft | Qt.AlignTop)
        r.addWidget(zeile_mit(self.schalter, self.text, dehnen=1), 0, 1)
        self.hinweis = leise(autostart.HINWEIS)
        r.addWidget(self.hinweis, 1, 0, 1, 2)
        self.zeichnen()

    def umschalten(self, an: bool) -> None:
        try:
            autostart.setzen(an)
        except OSError as e:
            self.text.setText(f"Ging nicht: {e}")
            self.schalter.blockSignals(True); self.schalter.setChecked(autostart.ist_an()); self.schalter.blockSignals(False)
            return
        self.zeichnen()

    def zeichnen(self) -> None:
        an = autostart.ist_an()
        self.text.setText("An: KAI KI startet nach jeder Anmeldung an diesem Mac von selbst (ab der nächsten Anmeldung)." if an else
                          "Aus: KAI KI startet nur, wenn jemand die App öffnet.")


class StimmeGruppe(QGroupBox):
    """Einstellungen → Allgemein → „Stimme zum Vorlesen“ (0.1.35, Klick-Dummy Version 8): die feste Stimme, der Schalter „Stimme geladen
    halten“ (an = geladen, Vorlesen sofort; aus = Speicher frei, Vorlesen von Antworten geht dann nicht — Meldung statt Wartezeit;
    Vertonen läuft immer) und der Zustand."""

    def __init__(self, fenster: "Fenster"):
        super().__init__("Stimme zum Vorlesen")
        self.f = fenster
        r = QGridLayout(self); r.setColumnMinimumWidth(0, 200); r.setColumnStretch(1, 1); r.setHorizontalSpacing(14); r.setVerticalSpacing(10)
        stimme = QLabel(f"<b>{STIMME_NAME}</b> <span style='font-size:12px'>(fest, für KAI, Chat und Heimnetz)</span>")
        stimme.setTextFormat(Qt.RichText)
        r.addWidget(QLabel("Stimme"), 0, 0); r.addWidget(stimme, 0, 1)
        self.schalter = Schalter("Stimme geladen halten"); self.schalter.setChecked(vorladen_an(fenster.cfg))
        self.schalter.toggled.connect(self.umschalten)
        self.text = leise("")
        r.addWidget(QLabel("Stimme geladen halten"), 1, 0, Qt.AlignLeft | Qt.AlignTop)
        r.addWidget(zeile_mit(self.schalter, self.text, dehnen=1), 1, 1)
        self.zustand = QLabel("")
        r.addWidget(QLabel("Zustand"), 2, 0); r.addWidget(zeile_mit(self.zustand), 2, 1)
        self.hinweis = leise(STIMME_HINWEIS); self.hinweis.setTextFormat(Qt.RichText)
        r.addWidget(self.hinweis, 3, 0, 1, 2)
        self.zeichnen()

    def umschalten(self, an: bool) -> None:
        self.f.cfg["vorlesen_vorladen"] = an; speichern(self.f.cfg)
        sp = self.f.sprecher_holen()
        if an:
            sp.abgleichen()                         # lädt im Hintergrund, wenn irgendwo Vorlesen an ist
            QTimer.singleShot(400, self.zeichnen)
        else:
            sp.ausschalten()
        self.f.kai_melden()                       # KAI sofort sagen, ob Vorlesen auf diesem Mac geht
        self.zeichnen(); self.f.aufgaben_zeichnen()

    def zeichnen(self) -> None:
        an = vorladen_an(self.f.cfg)
        if self.schalter.isChecked() != an:
            self.schalter.blockSignals(True); self.schalter.setChecked(an); self.schalter.blockSignals(False)
        groesse = "etwa 2 GB" if schnell_da() else "etwa 4 GB"
        gebraucht = vorlesen_gebraucht(self.f.cfg)
        self.text.setText(("An, aber Vorlesen ist überall aus (KAI, Chat, Heimnetz) — die Stimme bleibt deshalb nicht geladen, der Speicher "
                           "ist frei." if not gebraucht else
                           f"An: die Stimme zum Vorlesen ({self.f.sprecher_holen().vorlese_name()}) ist geladen und bleibt im Arbeitsspeicher "
                           f"({groesse}) — Vorlesen kommt sofort.") if an else
                          "Aus: die Stimme ist nicht geladen, der Speicher ist frei. Vorlesen von Antworten geht nicht — im Chat, im Heimnetz "
                          "und im KI-Chat in KAI erscheint sofort „Die Stimme ist ausgeschaltet“. Vertonen geht trotzdem.")
        sp = self.f.sprecher_holen()
        z = sp.zustand()
        if z == "laedt":
            plakette(self.zustand, "wird geladen …", "blau")
            if not getattr(self, "_folgt", False):                  # Stand verfolgen, bis geladen (nur ein Zeitgeber)
                self._folgt = True
                QTimer.singleShot(2000, lambda: (setattr(self, "_folgt", False), self.zeichnen()))
        elif z == "geladen" and an:
            plakette(self.zustand, f"geladen · bereit ({sp.vorlese_name()})", "gruen")
        elif z in ("geladen", "vertonung"):
            plakette(self.zustand, f"für die Vertonung geladen · frei {sp.freigabe_s // 60} Minuten nach dem letzten Auftrag"
                     + (" · Vorlesemodell wird geladen" if an and z == "vertonung" else ""), "blau")
        elif z == "fehlt":
            plakette(self.zustand, "liegt nicht auf dem Mac — Qwen3-TTS unten laden", "rot")
        else:
            plakette(self.zustand, ("nicht geladen" if gebraucht else "nicht geladen · Vorlesen überall aus") if an else "ausgeschaltet", "gelb")
        self.zustand.setToolTip(sp.fehler() or "")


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
        self.bote = Bote(self)
        self.bote.meldung.connect(self.meldung)
        self.bote.erledigt.connect(self.erledigt)
        self.bote.status.connect(self.status_setzen)
        self.bote.begonnen.connect(self.begonnen)

        # ===== Einstellungen (0.1.35, Klick-Dummy „KAI KI“ Version 8): Reiter KAI · Chat · Heimnetz · Allgemein — jede Einstellung genau
        # einmal; Hell · Automatisch · Dunkel bleibt unten in der Seitenleiste =====
        self.einst_reiter = QTabWidget(); self.einst_reiter.setDocumentMode(True); self.einst_reiter.setObjectName("einstreiter")

        def reiter_seite() -> tuple[QWidget, QVBoxLayout]:
            s = QWidget(); s.setObjectName("seite"); v = QVBoxLayout(s); v.setContentsMargins(0, 12, 0, 0); v.setSpacing(10)
            return s, v

        # ----- Reiter KAI -----
        s_kai, v_kai = reiter_seite()
        self.verb_gruppe, self.verb_raster = raster_gruppe("Verbindungen")
        self.verb_box = QWidget(); self.verb_zeilen_raster = QGridLayout(self.verb_box)
        self.verb_zeilen_raster.setContentsMargins(0, 0, 0, 0); self.verb_zeilen_raster.setHorizontalSpacing(16); self.verb_zeilen_raster.setVerticalSpacing(6)
        self.verb_zeilen_raster.setColumnStretch(1, 1)
        self.verb_raster.addWidget(self.verb_box, 0, 0, 1, 2)
        self.neu_koppeln_knopf = QPushButton("+ Neue Verbindung koppeln"); self.neu_koppeln_knopf.clicked.connect(self.koppeln_zeigen)
        self.verb_raster.addWidget(zeile_mit(self.neu_koppeln_knopf, leise("KAI-Adresse und Code (KAI: Administration → KI → Geräte → "
                                                                          "„Gerät koppeln“)"), dehnen=1), 1, 0, 1, 2)
        # Koppeln (Peter 2026-11-18: „Anmeldefenster zu klein“ — breite Felder, nie gestaucht)
        self.koppeln_block = QWidget(); rk = QGridLayout(self.koppeln_block); rk.setContentsMargins(0, 4, 0, 0)
        rk.setColumnMinimumWidth(0, 200); rk.setColumnStretch(1, 1); rk.setHorizontalSpacing(14); rk.setVerticalSpacing(8)
        self.adresse = QLineEdit(); self.adresse.setPlaceholderText("https://kai-bsb.de  (Produktion)   oder   https://kai-bsb.de/test")
        self.code = QLineEdit(); self.code.setPlaceholderText("XXXX-XXXX")
        for feld in (self.adresse, self.code):
            feld.setMinimumHeight(30); feld.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.code.returnPressed.connect(self.koppeln)
        rk.addWidget(QLabel("KAI-Adresse"), 0, 0, Qt.AlignLeft | Qt.AlignVCenter); rk.addWidget(self.adresse, 0, 1)
        rk.addWidget(QLabel("Code"), 1, 0, Qt.AlignLeft | Qt.AlignVCenter); rk.addWidget(self.code, 1, 1)
        rk.addWidget(leise("Den Code erzeugt KAI unter Administration → KI → Geräte („Gerät koppeln“, 30 Minuten gültig)."), 2, 1)
        self.koppeln_knopf = QPushButton("Koppeln"); self.koppeln_knopf.setMinimumWidth(120); self.koppeln_knopf.clicked.connect(self.koppeln); primaer(self.koppeln_knopf)
        rk.addWidget(self.koppeln_knopf, 3, 1, Qt.AlignRight)
        self.gekoppelt = leise("")
        rk.addWidget(self.gekoppelt, 4, 0, 1, 2)
        self.verb_raster.addWidget(self.koppeln_block, 2, 0, 1, 2)
        self._koppeln_offen = False
        v_kai.addWidget(self.verb_gruppe)

        g_modell, r_modell = raster_gruppe("Antwortmodell für KAI")
        self.modell = QComboBox(); self.modell.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.modell.setMinimumContentsLength(22); self.modell.view().setMinimumWidth(440)
        self.modell.activated.connect(lambda _i: self.dienst_auswahl(self.modell))
        self.speichern_knopf = QPushButton("Speichern"); primaer(self.speichern_knopf); self.speichern_knopf.clicked.connect(self.dienst_speichern)
        self.gespeichert = QLabel(""); self.gespeichert.setWordWrap(True)
        # 0.1.44 (Peter 10.12.: der Text neben „Gespeichert“ hatte keinen Platz und schnitt die Hinweise an): Rückmeldung in eigener Zeile
        r_modell.addWidget(QLabel("Modell"), 0, 0); r_modell.addWidget(zeile_mit(self.modell, self.speichern_knopf), 0, 1)
        r_modell.addWidget(self.gespeichert, 1, 1)
        r_modell.addWidget(leise("Lieferscheine lesen und KI-Chat beantworten. Zur Wahl steht, was unter Allgemein → „Modelle auf diesem Mac“ "
                                 "liegt; ein Wechsel gilt mit „Speichern“ (das Modell startet neu)."), 2, 1)
        # 0.1.40 (Peter 2026-12-09): KAI darf je Auftrag ein anderes Modell verlangen (Vergleich von Testmodellen) — Vorgabe aus
        self.umschalten_schalter = Schalter("Modell aus KAI umschalten erlauben")
        self.umschalten_schalter.setChecked(self.umschalten_an())
        self.umschalten_schalter.toggled.connect(self.umschalten_setzen)
        r_modell.addWidget(QLabel("Umschalten"), 3, 0); r_modell.addWidget(self.umschalten_schalter, 3, 1)
        r_modell.addWidget(leise("An = ein Auftrag aus KAI darf ein anderes Modell dieses Macs verlangen (vollständig geladen und per "
                                 "Prüfsumme bestätigt); das Rechenprogramm startet dafür neu, laufende Aufträge rechnen vorher zu Ende. "
                                 "Aufträge ohne Angabe rechnen immer mit dem Modell oben. Aus = solche Aufträge gehen mit Fehler zurück."), 4, 1)
        v_kai.addWidget(g_modell)

        g_aufg, r_aufg = raster_gruppe("Was dieser Mac für KAI macht")
        r_aufg.setColumnMinimumWidth(0, 220)
        self.aufgaben_schalter: dict[str, Schalter] = {}
        self.aufgaben_stand: dict[str, QLabel] = {}
        zeile = 0
        for key, name in AUFGABEN:
            sch = Schalter(name); sch.setChecked(self.aufgaben()[key]); sch.toggled.connect(lambda an, k=key: self.aufgabe_umschalten(k, an))
            st = QLabel(""); st.setTextFormat(Qt.RichText); st.setWordWrap(True)
            r_aufg.addWidget(QLabel(f"<b>{name}</b>"), zeile, 0); r_aufg.addWidget(zeile_mit(sch, st, dehnen=1), zeile, 1)
            self.aufgaben_schalter[key], self.aufgaben_stand[key] = sch, st
            zeile += 1
            if key in ("vorlesen", "vertonen"):
                vh = leise(VORLESEN_HINWEIS if key == "vorlesen" else VERTONUNG_HINWEIS); vh.setTextFormat(Qt.RichText)
                setattr(self, "vorlesen_hinweis" if key == "vorlesen" else "vertonung_hinweis", vh)
                r_aufg.addWidget(vh, zeile, 1); zeile += 1
        self.alles_knopf = QPushButton("Alles starten"); self.alles_knopf.clicked.connect(self.alles_umschalten)
        self.status = QLabel(STATUS_TEXT["aus"]); self.status.setWordWrap(True)
        r_aufg.addWidget(QLabel("Alle Aufgaben"), zeile, 0); r_aufg.addWidget(zeile_mit(self.alles_knopf, self.status, dehnen=1), zeile, 1); zeile += 1
        r_aufg.addWidget(leise("Jeder Schalter gilt für Produktion und Test gemeinsam. Aus = dieser Mac nimmt diese Aufträge nicht an; KAI zeigt "
                               "dann „Gerade übernimmt kein KI-Gerät diese Aufgabe“."), zeile, 0, 1, 2)
        v_kai.addWidget(g_aufg)
        v_kai.addStretch()
        self.verbindungen_zeigen()

        # ----- Reiter Allgemein (vor dem Chat gebaut: der Chat fragt die Modell-Liste) -----
        s_allg, v_allg = reiter_seite()
        if getattr(sys, "frozen", False):
            try:
                autostart.nachziehen()              # 0.1.38: App verschoben → Pfad im LaunchAgent berichtigen
            except OSError:
                pass
        self.autostart = AutostartGruppe(); v_allg.addWidget(self.autostart)
        self.stimme = StimmeGruppe(self); v_allg.addWidget(self.stimme)
        gm = QGroupBox("Modelle auf diesem Mac"); vm = QVBoxLayout(gm)
        self.modellliste = ModellListe(self.lader, self.benutzt_von, self.ram)
        self.modellliste.veraendert.connect(self.auswahlen_fuellen)
        self.modellliste.veraendert.connect(lambda: self.sprecher_holen().modelle_geaendert())   # schnelle Vorlese-Variante geladen/entfernt
        vm.addWidget(self.modellliste); v_allg.addWidget(gm); self.modelle_karte = gm
        v_allg.addStretch()
        self.lader.fertig.connect(self.geladen)

        # Seiten (0.1.27, Klick-Dummy): Chat · Aktivität · Training · Aufräumen, ganz unten Einstellungen
        reiter = Hauptbereich(__version__); self.reiter = reiter
        self.chat = ChatFenster(self.chat_engine, self.hoerer_holen, self.sprecher_holen, self.cfg, speichern,
                                modelle_info=self.chat_modelle, protokoll=self.protokoll)
        self.chat.zu_modellen.connect(self.zu_modellen)

        # ----- Reiter Chat -----
        s_chat, v_chat = reiter_seite()
        g_chat, r_chat = raster_gruppe("Chat auf diesem Mac")
        r_chat.addWidget(QLabel("Antwortmodell"), 0, 0, Qt.AlignLeft | Qt.AlignTop)
        # 0.1.44 (Peter 10.12.: „nach Antwortmodell auswählen auch noch einen Speichern-Button, dann wäre das gleich“) — wie unter KAI:
        # Auswahl ist erst ein Entwurf, „Speichern“ übernimmt; „Weitere Modelle laden …“ springt wie bisher sofort zu den Modellen
        self.chat.modell_wahl.activated.disconnect(self.chat.modell_gewaehlt)
        self.chat.modell_wahl.activated.connect(lambda _i: self.chat_modell_auswahl())
        self.chat_speichern_knopf = QPushButton("✓ Gespeichert"); primaer(self.chat_speichern_knopf); self.chat_speichern_knopf.setEnabled(False)
        self.chat_speichern_knopf.clicked.connect(self.chat_modell_speichern)
        self.chat_gespeichert = QLabel(""); self.chat_gespeichert.setWordWrap(True)
        r_chat.addWidget(zeile_mit(self.chat.modell_wahl, self.chat_speichern_knopf), 0, 1)
        r_chat.addWidget(self.chat_gespeichert, 1, 1)
        r_chat.addWidget(leise("Gilt auch für den Chat im Heimnetz. Ein anderes Modell als für KAI liegt zusätzlich im Arbeitsspeicher — auf einem "
                               "Mac mit 16 GB zu eng, dann steht hier nur „Wie für KAI“."), 2, 1)
        self.chat_vorlesen_schalter = Schalter("Vorlesen im Chat"); self.chat_vorlesen_schalter.setChecked(self.chat.vorlesen_an())
        self.chat_vorlesen_schalter.toggled.connect(lambda an: self.chat_schalter("chat_vorlesen", an))
        r_chat.addWidget(QLabel("Vorlesen"), 3, 0); r_chat.addWidget(zeile_mit(self.chat_vorlesen_schalter, leise("„Vorlesen“ unter jeder Antwort"), dehnen=1), 3, 1)
        self.chat_mikro_schalter = Schalter("Mikrofon im Chat"); self.chat_mikro_schalter.setChecked(self.chat.mikro_an())
        self.chat_mikro_schalter.toggled.connect(lambda an: self.chat_schalter("chat_mikro", an))
        r_chat.addWidget(QLabel("Mikrofon"), 4, 0)
        r_chat.addWidget(zeile_mit(self.chat_mikro_schalter, leise("Frage sprechen, erkannt wird auf diesem Mac"), dehnen=1), 4, 1)
        v_chat.addWidget(g_chat); v_chat.addStretch()

        # ----- Reiter Heimnetz -----
        s_heim, v_heim = reiter_seite()
        self.heimnetz = HeimnetzDienst(self.cfg, engine_holen=self.chat_engine, sprecher_holen=self.sprecher_holen,
                                       hoerer_holen=self.hoerer_holen, ram_gb=self.ram, protokoll=self.protokoll,
                                       melden=self.bote.meldung.emit)
        self.heimnetz_karte = HeimnetzGruppe(self.heimnetz, self.cfg, speichern, self.ram); v_heim.addWidget(self.heimnetz_karte)
        v_heim.addStretch()

        # 0.1.37 (Peter 2026-12-07: „den Reiter allgemein als erstes setzen“): Allgemein · KAI · Chat · Heimnetz, Allgemein beim Öffnen
        for s, name in ((s_allg, "Allgemein"), (s_kai, "KAI"), (s_chat, "Chat"), (s_heim, "Heimnetz")):
            self.einst_reiter.addTab(s, name)
        self.einst_index = {"allgemein": 0, "kai": 1, "chat": 2, "heimnetz": 3}
        self.einst_reiter.setCurrentIndex(self.einst_index["allgemein"])
        # Höhe = die des offenen Reiters (sonst rollt auch der kurze Reiter „Chat“ so weit wie „Allgemein“); die Breite bleibt die größte,
        # damit beim Umschalten nichts springt
        def reiter_hoehe(i: int) -> None:
            for j in range(self.einst_reiter.count()):
                self.einst_reiter.widget(j).setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred if j == i else QSizePolicy.Ignored)
            self.einst_reiter.updateGeometry()
        self.einst_reiter.currentChanged.connect(reiter_hoehe); reiter_hoehe(0)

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
        self.einstellungen_seite = seite("Einstellungen", "Was diese App anbietet und benutzt.", self.einst_reiter, breite=1000)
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
        # Stimme: „Stimme geladen halten“ an (und irgendwo Vorlesen an) = gleich im Hintergrund laden und aufwärmen; aus = nur Vertonen
        # lädt, 15 Minuten danach wieder frei
        if halten(self.cfg):
            self.sprecher_holen().vorladen_im_hintergrund()
            QTimer.singleShot(300, self.stimme.zeichnen)
        self.aufgaben_zeichnen()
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
            dazu(self.engine.modell_name, "KAI" + (" und Chat" if chat_gleich else ""), self.engine.proc)
        if self._chat_engine:
            dazu(self._chat_engine.modell_name, "Chat auf diesem Mac", self._chat_engine.proc)
        sp = getattr(self, "_sprecher", None)
        if sp:
            for name, rolle, proc in sp.im_speicher():
                dazu(name, rolle, proc)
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
        """Jede Minute: „Stimme geladen halten“ aus → 15 Minuten nach dem letzten Vertonungsauftrag freigeben; Anzeige in Einstellungen
        → Allgemein (Zustand) und → KAI (heute · zuletzt)."""
        sp = getattr(self, "_sprecher", None)
        if sp:
            sp.frei_geben_wenn_ruhig()
            sp.abgleichen()                         # z. B. Vorlesen im Heimnetz umgeschaltet → Stimme laden bzw. frei geben
        self.stimme.zeichnen(); self.aufgaben_zeichnen()

    # ---------- Einstellungen → KAI: Aufgaben (0.1.35) ----------
    def aufgaben(self) -> dict:
        """Die fünf Schalter „Was dieser Mac für KAI macht“ (gemerkt in `kai_aufgaben`, Vorgabe alle an — Vertonen also an)."""
        return kai_aufgaben(self.cfg)

    def umschalten_an(self) -> bool:
        """„Modell aus KAI umschalten erlauben“ (0.1.40, gemerkt in `kai_modell_umschalten`, Vorgabe aus)."""
        return self.cfg.get("kai_modell_umschalten") is True

    def umschalten_setzen(self, an: bool) -> None:
        self.cfg["kai_modell_umschalten"] = bool(an); speichern(self.cfg)
        self.kai_melden()

    def kai_zusatz(self) -> dict:
        """Was jede Verbindung mit „hallo“ an KAI meldet: welche Aufgaben dieser Mac übernimmt und ob die Stimme an ist. Ab 0.1.37 je
        Zweck ein eigener Schalter (`vorlesen`, `vertonen`); `sprechen` = eines von beiden (für ein KAI, das die Zwecke nicht kennt). Ob
        Vorlesen wirklich geht, sagt weiter `stimme_an` („Stimme geladen halten“), dann meldet KAI „Stimme ausgeschaltet“."""
        a = self.aufgaben()
        # 0.1.40: `umschalten` = Schalter „Modell aus KAI umschalten erlauben“; `modell`/`modelle` ergänzt der Ablauf (Arbeiter.zusatz)
        return {"aufgaben": {**a, "sprechen": a["vorlesen"] or a["vertonen"]}, "stimme_an": vorladen_an(self.cfg),
                "umschalten": self.umschalten_an()}

    def kai_melden(self) -> None:
        """Nach dem Umschalten sofort an alle Verbindungen melden (nicht erst nach 30 s) — im Hintergrund."""
        for a in self.ablaeufe:
            threading.Thread(target=a.hallo_jetzt, name="hallo", daemon=True).start()

    def aufgabe_umschalten(self, key: str, an: bool) -> None:
        a = self.aufgaben(); a[key] = bool(an)
        a["sprechen"] = a["vorlesen"] or a["vertonen"]          # für ältere Fassungen der App, falls jemand zurückgeht
        self.cfg["kai_aufgaben"] = a; speichern(self.cfg)
        self.kai_melden(); self.aufgaben_zeichnen()
        if key == "vorlesen":
            self.stimme_abgleichen()

    def stimme_abgleichen(self) -> None:
        """Vorlesen irgendwo umgeschaltet: Stimme laden bzw. frei geben (im Hintergrund — ein Dienst braucht beim Beenden bis zu 10 s)."""
        sp = self.sprecher_holen()
        threading.Thread(target=sp.abgleichen, name="stimme-abgleichen", daemon=True).start()
        QTimer.singleShot(400, self.stimme.zeichnen)

    def aufgaben_zeichnen(self) -> None:
        """Je Aufgabe „heute n · zuletzt hh:mm“ aus der Aktivität (Aufträge aus KAI), „aus · nimmt keine Aufträge an“ bzw. beim Vorlesen
        „Vorlesen: Stimme ausgeschaltet · Vertonen läuft“, wenn „Stimme geladen halten“ aus ist."""
        if not hasattr(self, "aufgaben_stand"):
            return
        an = self.aufgaben(); je = self.protokoll.je_aufgabe()
        for key, _name in AUFGABEN:
            sch, st = self.aufgaben_schalter[key], self.aufgaben_stand[key]
            if sch.isChecked() != an[key]:
                sch.blockSignals(True); sch.setChecked(an[key]); sch.blockSignals(False)
            if not an[key]:
                st.setText("aus · nimmt keine Aufträge an"); ton(st, "leise"); continue
            text = aufgabe_text(je[key])
            if key == "vorlesen" and not vorladen_an(self.cfg):
                text += (f" · <span style='color:{farbe('gelb')};font-weight:600'>Stimme ausgeschaltet</span> (Allgemein → „Stimme geladen "
                         f"halten“)")
            st.setText(text); st.setProperty("ton", None); st.style().unpolish(st); st.style().polish(st)

    def alles_umschalten(self) -> None:
        """„Alles anhalten“ (Abläufe und Modell beenden, KAI erfährt es sofort) bzw. „Alles starten“."""
        if self.laeuft() or getattr(self, "_start_nach_laden", None):
            self.anhalten()
        else:
            self.starten()

    # ---------- Einstellungen → Chat (0.1.35) ----------
    def chat_schalter(self, schluessel: str, an: bool) -> None:
        self.cfg[schluessel] = bool(an); speichern(self.cfg)
        self.chat.einstellungen_neu()
        if schluessel == "chat_vorlesen":
            self.stimme_abgleichen()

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
        """Auswahlfelder (Einstellungen → KAI und → Chat) neu füllen — nur, was laut „Modelle auf diesem Mac“ da ist (Peter 2026-12-02).
        Das gespeicherte Modell bleibt sichtbar, auch wenn es (noch) nicht auf dem Mac liegt."""
        da = self.modellliste.da
        entwurf = getattr(self, "_entwurf", None) or {}
        gew_modell = entwurf.get("modell", self.cfg.get("modell", VORGABE_MODELL))
        modelle_ = [(f"{m['name']} – {m['groesse']}", k) for k, m in modelle_verfuegbar().items()
                    if da(f"llm:{k}") or k == gew_modell]
        modelle_ = [(t + ("" if da(f"llm:{k}") else " — nicht auf dem Mac"), k) for t, k in modelle_]
        self._fuellen(self.modell, modelle_, gew_modell, "Weitere Modelle laden …")
        self.dienst_stand()
        if hasattr(self, "stimme"):
            self.stimme.zeichnen()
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

    # ---------- Antwortmodell des Chats: Entwurf → „Speichern“ (0.1.44, wie das Antwortmodell für KAI) ----------
    def chat_modell_auswahl(self) -> None:
        w = self.chat.modell_wahl
        if w.currentData() == self.chat.WEITERE:
            self.chat.modell_gewaehlt(); return
        geaendert = (w.currentData() or None) != (self.cfg.get("chat_modell") or None)
        self.chat_speichern_knopf.setText("Speichern" if geaendert else "✓ Gespeichert"); self.chat_speichern_knopf.setEnabled(geaendert)
        self.chat_gespeichert.setText("Nicht gespeichert" if geaendert else ""); ton(self.chat_gespeichert, "gelb")

    def chat_modell_speichern(self) -> None:
        self.chat.modell_gewaehlt()
        self.chat_speichern_knopf.setText("✓ Gespeichert"); self.chat_speichern_knopf.setEnabled(False)
        self.chat_gespeichert.setText(f"Der Chat antwortet ab jetzt mit {self.chat.modell_wahl.currentText()}."); ton(self.chat_gespeichert, "gruen")

    def zu_modellen(self) -> None:
        """„Weitere … laden“: zu Einstellungen → Allgemein → Modelle auf diesem Mac."""
        self.reiter.setCurrentIndex(self.einstellungen_index)
        self.einst_reiter.setCurrentIndex(self.einst_index["allgemein"])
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
            self.meldung(f"{name}: Laden fehlgeschlagen — {fehler}" if fehler else f"{name} liegt jetzt auf dem Mac — unter Einstellungen → KAI und → Chat wählbar.")
        self.auswahlen_fuellen()

    def benutzt_von(self, mid: str) -> list[str]:
        """Wer ein Modell gerade gewählt hat (Einstellungen → Modelle, Spalte „Benutzt von“; Entfernen geht nur ohne)."""
        wer = []
        kai = self.cfg.get("modell", VORGABE_MODELL)
        if mid == f"llm:{kai}":
            wer.append("KAI")
        if mid == f"llm:{self.chat_modell_key()}":
            wer.append("Chat")
            if getattr(self, "heimnetz", None) and self.heimnetz.e["an"]:
                wer.append("Heimnetz")
        if mid in stimme_braucht():                    # feste Stimme: KAI, Chat und Heimnetz (Chatterbox wird nicht mehr benutzt)
            wer.append(("Vertonen" if schnell_da() else "Vorlesen / Vertonen") if mid == "qwen-klon" else "Vorlesen (Stimme einmal erzeugen)")
        if mid == "whisper":
            wer.append("Mikrofon")
        return wer

    # ---------- Antwort-Modell des Chats ----------
    def chat_modelle(self) -> list[tuple]:
        """Für die Auswahl unter Einstellungen → Chat: [(Text, key, wählbar)] — „Wie für KAI“ und jedes geladene Modell, das neben dem
        KAI-Modell Platz hat (MacBook Air 16 GB: keins)."""
        kai = self.cfg.get("modell", VORGABE_MODELL)
        raus = [(f"Wie für KAI ({MODELLE.get(kai, {}).get('name', kai).replace(' (empfohlen)', '')})", "", True)]
        for k, m in modelle_verfuegbar().items():
            ml = getattr(self, "modellliste", None)
            if k == kai or not (ml.da(f"llm:{k}") if ml is not None else modelle.auf_dem_mac(f"llm:{k}")):
                continue
            ok = modelle.parallel_passt(kai, k, self.ram)
            raus.append((m["name"] + ("" if ok else " — zu wenig Arbeitsspeicher neben dem KAI-Modell"), k, ok))
        return raus

    def chat_modell_key(self) -> str:
        """Welches Antwort-Modell der Chat wirklich nimmt: das eigene (wenn geladen und genug Platz), sonst das des KAI-Dienstes."""
        kai = self.cfg.get("modell", VORGABE_MODELL)
        k = self.cfg.get("chat_modell") or ""
        # 0.1.41: beim Aufbau des Fensters fragt die Modellliste schon hier nach, bevor self.modellliste steht (0.1.40 startete
        # deshalb gar nicht, sobald unter Chat ein eigenes Modell gewählt war) — dann direkt auf dem Mac nachsehen
        ml = getattr(self, "modellliste", None)
        da = ml.da(f"llm:{k}") if ml is not None else (bool(k) and modelle.auf_dem_mac(f"llm:{k}"))
        if k and k in modelle_verfuegbar() and da and modelle.parallel_passt(kai, k, self.ram):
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
    def _verb_stand(self, label: QLabel, q: str) -> None:
        st = self.stati.get(q)
        if not self.ablaeufe:
            plakette(label, "angehalten", "gelb")
        elif st is None or st == "startet":
            plakette(label, "startet …", "blau")
        elif st == "getrennt":
            plakette(label, "nicht erreichbar", "rot")
        elif st == "fehler":
            plakette(label, "Fehler", "rot")
        else:
            plakette(label, "verbunden", "gruen")
        label.setToolTip(STATUS_TEXT.get(st, st or "nicht gestartet"))

    def verbindungen_zeigen(self):
        """Einstellungen → KAI → Verbindungen: je Verbindung Name, Adresse, Stand (verbunden · startet · nicht erreichbar · angehalten)
        und „Entfernen“; darunter „+ Neue Verbindung koppeln“ (ohne Verbindung gleich offen). Gleiche Verbindungen: nur den Stand
        auffrischen (die Zeilen nicht bei jedem Auftrag neu bauen)."""
        vs = self.cfg["verbindungen"]
        schluessel = [v["kai_url"] for v in vs]
        if schluessel == getattr(self, "_verb_schluessel", None):
            for v, st in zip(vs, self._verb_staende):
                self._verb_stand(st, bezeichnung(v["kai_url"]))
        else:
            lay = self.verb_zeilen_raster
            while lay.count():
                w = lay.takeAt(0).widget()
                if w is not None:
                    w.deleteLater()
            self.entfernen_knoepfe, self._verb_staende = [], []
            if not vs:
                lay.addWidget(leise("Noch keine Verbindung — KAI-Adresse und Code eintragen, dann „Koppeln“."), 0, 0, 1, 4)
            for i, v in enumerate(vs):
                q = bezeichnung(v["kai_url"])
                name = QLabel(f"<b>{q}</b>"); name.setTextFormat(Qt.RichText)
                adr = QLabel(v["kai_url"]); ton(adr, "leise"); adr.setTextInteractionFlags(Qt.TextSelectableByMouse)
                adr.setToolTip(f"gekoppelt als „{v.get('name', '')}“")
                stand = QLabel(""); self._verb_stand(stand, q)
                weg = QPushButton("Entfernen"); weg.clicked.connect(lambda _=False, i=i: self.verbindung_entfernen(i))
                lay.addWidget(name, i, 0); lay.addWidget(adr, i, 1); lay.addWidget(stand, i, 2); lay.addWidget(weg, i, 3, Qt.AlignRight)
                self.entfernen_knoepfe.append(weg); self._verb_staende.append(stand)
            self._verb_schluessel = schluessel
        self.entfernen_knopf = self.entfernen_knoepfe[0] if self.entfernen_knoepfe else self.neu_koppeln_knopf
        offen = not vs or self._koppeln_offen
        self.koppeln_block.setVisible(offen); self.neu_koppeln_knopf.setVisible(bool(vs))
        self.neu_koppeln_knopf.setText("Koppeln ausblenden" if self._koppeln_offen and vs else "+ Neue Verbindung koppeln")
        self.gekoppelt.setText("" if not vs else "Weitere Verbindung (z. B. Produktion neben Test): Adresse und neuen Code aus dieser KAI eintragen.")
        if getattr(self, "chat", None):
            self.chat.symbole_auffrischen()            # „KI-Chat in KAI öffnen“ nur mit gekoppelter KAI

    def koppeln_zeigen(self):
        self._koppeln_offen = not self._koppeln_offen
        self.verbindungen_zeigen()
        if self._koppeln_offen:
            self.adresse.setFocus()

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
        self.code.clear(); self.adresse.clear(); self._koppeln_offen = False; self.verbindungen_zeigen(); self.training.auffrischen()
        self.anhalten(); self.starten()

    def verbindung_entfernen(self, i: int):
        if i < 0 or i >= len(self.cfg["verbindungen"]):
            return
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
            self.status.setText(f"{MODELLE[key]['name']} lädt im Hintergrund — die Aufgaben starten danach von selbst.")
            self.alles_knopf.setText("Alles anhalten")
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
                         zaehlen=self.protokoll.zaehlen, einstellung=self.kai_zusatz)
            self.ablaeufe.append(a); a.start()
        self.alles_knopf.setText("Alles anhalten")

    def anhalten(self):
        # KAI sofort sagen, dass dieser Mac nichts mehr übernimmt (sonst erst nach 3 Minuten ohne Lebenszeichen)
        aus = {"aufgaben": {**{k: False for k, _n in AUFGABEN}, "sprechen": False}, "stimme_an": vorladen_an(self.cfg)}
        for a in self.ablaeufe:
            name = MODELLE.get(self.engine.modell_key, {}).get("name", "") if self.engine else ""

            def abmelden(k=a.kai, n=name):
                try:
                    k.hallo(n, "aus", zusatz=aus)
                except Exception:  # noqa: BLE001 — nur Höflichkeit; KAI merkt es spätestens am fehlenden Lebenszeichen
                    pass
            threading.Thread(target=abmelden, name="abmelden", daemon=True).start()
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
        self.status_setzen("", "aus"); self.alles_knopf.setText("Alles starten")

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
        # kein Ablauf mehr (Fehler beim Start): „Alles starten“ anbieten
        self.alles_knopf.setText("Alles anhalten" if laeuft or getattr(self, "_start_nach_laden", None) else "Alles starten")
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
