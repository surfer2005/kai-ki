"""Oberfläche der App „KAI KI“: koppeln, Modell wählen, Stand und erledigte Aufträge sehen. Läuft weiter im Hintergrund
(Symbol oben in der Menüleiste), solange die App offen ist."""
import sys
from datetime import datetime

from PySide6.QtCore import QObject, QSize, Qt, Signal
from PySide6.QtGui import QAction, QIcon, QPixmap, QPainter, QColor
from PySide6.QtWidgets import (QApplication, QComboBox, QFormLayout, QFrame, QGridLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QMainWindow, QMenu, QMessageBox, QPushButton, QScrollArea, QSizePolicy,
                               QStackedWidget, QSystemTrayIcon, QToolButton, QVBoxLayout, QWidget)

from . import __version__
from .arbeiter import Arbeiter
from .aussehen import MODI, anwenden as aussehen_anwenden, primaer, symbol, ton
from .aufraeumfenster import AufraeumFenster
from .chatfenster import ChatFenster
from .trainingfenster import TrainingFenster
from .einstellungen import MODELLE, VORGABE_MODELL, bezeichnung, laden, modelle_verfuegbar, speichern, verbindungen
from .engine import Engine
from .kai import Kai, KaiFehler, adresse_ordnen
from .sprecher_wahl import SPRECHER_MODELLE, STIMMEN, VORGABE_SPRECHER, VORGABE_STIMME, SprecherWahl

STATUS_TEXT = {"aus": "nicht gestartet", "startet": "Modell wird geladen …", "bereit": "bereit – wartet auf Aufträge",
               "arbeitet": "liest gerade eine Seite …", "spricht": "spricht gerade einen Text …", "chattet": "beantwortet eine Frage aus dem KI-Chat …", "hoert": "erkennt gesprochene Sprache …", "getrennt": "KAI nicht erreichbar", "fehler": "Fehler"}
STATUS_FARBE = {"bereit": "#2e7d5b", "arbeitet": "#1f6e9c", "spricht": "#1f6e9c", "chattet": "#1f6e9c", "hoert": "#1f6e9c", "startet": "#b07a17", "getrennt": "#b3412f", "fehler": "#b3412f", "aus": "#8a8f8c"}


class Bote(QObject):
    """Nachrichten aus dem Arbeits-Thread in die Oberfläche (Qt verlangt das über Signale)."""
    meldung = Signal(str)
    erledigt = Signal(dict)
    status = Signal(str, str)        # Verbindung („Test“/„Produktion“), Status


def punkt(farbe: str) -> QIcon:
    pm = QPixmap(32, 32); pm.fill(Qt.transparent)
    p = QPainter(pm); p.setRenderHint(QPainter.Antialiasing); p.setBrush(QColor(farbe)); p.setPen(Qt.NoPen); p.drawEllipse(6, 6, 20, 20); p.end()
    return QIcon(pm)


MODUS_SYMBOL = {"hell": "sonne", "system": "system", "dunkel": "mond"}
MODUS_NAME = {"hell": "Hell", "system": "Wie macOS", "dunkel": "Dunkel"}


class Hauptbereich(QWidget):
    """Seitenleiste links (wie die Claude-App, Peter 2026-12-02) und rechts die Seiten. Hat die Reiter-Schnittstelle von
    QTabWidget (addTab, count, tabText, setCurrentIndex, currentIndex) — Aufrufer und Tests bleiben gleich."""
    modus_gewaehlt = Signal(str)

    def __init__(self, version: str):
        super().__init__()
        self.setObjectName("inhalt")
        lay = QHBoxLayout(self); lay.setContentsMargins(0, 0, 0, 0); lay.setSpacing(0)
        self.leiste = QWidget(); self.leiste.setObjectName("seitenleiste"); self.leiste.setFixedWidth(212)
        self.leiste.setAttribute(Qt.WA_StyledBackground, True)
        lv = QVBoxLayout(self.leiste); lv.setContentsMargins(8, 18, 8, 14); lv.setSpacing(6)
        kopf = QHBoxLayout(); kopf.setSpacing(6)
        marke = QLabel("KAI KI"); marke.setObjectName("marke")
        stand = QLabel(version); stand.setObjectName("marke_klein")
        kopf.addSpacing(12); kopf.addWidget(marke); kopf.addWidget(stand, 0, Qt.AlignBottom); kopf.addStretch()
        lv.addLayout(kopf); lv.addSpacing(12)
        self.nav = QListWidget(); self.nav.setObjectName("nav"); self.nav.setIconSize(QSize(18, 18)); self.nav.setFocusPolicy(Qt.NoFocus)
        self.nav.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff); self.nav.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        lv.addWidget(self.nav)
        # darunter: Gespräche des Chats (zusatz()), sonst freier Raum
        self.mitte = QVBoxLayout(); self.mitte.setContentsMargins(0, 10, 0, 0); lv.addLayout(self.mitte, 1)
        # Stand der KI unten in der Leiste (Punkt + kurzer Text)
        st = QHBoxLayout(); st.setSpacing(6)
        self.punkt = QLabel("●"); self.punkt.setObjectName("statuspunkt")
        self.stand = QLabel(""); self.stand.setWordWrap(True); ton(self.stand, "leise")
        st.addSpacing(12); st.addWidget(self.punkt, 0, Qt.AlignTop); st.addWidget(self.stand, 1)
        lv.addLayout(st); lv.addSpacing(6)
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
        self.stapel = QStackedWidget()
        lay.addWidget(self.leiste); lay.addWidget(self.stapel, 1)
        self._symbole: list[str] = []
        self._modus = "system"
        self.nav.currentRowChanged.connect(self.stapel.setCurrentIndex)
        self.nav.currentRowChanged.connect(lambda _i: self.symbole_auffrischen())

    def addTab(self, w: QWidget, name: str, sym: str = "geraet") -> int:
        self.nav.addItem(QListWidgetItem(name)); self._symbole.append(sym); self.stapel.addWidget(w)
        if self.nav.count() == 1:
            self.nav.setCurrentRow(0)
        self.symbole_auffrischen(); self.nav_hoehe()
        return self.nav.count() - 1

    def nav_hoehe(self) -> None:
        """Seiten-Liste so hoch wie ihre Einträge — der Rest der Leiste gehört den Gesprächen."""
        self.nav.ensurePolished()
        zeile = max(self.nav.sizeHintForRow(0), 30) if self.nav.count() else 0
        self.nav.setFixedHeight(zeile * self.nav.count() + 2 * self.nav.frameWidth() + 4 * self.nav.count())

    def zusatz(self, w: QWidget) -> None:
        """Ein Bereich unter den Seiten (die Gesprächsliste des Chats)."""
        self.mitte.addWidget(w, 1)

    def count(self) -> int:
        return self.nav.count()

    def tabText(self, i: int) -> str:
        return self.nav.item(i).text()

    def setCurrentIndex(self, i: int) -> None:
        self.nav.setCurrentRow(i)

    def currentIndex(self) -> int:
        return self.nav.currentRow()

    def symbole_auffrischen(self, modus: str | None = None) -> None:
        """Symbole in den Farben des aktuellen Modus (nach jedem Umschalten neu)."""
        if modus:
            self._modus = modus
        for i, s in enumerate(self._symbole):
            self.nav.item(i).setIcon(symbol(s, "text" if i == self.nav.currentRow() else "leise"))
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
        self.bote = Bote()
        self.bote.meldung.connect(self.meldung)
        self.bote.erledigt.connect(self.erledigt)
        self.bote.status.connect(self.status_setzen)

        w = QWidget(); w.setObjectName("seite"); lay = QVBoxLayout(w); lay.setContentsMargins(0, 0, 0, 0); lay.setSpacing(4)

        g1 = QGroupBox("Verbindungen zu KAI"); v1 = QVBoxLayout(g1)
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
        code_hilfe = QLabel("Den Code erzeugt KAI unter Einstellungen → Schnittstellen → KI → „Gerät koppeln“ (30 Minuten gültig).")
        code_hilfe.setWordWrap(True); ton(code_hilfe, "leise"); rk.addWidget(code_hilfe, 2, 1)
        self.koppeln_knopf = QPushButton("Koppeln"); self.koppeln_knopf.setMinimumWidth(120); self.koppeln_knopf.clicked.connect(self.koppeln); primaer(self.koppeln_knopf)
        rk.addWidget(self.koppeln_knopf, 3, 1, Qt.AlignRight)
        self.gekoppelt = QLabel(""); self.gekoppelt.setWordWrap(True); ton(self.gekoppelt, "leise")
        rk.addWidget(self.gekoppelt, 4, 0, 1, 2)
        gk.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Maximum)
        lay.addWidget(gk)
        self.verbindungen_zeigen()

        g2 = QGroupBox("Modell"); f2 = QFormLayout(g2)
        # links ausgerichtet, Felder füllen die Breite (der macOS-Stil stellt ein Formular sonst schmal in die Mitte)
        f2.setFormAlignment(Qt.AlignLeft | Qt.AlignTop); f2.setLabelAlignment(Qt.AlignLeft)
        f2.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        g2.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Maximum)
        self.modell = QComboBox()
        self.modelle_fuellen(self.cfg.get("modell", VORGABE_MODELL))
        self.modell.currentIndexChanged.connect(self.modell_gewechselt)
        zeile = QHBoxLayout(); self.start_knopf = QPushButton("Starten"); self.start_knopf.clicked.connect(self.starten); primaer(self.start_knopf)
        self.stopp_knopf = QPushButton("Anhalten"); self.stopp_knopf.clicked.connect(self.anhalten); self.stopp_knopf.setEnabled(False)
        zeile.addWidget(self.start_knopf); zeile.addWidget(self.stopp_knopf); zeile.addStretch()
        self.status = QLabel(STATUS_TEXT["aus"])
        f2.addRow("Modell", self.modell); f2.addRow("", zeile); f2.addRow("Status", self.status)
        lay.addWidget(g2)

        # Sprechen (Peter 2026-12-02): Chatterbox oder Qwen3-TTS, eingebaute Männer- oder Frauenstimme
        gs = QGroupBox("Sprechen für KAI"); fs = QFormLayout(gs)
        fs.setFormAlignment(Qt.AlignLeft | Qt.AlignTop); fs.setLabelAlignment(Qt.AlignLeft); fs.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        gs.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Maximum)
        self.sprecher_wahl = QComboBox()
        for k, (name, info) in SPRECHER_MODELLE.items():
            self.sprecher_wahl.addItem(f"{name} – {info}", k)
        self.sprecher_wahl.setCurrentIndex(max(0, self.sprecher_wahl.findData(self.cfg.get("sprecher_modell", VORGABE_SPRECHER))))
        self.sprecher_wahl.currentIndexChanged.connect(self.sprecher_gewechselt)
        self.stimme_wahl = QComboBox()
        for k, name in STIMMEN.items():
            self.stimme_wahl.addItem(name, k)
        self.stimme_wahl.setCurrentIndex(max(0, self.stimme_wahl.findData(self.cfg.get("sprecher_stimme", VORGABE_STIMME))))
        self.stimme_wahl.currentIndexChanged.connect(self.stimme_gewechselt)
        self.sprecher_hilfe = QLabel(""); self.sprecher_hilfe.setWordWrap(True); ton(self.sprecher_hilfe, "leise")
        fs.addRow("Sprecher", self.sprecher_wahl); fs.addRow("Eingebaute Stimme", self.stimme_wahl); fs.addRow("", self.sprecher_hilfe)
        lay.addWidget(gs)
        self.sprecher_hilfe_setzen()

        g3 = QGroupBox("Erledigte Aufträge"); v3 = QVBoxLayout(g3)
        self.liste = QListWidget(); self.liste.setMinimumHeight(140); v3.addWidget(self.liste)
        self.letzte_meldung = QLabel(""); self.letzte_meldung.setWordWrap(True); ton(self.letzte_meldung, "leise")
        v3.addWidget(self.letzte_meldung)
        lay.addWidget(g3, 1)
        # Seiten in der Seitenleiste (vorher Reiter oben): Gerät · Chat · Training · Aufräumen
        reiter = Hauptbereich(__version__); self.reiter = reiter
        reiter.addTab(seite("Gerät", "Rechnet für KAI auf diesem Mac — Belege lesen, KI-Chat, Sprechen, Hören — auch für mehrere KAI "
                                     "zugleich (z. B. Test und Produktion). Die App holt die Aufträge ab; nichts verlässt den Mac.", w), "Gerät", "geraet")
        self.chat = ChatFenster(lambda: self.engine, self.hoerer_holen, self.sprecher_holen, self.cfg, speichern)
        chat_seite = reiter.addTab(seite("", "", self.chat, rollen=False, breite=900), "Chat", "chat")
        # Gespräche (0.1.26) in der Seitenleiste; öffnen oder „+“ springt zum Chat
        reiter.zusatz(self.chat.liste)
        self.chat.liste.oeffnen.connect(lambda _g: reiter.setCurrentIndex(chat_seite))
        self.chat.liste.neu.connect(lambda: reiter.setCurrentIndex(chat_seite))
        # „Training“ (Weg 3, Peter 2026-11-18: Training-Zip in die App, gut für Laien): einrichten, Daten aus KAI holen, trainieren
        self.training = TrainingFenster(self.cfg, self.laeuft, self.anhalten, self.modell_verwenden)
        reiter.addTab(seite("Training", "Das Modell mit Beispielen aus KAI nachtrainieren — auf diesem Mac.", self.training), "Training", "training")
        # „Aufräumen“ (Peter 2026-11-22: „räum die Dokumente auf“): Ordner auf diesem Mac sortieren — erst Vorschlag, dann ausführen
        self.aufraeumen = AufraeumFenster(lambda: self.engine)
        reiter.addTab(seite("Aufräumen", "Ordner oder Postfach von der KI sortieren lassen — erst ein Vorschlag, ausgeführt wird nur, was du bestätigst.",
                            self.aufraeumen, breite=1400), "Aufräumen", "aufraeumen")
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

    def hoerer_holen(self):
        """Whisper: EIN Hörer für alle Verbindungen und den Chat-Reiter (sonst liefe das Modell doppelt)."""
        if not getattr(self, "_hoerer", None):
            from .hoerer import Hoerer
            self._hoerer = Hoerer()
        return self._hoerer

    def sprecher_holen(self):
        """EIN Sprecher (Wahl Chatterbox | Qwen3-TTS) für alle Verbindungen und den Chat-Reiter."""
        if not getattr(self, "_sprecher", None):
            self._sprecher = SprecherWahl(self.cfg, self.hoerer_holen)
        return self._sprecher

    # ---------- Aussehen und Sprechen ----------
    def aussehen_setzen(self, modus: str, speichern_: bool = True):
        if speichern_:
            self.cfg["aussehen"] = modus; speichern(self.cfg)
        aussehen_anwenden(QApplication.instance(), modus)
        self.reiter.symbole_auffrischen(modus)
        if hasattr(self.chat, "aussehen_auffrischen"):
            self.chat.aussehen_auffrischen()

    def sprecher_gewechselt(self):
        self.cfg["sprecher_modell"] = self.sprecher_wahl.currentData(); speichern(self.cfg); self.sprecher_hilfe_setzen()

    def stimme_gewechselt(self):
        self.cfg["sprecher_stimme"] = self.stimme_wahl.currentData(); speichern(self.cfg)

    def sprecher_hilfe_setzen(self):
        qwen = self.sprecher_wahl.currentData() == "qwen3"
        self.stimme_wahl.setEnabled(qwen)
        art = ("Qwen3-TTS (Alibaba, frei nutzbar): spricht mit der Stimmprobe aus KAI; ohne Probe mit der eingebauten Männer- "
               "oder Frauenstimme. Beim ersten Mal wird es eingerichtet (einige Minuten, gut 4,5 GB; für die eingebauten Stimmen "
               "einmal weitere 4,5 GB)." if qwen else "Chatterbox: spricht mit der Stimmprobe aus KAI, ohne Probe mit seiner eigenen Stimme.")
        self.sprecher_hilfe.setText(art + " Grundeinstellung für Sprechaufträge aus KAI, die keinen Sprecher vorgeben — "
                                          "der Chat hat unten seine eigene Stimmenwahl.")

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

    def modelle_fuellen(self, gewaehlt: str) -> str:
        """Modell-Auswahl füllen — das eigene Modell („KAI angepasst“) erst, wenn es trainiert ist; fehlt das gewählte → Grundmodell."""
        auswahl = modelle_verfuegbar()
        if gewaehlt not in auswahl:
            gewaehlt = VORGABE_MODELL
        self.cfg["modell"] = gewaehlt
        self.modell.blockSignals(True)
        self.modell.clear()
        for k, m in auswahl.items():
            self.modell.addItem(f"{m['name']} – {m['groesse']}", k)
        self.modell.setCurrentIndex(max(0, list(auswahl).index(gewaehlt) if gewaehlt in auswahl else 0))
        self.modell.blockSignals(False)
        return gewaehlt

    def modell_verwenden(self, key):
        """Aus dem Reiter „Training“: angepasstes Modell (key) bzw. Grundmodell (None) wählen und starten."""
        gewaehlt = self.modelle_fuellen(key or VORGABE_MODELL)
        speichern(self.cfg)
        self.anhalten()
        if self.cfg["verbindungen"]:
            self.starten()
        name = MODELLE.get(gewaehlt, {}).get("name", gewaehlt)
        self.tray.showMessage("KAI KI", f"Modell gewählt: {name}", QSystemTrayIcon.Information, 3000)

    def modell_gewechselt(self):
        self.cfg["modell"] = self.modell.currentData(); speichern(self.cfg)
        if self.ablaeufe:
            self.anhalten(); self.starten()

    def laeuft(self) -> bool:
        return any(a.is_alive() for a in self.ablaeufe)

    def starten(self):
        if not self.cfg["verbindungen"]:
            QMessageBox.information(self, "KAI KI", "Erst mit KAI koppeln."); return
        if self.laeuft():
            return
        self.engine = Engine(self.cfg.get("modell", VORGABE_MODELL), melden=self.bote.meldung.emit)
        self.ablaeufe = []
        for v in self.cfg["verbindungen"]:
            q = bezeichnung(v["kai_url"])
            a = Arbeiter(Kai(v["kai_url"], v["token"]), self.engine, melden=lambda t, q=q: self.bote.meldung.emit(f"{q}: {t}"),
                         erledigt=self.bote.erledigt.emit, status=lambda st, q=q: self.bote.status.emit(q, st),
                         sprecher=self.sprecher_holen(), hoerer=self.hoerer_holen(), quelle=q)
            self.ablaeufe.append(a); a.start()
        self.start_knopf.setEnabled(False); self.stopp_knopf.setEnabled(True)

    def anhalten(self):
        for a in self.ablaeufe:
            a.stoppen()
        self.ablaeufe = []
        if self.engine:
            self.engine.stoppen(); self.engine = None
        self.stati = {}
        self.status_setzen("", "aus"); self.start_knopf.setEnabled(True); self.stopp_knopf.setEnabled(False)

    def zeigen(self):
        self.show(); self.raise_(); self.activateWindow()

    def beenden(self):
        self.anhalten(); QApplication.quit()

    def closeEvent(self, ev):          # Fenster schließen = im Hintergrund weiterarbeiten
        ev.ignore(); self.hide()
        self.tray.showMessage("KAI KI", "Läuft im Hintergrund weiter (Symbol oben in der Menüleiste).", QSystemTrayIcon.Information, 3000)

    # ---------- Rückmeldungen ----------
    def meldung(self, text: str):
        self.letzte_meldung.setText(f"{datetime.now():%H:%M:%S}  {text}")

    def erledigt(self, e: dict):
        zeit = f"{datetime.now():%H:%M:%S}"
        if e.get("art") == "sprechen":
            text = f"{e['dauer_s']:.0f} s gerechnet, {e.get('ton_s', 0):.0f} s Ton" if e["ok"] else f"Fehler – {e.get('fehler', '')}"
            self.liste.insertItem(0, f"{zeit}  {e.get('quelle', '')} · Sprechen {e['id']}: {text}")
        elif e.get("art") == "hoeren":
            text = f"{e['dauer_s']:.0f} s, {e.get('zeichen', 0)} Zeichen erkannt" if e["ok"] else f"Fehler – {e.get('fehler', '')}"
            self.liste.insertItem(0, f"{zeit}  {e.get('quelle', '')} · Mikrofon {e['id']}: {text}")
        elif e.get("art") == "chat":
            text = (f"{e['dauer_s']:.0f} s, {e.get('tokens', 0)} Tokens" + (" (in KAI gestoppt)" if e.get("gestoppt") else "")) if e["ok"] else f"Fehler – {e.get('fehler', '')}"
            self.liste.insertItem(0, f"{zeit}  {e.get('quelle', '')} · Chat {e['id']}: {text}")
        else:
            self.liste.insertItem(0, f"{zeit}  {e.get('quelle', '')} · Auftrag {e['id']}: " + (f"{e['dauer_s']:.0f} s, {e.get('tokens', 0)} Tokens" if e["ok"] else f"Fehler – {e.get('fehler', '')}"))
        while self.liste.count() > 200:
            self.liste.takeItem(self.liste.count() - 1)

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
    app.aboutToQuit.connect(f.anhalten)    # Cmd+Q / Abmelden: das Rechenprogramm mit beenden (lief sonst weiter)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
