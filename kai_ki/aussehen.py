"""Aussehen der App (Peter 2026-12-02: „optisch schöner, ähnlich deiner [der Claude-App] … auch den Hell-/Dunkel-Modus, den liebe ich so“).
EINE Stelle für Farben, Schrift und Formen — die Farben sind die von KAI (client/src/styles/grundwerte.css), damit App und KAI
gleich aussehen. Drei Modi: hell, dunkel, „system“ (folgt macOS). Umschalten wirkt sofort auf alle Fenster: Farben hängen nicht
an einzelnen Widgets, sondern an Eigenschaften (`ton`, `primaer`, …), die das gemeinsame Stylesheet auswertet."""
from PySide6.QtCore import QByteArray, QEvent, QObject, QSize, Qt
from PySide6.QtGui import QColor, QGuiApplication, QIcon, QPainter, QPalette, QPixmap
from PySide6.QtWidgets import QAbstractScrollArea, QApplication, QProxyStyle, QStyle, QStyleFactory

# KAI-Farben (grundwerte.css): hell und dunkel
FARBEN = {
    "hell": {
        "bg": "#F3F1EA", "leiste": "#EBE8DE", "flaeche": "#FFFFFF", "flaeche2": "#EFECE3", "flaeche3": "#E4DFD1",
        "linie": "#DCD7C8", "linie_stark": "#C7C0AC", "text": "#17211F", "leise": "#57625A", "blass": "#8B948C",
        "primaer": "#1F6E5C", "primaer_hover": "#154E41", "primaer_text": "#FFFFFF", "primaer_weich": "#DCEBE4",
        "gruen": "#3F7A45", "rot": "#A8402A", "gelb": "#7A5512", "blau": "#2F6083",
        # weiche Töne für Plaketten und Rollen (KAI --tone-*-bg), Knopf der Schalter
        "gruen_weich": "#E1EEE0", "gelb_weich": "#F1E6D2", "rot_weich": "#F3DED7", "blau_weich": "#DCE7EE", "schalterknopf": "#FFFFFF",
    },
    "dunkel": {
        "bg": "#101613", "leiste": "#0C110F", "flaeche": "#161D1A", "flaeche2": "#212B26", "flaeche3": "#2A3530",
        "linie": "#2B342E", "linie_stark": "#3A453D", "text": "#ECE8DC", "leise": "#AFB7AC", "blass": "#71786F",
        "primaer": "#54BC9F", "primaer_hover": "#7ACDB4", "primaer_text": "#10241D", "primaer_weich": "#1D3B33",
        "gruen": "#7DBE84", "rot": "#E08A73", "gelb": "#D9AE5F", "blau": "#7FB1D6",
        "gruen_weich": "#20341F", "gelb_weich": "#3A2E17", "rot_weich": "#3A211B", "blau_weich": "#1C2E38", "schalterknopf": "#ECE8DC",
    },
}
MODI = ("hell", "system", "dunkel")

# Ältere Stellen setzten feste Farben — sie werden auf Töne abgebildet, damit sie in beiden Modi lesbar sind
TOENE = {"#2e7d5b": "gruen", "#b3412f": "rot", "#9a6b0f": "gelb", "#666": "leise", "#777": "leise", "#888": "leise",
         "#1f6e5c": "gruen", "gruen": "gruen", "rot": "rot", "gelb": "gelb", "leise": "leise", "blau": "blau"}

# Schlichte Strich-Symbole (24 × 24) — wie in der Claude-App, ohne Bilddateien
SYMBOLE = {
    "geraet": '<rect x="4" y="4" width="16" height="12" rx="2"/><path d="M8 20h8M12 16v4"/>',
    "chat": '<path d="M5 5h14a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2h-7l-4 3v-3H5a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2z"/>',
    "training": '<path d="M12 3l1.8 4.6L18.5 9l-4.7 1.4L12 15l-1.8-4.6L5.5 9l4.7-1.4z"/><path d="M18 15l.8 2 2 .8-2 .8-.8 2-.8-2-2-.8 2-.8z"/>',
    "aufraeumen": '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
    "sonne": '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M2 12h2M20 12h2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>',
    "mond": '<path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5z"/>',
    "system": '<rect x="3" y="4" width="18" height="13" rx="2"/><path d="M12 4v13"/><path d="M8 21h8"/>',
    "mikro": '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3"/>',
    "lautsprecher": '<path d="M4 9h4l5-4v14l-5-4H4z"/><path d="M16.5 8.5a5 5 0 0 1 0 7M19 6a8.5 8.5 0 0 1 0 12"/>',
    "neu": '<path d="M12 5v14M5 12h14"/>',
    "suche": '<circle cx="11" cy="11" r="6"/><path d="M20 20l-4.5-4.5"/>',
    "extern": '<path d="M14 4h6v6M20 4l-9 9"/><path d="M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"/>',
    "datei": '<path d="M6 3h8l4 4v14H6z"/><path d="M14 3v4h4"/>',
    "aktivitaet": '<path d="M3 12h4l3-7 4 14 3-7h4"/>',
    "mail": '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M3 7l9 6 9-6"/>',
    "haken": '<path d="M5 12l5 5L20 7"/>',
    "stift": '<path d="M4 20h4L19 9l-4-4L4 16z"/>',
    "erledigt": '<circle cx="12" cy="12" r="9"/><path d="M8 12l3 3 5-6"/>',
    "einstellungen": '<circle cx="12" cy="12" r="3"/><path d="M12 2.5v3M12 18.5v3M2.5 12h3M18.5 12h3M5.3 5.3l2.1 2.1M16.6 16.6l2.1 2.1M5.3 18.7l2.1-2.1M16.6 7.4l2.1-2.1"/>',
}

_aktuell = {"modus": "system", "name": "hell"}


def system_dunkel() -> bool:
    """Ist macOS gerade dunkel? (Qt 6.5+: styleHints().colorScheme())"""
    try:
        return QGuiApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark
    except Exception:  # noqa: BLE001 — ältere Qt-Fassung: hell
        return False


def name_fuer(modus: str) -> str:
    """'hell' | 'dunkel' — „system“ wird nach macOS aufgelöst."""
    if modus == "dunkel":
        return "dunkel"
    if modus == "hell":
        return "hell"
    return "dunkel" if system_dunkel() else "hell"


def farbe(name: str) -> str:
    return FARBEN[_aktuell["name"]].get(name, name)


def symbol(name: str, farbe_name: str = "leise", groesse: int = 18) -> QIcon:
    """Strich-Symbol in der Farbe des aktuellen Modus (QtSvg; fehlt es, ein leeres Symbol)."""
    try:
        from PySide6.QtSvg import QSvgRenderer
    except ImportError:
        return QIcon()
    f = farbe(farbe_name)
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{f}" stroke-width="1.7" '
           f'stroke-linecap="round" stroke-linejoin="round">{SYMBOLE[name]}</svg>')
    r = QSvgRenderer(QByteArray(svg.encode()))
    pm = QPixmap(QSize(groesse * 2, groesse * 2)); pm.fill(Qt.transparent)
    p = QPainter(pm); r.render(p); p.end()
    pm.setDevicePixelRatio(2)
    return QIcon(pm)


def ton(widget, farbe_oder_ton: str) -> None:
    """Textfarbe über einen Ton (gruen, rot, gelb, leise, blau) — folgt dem Modus. Statt setStyleSheet("color:…")."""
    t = TOENE.get(str(farbe_oder_ton).lower(), "leise")
    widget.setStyleSheet("")
    widget.setProperty("ton", t)
    widget.style().unpolish(widget); widget.style().polish(widget)


def primaer(knopf) -> None:
    """Hauptknopf einer Seite (grün gefüllt)."""
    knopf.setProperty("primaer", True)
    knopf.style().unpolish(knopf); knopf.style().polish(knopf)


def pfeil_datei(n: str) -> str:
    """Pfeil der Auswahlfelder als kleine SVG-Datei je Modus (QSS kann Bilder nur aus Dateien laden). Peter 2026-12-02: „es sollte
    Dropdown sein, dass man sieht, dass man etwas auswählen kann“ — ohne Bild zeigte Fusion mit eigenem Stil keinen Pfeil."""
    import tempfile
    from pathlib import Path
    f = Path(tempfile.gettempdir()) / f"kai-ki-pfeil-{n}.svg"
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 12 12"><path d="M2.5 4.5 6 8l3.5-3.5" fill="none" '
           f'stroke="{FARBEN[n]["leise"]}" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg>')
    try:
        if not f.exists() or f.read_text() != svg:
            f.write_text(svg)
    except OSError:
        return ""
    return f.as_posix()


def stylesheet(n: str) -> str:
    c = FARBEN[n]
    pfeil = pfeil_datei(n)
    return f"""
    QWidget {{ color: {c['text']}; font-size: 13px; }}
    QMainWindow, QWidget#inhalt, QScrollArea, QScrollArea > QWidget > QWidget#seite {{ background: {c['bg']}; }}
    QWidget#seite {{ background: {c['bg']}; }}
    QScrollArea {{ border: none; }}
    QWidget#seitenleiste {{ background: {c['leiste']}; border-right: 1px solid {c['linie']}; }}
    QLabel#marke {{ font-size: 17px; font-weight: 700; color: {c['text']}; }}
    QLabel#marke_klein {{ color: {c['blass']}; font-size: 11px; }}
    QListWidget#nav {{ background: transparent; border: none; outline: none; font-size: 14px; }}
    QListWidget#nav::item {{ padding: 7px 10px; margin: 1px 8px; border-radius: 8px; color: {c['text']}; }}
    QListWidget#nav::item:hover:!selected {{ background: {c['flaeche2']}; }}
    QListWidget#nav::item:selected {{ background: {c['flaeche3']}; color: {c['text']}; font-weight: 600; }}
    QLabel#seitentitel {{ font-size: 22px; font-weight: 700; }}
    QLabel#leistenkopf {{ font-size: 12px; font-weight: 600; letter-spacing: 0.3px; }}
    QLineEdit#leistensuche {{ margin: 0 8px; padding: 4px 6px; border-radius: 8px; background: {c['flaeche']}; font-size: 13px; }}
    QListWidget#gespraeche {{ background: transparent; border: none; outline: none; font-size: 13px; }}
    QListWidget#gespraeche::item {{ padding: 5px 34px 5px 10px; margin: 0 8px; border-radius: 8px; color: {c['text']}; }}
    QToolButton#chatmehr {{ border: none; border-radius: 6px; padding: 0 6px; background: transparent; color: {c['leise']}; font-size: 15px; }}
    QToolButton#chatmehr:hover {{ background: {c['flaeche3']}; color: {c['text']}; }}
    QPushButton#chatneu {{ padding: 3px 10px; margin-right: 8px; border-radius: 7px; font-size: 12px; font-weight: 600; }}
    QListWidget#gespraeche::item:hover:!selected {{ background: {c['flaeche2']}; }}
    QListWidget#gespraeche::item:selected {{ background: {c['flaeche3']}; color: {c['text']}; }}
    QLabel#chattitel {{ font-size: 16px; font-weight: 700; }}
    QLabel#kennzahl {{ font-size: 20px; font-weight: 700; }}
    QLabel#gruppenkopf {{ font-weight: 700; color: {c['leise']}; padding-top: 2px; }}
    QFrame#kachel {{ background: {c['flaeche']}; border: 1px solid {c['linie']}; border-radius: 12px; }}
    QFrame#trenner {{ background: {c['linie']}; border: none; }}
    QToolButton#leistenknopf {{ border: none; border-radius: 6px; padding: 3px; background: transparent; margin-right: 8px; }}
    QToolButton#leistenknopf:hover {{ background: {c['flaeche2']}; }}
    QToolButton#kaiknopf {{ border: 1px solid {c['linie_stark']}; border-radius: 8px; padding: 4px 10px; color: {c['primaer']}; background: transparent; }}
    QToolButton#kaiknopf:hover {{ background: {c['flaeche2']}; }}
    QLabel#untertitel {{ color: {c['leise']}; font-size: 13px; }}
    QLabel#leer_titel {{ font-size: 26px; font-weight: 600; color: {c['text']}; }}
    QGroupBox {{ background: {c['flaeche']}; border: 1px solid {c['linie']}; border-radius: 12px; margin-top: 24px;
                 padding: 4px 6px 4px 6px; font-weight: 600; }}
    QGroupBox::title {{ subcontrol-origin: margin; subcontrol-position: top left; left: 2px; top: 2px; padding: 0 2px;
                        color: {c['text']}; font-size: 14px; font-weight: 600; }}
    QGroupBox QLabel, QGroupBox QCheckBox, QGroupBox QRadioButton {{ font-weight: 400; }}
    QPushButton {{ background: {c['flaeche']}; border: 1px solid {c['linie_stark']}; border-radius: 8px; padding: 6px 14px;
                   color: {c['text']}; font-weight: 500; }}
    QPushButton:hover {{ background: {c['flaeche2']}; }}
    QPushButton:pressed {{ background: {c['flaeche3']}; }}
    QPushButton:disabled {{ color: {c['blass']}; border-color: {c['linie']}; background: {c['flaeche']}; }}
    QPushButton[primaer="true"] {{ background: {c['primaer']}; color: {c['primaer_text']}; border: 1px solid {c['primaer']}; }}
    QPushButton[primaer="true"]:hover {{ background: {c['primaer_hover']}; border-color: {c['primaer_hover']}; }}
    QPushButton[primaer="true"]:disabled {{ background: {c['primaer_weich']}; border-color: {c['primaer_weich']}; color: {c['blass']}; }}
    QPushButton:checked {{ background: {c['flaeche3']}; border: 1px solid {c['primaer']}; color: {c['text']}; }}
    QPushButton:flat {{ border: none; background: transparent; }}
    QLineEdit, QComboBox {{ background: {c['flaeche']}; border: 1px solid {c['linie_stark']};
                   border-radius: 8px; padding: 5px 9px; color: {c['text']}; selection-background-color: {c['primaer_weich']};
                   selection-color: {c['text']}; }}
    QLineEdit:focus, QComboBox:focus, QPlainTextEdit:focus {{ border: 1px solid {c['primaer']}; }}
    QComboBox {{ padding-right: 26px; }}
    QComboBox::drop-down {{ border: none; width: 24px; subcontrol-origin: padding; subcontrol-position: center right; }}
    QComboBox::down-arrow {{ image: url("{pfeil}"); width: 12px; height: 12px; }}
    QComboBox:disabled {{ color: {c['blass']}; }}
    QComboBox QAbstractItemView {{ background: {c['flaeche']}; border: 1px solid {c['linie']}; selection-background-color: {c['flaeche3']};
                   selection-color: {c['text']}; outline: none; }}
    QListWidget, QTreeWidget, QTableWidget, QTableView, QTreeView, QListView, QPlainTextEdit, QTextEdit {{ background: {c['flaeche']};
                   border: 1px solid {c['linie']}; border-radius: 8px; color: {c['text']}; alternate-background-color: {c['flaeche2']};
                   selection-background-color: {c['primaer_weich']}; selection-color: {c['text']}; }}
    QTextBrowser {{ background: {c['flaeche']}; border: 1px solid {c['linie']}; border-radius: 10px; color: {c['text']}; }}
    QTextBrowser#chatverlauf {{ background: {c['bg']}; border: none; }}
    QHeaderView::section {{ background: {c['flaeche2']}; color: {c['leise']}; border: none; border-bottom: 1px solid {c['linie']};
                   padding: 5px 8px; font-weight: 600; }}
    QTableCornerButton::section {{ background: {c['flaeche2']}; border: none; }}
    QTableWidget#aktivitaet::item {{ padding: 0 8px; }}
    QProgressBar {{ background: {c['flaeche2']}; border: none; border-radius: 5px; height: 10px; text-align: center; color: {c['leise']}; }}
    QProgressBar::chunk {{ background: {c['primaer']}; border-radius: 5px; }}
    QProgressBar[ton="gelb"]::chunk {{ background: {c['gelb']}; }}
    QProgressBar[ton="rot"]::chunk {{ background: {c['rot']}; }}
    QProgressBar[ton="gruen"]::chunk {{ background: {c['primaer']}; }}
    QTabWidget::pane {{ border: 1px solid {c['linie']}; border-radius: 10px; background: {c['flaeche']}; top: -1px; }}
    QTabBar::tab {{ background: transparent; color: {c['leise']}; padding: 6px 14px; border: none; border-bottom: 2px solid transparent; }}
    QTabBar::tab:selected {{ color: {c['text']}; border-bottom: 2px solid {c['primaer']}; font-weight: 600; }}
    QSplitter::handle {{ background: {c['linie']}; }}
    QToolTip {{ background: {c['flaeche']}; color: {c['text']}; border: 1px solid {c['linie']}; padding: 4px 6px; }}
    QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
    QScrollBar::handle:vertical {{ background: {c['linie_stark']}; border-radius: 4px; min-height: 28px; }}
    QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
    QScrollBar::handle:horizontal {{ background: {c['linie_stark']}; border-radius: 4px; min-width: 28px; }}
    QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ background: none; border: none; width: 0; height: 0; }}
    QLabel[ton="leise"], QPushButton[ton="leise"] {{ color: {c['leise']}; }}
    QLabel[ton="gruen"] {{ color: {c['gruen']}; }}
    QLabel[ton="rot"] {{ color: {c['rot']}; }}
    QLabel[ton="gelb"] {{ color: {c['gelb']}; }}
    QLabel[ton="blau"] {{ color: {c['blau']}; }}
    QWidget#modusleiste {{ background: {c['flaeche2']}; border: 1px solid {c['linie']}; border-radius: 15px; }}
    QToolButton[modus] {{ border: none; border-radius: 12px; padding: 3px; background: transparent; }}
    QToolButton[modus]:hover {{ background: {c['flaeche3']}; }}
    QToolButton[modus][an="true"] {{ background: {c['flaeche']}; border: 1px solid {c['linie']}; }}
    QLabel#statuspunkt {{ font-size: 15px; }}
    /* ---- Aufräumen (0.1.34, Klick-Dummy 05.12.2026): Quelle, Schritte, Karten, Rollen, Kacheln, Gruppen, Leiste unten ---- */
    QLabel#auf_untertitel {{ color: {c['leise']}; font-size: 13px; }}
    QFrame#quellleiste {{ background: {c['flaeche2']}; border: 1px solid {c['linie']}; border-radius: 10px; }}
    QFrame#quellleiste QPushButton {{ border: none; border-radius: 8px; padding: 6px 16px; background: transparent; color: {c['leise']};
                   font-weight: 600; }}
    QFrame#quellleiste QPushButton:hover {{ background: {c['flaeche3']}; }}
    QFrame#quellleiste QPushButton:checked {{ background: {c['flaeche']}; color: {c['text']}; border: none; }}
    QFrame#schritt {{ background: {c['flaeche']}; border: 1px solid {c['linie_stark']}; border-radius: 15px; }}
    QFrame#schritt:hover {{ background: {c['flaeche2']}; }}
    QFrame#schritt[zustand="an"] {{ border: 1px solid {c['primaer']}; }}
    QLabel#schrittnr {{ background: {c['flaeche2']}; color: {c['leise']}; border-radius: 11px; font-size: 12px; font-weight: 600; }}
    QLabel#schrittnr[zustand="an"] {{ background: {c['primaer']}; color: {c['primaer_text']}; }}
    QLabel#schrittnr[zustand="fertig"] {{ background: {c['primaer_weich']}; color: {c['primaer']}; }}
    QLabel#schritttext {{ color: {c['leise']}; font-weight: 600; }}
    QLabel#schritttext[zustand="an"] {{ color: {c['text']}; }}
    QLabel#schrittpfeil {{ color: {c['blass']}; }}
    QFrame#karte {{ background: {c['flaeche']}; border: 1px solid {c['linie']}; border-radius: 12px; }}
    QLabel#kartentitel {{ font-size: 14px; font-weight: 700; }}
    QLabel#klein {{ color: {c['leise']}; font-size: 12px; }}
    QLabel#pfad {{ background: {c['flaeche2']}; border-radius: 7px; padding: 5px 10px; }}
    QLabel#zusammen {{ background: {c['primaer_weich']}; border-radius: 10px; padding: 10px 14px; font-weight: 500; }}
    QFrame#sicher {{ background: {c['flaeche2']}; border-radius: 9px; }}
    QFrame#sicher QLabel {{ color: {c['leise']}; font-size: 12px; }}
    QPushButton[link="true"] {{ border: none; background: transparent; color: {c['primaer']}; font-weight: 600; padding: 2px 0; }}
    QPushButton[link="true"]:hover {{ background: transparent; text-decoration: underline; }}
    QPushButton[link="true"]:disabled {{ color: {c['blass']}; background: transparent; }}
    QPushButton[gross="true"] {{ padding: 9px 20px; font-size: 14px; font-weight: 600; }}
    QTreeWidget#rollenbaum {{ border: none; background: transparent; }}
    QTreeWidget#rollenbaum::item {{ border-bottom: 1px solid {c['flaeche2']}; padding: 2px 0; }}
    QTreeWidget#rollenbaum::item:selected, QTreeWidget#rollenbaum::item:hover {{ background: transparent; color: {c['text']}; }}
    QTreeWidget#rollenbaum QHeaderView::section {{ background: transparent; color: {c['leise']}; font-size: 11px; font-weight: 600;
                   border: none; border-bottom: 1px solid {c['linie']}; padding: 6px 8px; }}
    QFrame#wahl {{ background: {c['flaeche']}; border: 1px solid {c['linie_stark']}; border-radius: 8px; }}
    QFrame#wahl QPushButton {{ border: none; border-right: 1px solid {c['linie']}; border-radius: 0; background: transparent;
                   color: {c['leise']}; font-size: 12px; font-weight: 600; padding: 5px 10px; }}
    QFrame#wahl QPushButton[pos="erst"] {{ border-top-left-radius: 7px; border-bottom-left-radius: 7px; }}
    QFrame#wahl QPushButton[pos="letzt"] {{ border-right: none; border-top-right-radius: 7px; border-bottom-right-radius: 7px; }}
    QFrame#wahl QPushButton:hover {{ background: {c['flaeche2']}; }}
    QFrame#wahl QPushButton[wahl="auf"]:checked {{ background: {c['primaer']}; color: {c['primaer_text']}; }}
    QFrame#wahl QPushButton[wahl="ablage"]:checked {{ background: {c['blau_weich']}; color: {c['blau']}; }}
    QFrame#wahl QPushButton[wahl="nie"]:checked {{ background: {c['flaeche3']}; color: {c['text']}; }}
    QFrame#wahl QPushButton:disabled {{ color: {c['blass']}; }}
    QFrame#filterkachel, QFrame#anbieterkachel {{ background: {c['flaeche']}; border: 1px solid {c['linie']}; border-radius: 12px; }}
    QFrame#anbieterkachel {{ border: 1px solid {c['linie_stark']}; border-radius: 10px; }}
    QFrame#filterkachel:hover, QFrame#anbieterkachel:hover {{ background: {c['flaeche2']}; }}
    QFrame#filterkachel[an="true"], QFrame#anbieterkachel[an="true"] {{ border: 2px solid {c['primaer']}; }}
    QLabel#kachelzahl {{ font-size: 20px; font-weight: 700; }}
    QLabel#anbietername {{ font-weight: 600; }}
    QFrame#gruppe {{ background: {c['flaeche']}; border: 1px solid {c['linie']}; border-radius: 12px; }}
    QFrame#gruppenkopf {{ background: {c['flaeche2']}; border: none; border-top-left-radius: 11px; border-top-right-radius: 11px; }}
    QLabel#gruppentitel {{ font-size: 14px; font-weight: 700; }}
    QFrame#vzeile {{ background: transparent; border: none; border-top: 1px solid {c['flaeche2']}; }}
    QFrame#vzeile:hover {{ background: {c['bg']}; }}
    QLabel#betreff, QCheckBox#neuername {{ font-weight: 600; }}
    QLabel#plakette {{ border-radius: 7px; padding: 1px 8px; font-size: 11px; font-weight: 700; }}
    QLabel#plakette[art="neu"] {{ background: {c['blau_weich']}; color: {c['blau']}; }}
    QLabel#plakette[art="gelb"] {{ background: {c['gelb_weich']}; color: {c['gelb']}; }}
    QLabel#plakette[art="rot"] {{ background: {c['rot_weich']}; color: {c['rot']}; }}
    QLabel#plakette[art="gruen"] {{ background: {c['primaer_weich']}; color: {c['primaer']}; }}
    QToolButton#stift {{ border: none; border-radius: 6px; padding: 3px; background: transparent; }}
    QToolButton#stift:hover {{ background: {c['flaeche2']}; }}
    QFrame#unten {{ background: {c['bg']}; border: none; border-top: 1px solid {c['linie']}; }}
    QFrame#ergebnis {{ background: {c['primaer_weich']}; border: none; border-radius: 12px; }}
    QLabel#ergebnistitel {{ font-size: 15px; font-weight: 700; }}
    QLabel#nummer {{ background: {c['primaer_weich']}; color: {c['primaer']}; border-radius: 11px; font-size: 12px; font-weight: 700; }}
    QLabel#avatar {{ background: {c['blau_weich']}; color: {c['blau']}; border-radius: 18px; font-weight: 700; }}
    QPushButton[chip="true"] {{ border: 1px solid {c['linie_stark']}; border-radius: 11px; padding: 4px 12px; background: {c['flaeche']};
                   font-size: 12px; font-weight: 500; color: {c['text']}; }}
    QPushButton[chip="true"]:hover {{ background: {c['flaeche2']}; }}
    QPushButton[chip="true"]:checked {{ background: {c['primaer']}; border: 1px solid {c['primaer']}; color: {c['primaer_text']}; }}
    QLabel#chip {{ border: 1px solid {c['linie_stark']}; border-radius: 11px; padding: 4px 12px; background: {c['flaeche']}; font-size: 12px; }}
    """


def palette(n: str) -> QPalette:
    c = FARBEN[n]
    p = QPalette()
    for rolle, wert in ((QPalette.Window, c["bg"]), (QPalette.WindowText, c["text"]), (QPalette.Base, c["flaeche"]),
                        (QPalette.AlternateBase, c["flaeche2"]), (QPalette.Text, c["text"]), (QPalette.Button, c["flaeche"]),
                        (QPalette.ButtonText, c["text"]), (QPalette.Highlight, c["primaer"]), (QPalette.HighlightedText, c["primaer_text"]),
                        (QPalette.PlaceholderText, c["blass"]), (QPalette.ToolTipBase, c["flaeche"]), (QPalette.ToolTipText, c["text"]),
                        (QPalette.Mid, c["linie_stark"]), (QPalette.Midlight, c["flaeche2"]), (QPalette.Light, c["flaeche"]),
                        (QPalette.Dark, c["linie_stark"]), (QPalette.Link, c["primaer"]), (QPalette.BrightText, c["rot"])):
        p.setColor(rolle, QColor(wert))
    p.setColor(QPalette.Disabled, QPalette.Text, QColor(c["blass"]))
    p.setColor(QPalette.Disabled, QPalette.ButtonText, QColor(c["blass"]))
    p.setColor(QPalette.Disabled, QPalette.WindowText, QColor(c["blass"]))
    return p


class KaiStil(QProxyStyle):
    """Fusion (gleiche Optik auf jedem Mac) — und Auswahlfelder ändern sich NICHT beim Wischen (Peter 2026-12-02: „nicht einfach
    rüberwischen und keiner weiß es“ — ein Wischen über „Modell“ hatte das KAI-Modell umgestellt). Das Wischen geht an die Seite weiter
    und scrollt sie. Ersetzt in 0.1.34 den app-weiten Ereignisfilter: der lief für JEDES Ereignis durch Python, bremste und stürzte ab,
    wenn ein Qt-Objekt gerade in einem anderen Faden zerstört wurde (Fenstertests: Segmentation fault)."""

    def __init__(self):
        super().__init__(QStyleFactory.create("Fusion"))
        self.setObjectName("fusion")

    def styleHint(self, hint, option=None, widget=None, returnData=None):
        if hint == QStyle.StyleHint.SH_ComboBox_AllowWheelScrolling:
            return 0
        return super().styleHint(hint, option, widget, returnData)


class _KeinWischen(QObject):
    """Zahlenfelder (QSpinBox): Wischen ändert den Wert nicht, sondern scrollt die Seite. Nur an den Feldern selbst eingehängt."""

    def eventFilter(self, obj, ev):
        if ev.type() != QEvent.Type.Wheel:
            return False
        w = obj.parentWidget()
        while w is not None and not isinstance(w, QAbstractScrollArea):
            w = w.parentWidget()
        if w is not None:
            QApplication.sendEvent(w.verticalScrollBar(), ev)
        return True


_wischfilter: list = []
_stil: list = []


def kein_wischen(*felder) -> None:
    """Wischen über diese Zahlenfelder scrollt die Seite statt den Wert zu ändern (Auswahlfelder erledigt KaiStil)."""
    if not _wischfilter:
        _wischfilter.append(_KeinWischen(QApplication.instance()))
    for f in felder:
        f.installEventFilter(_wischfilter[0])


def anwenden(app, modus: str) -> str:
    """Modus setzen (hell | dunkel | system) — Fusion-Stil, KAI-Farben, gemeinsames Stylesheet. Gibt 'hell'/'dunkel' zurück."""
    modus = modus if modus in MODI else "system"
    try:                                          # erst die eigene Vorgabe lösen, sonst liest „system“ nur sich selbst
        app.styleHints().unsetColorScheme()
    except Exception:  # noqa: BLE001 — Qt < 6.8
        pass
    n = name_fuer(modus)
    _aktuell.update(modus=modus, name=n)
    if not _stil:                                 # einmal je App (mit Stylesheet meldet app.style() einen Hüllstil, nicht KaiStil)
        _stil.append(KaiStil())                   # Verweis behalten — sonst räumt Python das Stil-Objekt weg
        app.setStyle(_stil[0])                    # Fusion: gleiche Optik auf jedem Mac, folgt der Palette vollständig; kein Wischen
    if modus != "system":
        try:                                      # Qt 6.8: auch die Systemteile (Menüs, Dialoge) passend
            app.styleHints().setColorScheme(Qt.ColorScheme.Dark if n == "dunkel" else Qt.ColorScheme.Light)
        except Exception:  # noqa: BLE001
            pass
    app.setPalette(palette(n))
    app.setStyleSheet(stylesheet(n))
    return n


def aktuell() -> dict:
    return dict(_aktuell)
