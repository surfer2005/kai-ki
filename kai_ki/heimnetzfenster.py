"""Einstellungen → Reiter „Heimnetz“ (ab 0.1.35, Klick-Dummy „KAI KI“ Version 8; davor ein Block mitten in den Einstellungen): Schalter
mit Stand, Adresse im Heimnetz (Bonjour-Name und IP), Anschluss, woher die Antworten kommen (das Antwortmodell des Chats — Jan.ai ist
entfallen), Anmeldung (Benutzer mit Kennwort · ohne Kennwort) mit dem EINEN Benutzer, wie viele Fragen gleichzeitig gehen, Vorlesen an/aus
und der Schalter „HTTPS einschalten“ (mit QR-Code für iPhone/iPad). Änderungen gelten sofort. Dazu die kleinen Bausteine Schalter und
Plakette, die auch die übrigen Reiter benutzen.
Farben nur über aussehen.py (Töne, Eigenschaften, farbe()) — hell und dunkel."""
from PySide6.QtCore import QPoint, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (QAbstractButton, QButtonGroup, QDialog, QDialogButtonBox, QFormLayout, QFrame, QGridLayout,
                               QGroupBox, QHBoxLayout, QLabel, QLayout, QLineEdit, QMessageBox, QPushButton, QSizePolicy, QSpinBox,
                               QVBoxLayout, QWidget)

from . import heimnetz
from .aussehen import FARBEN, aktuell, farbe, kein_wischen, primaer, ton
from .heimnetz_qr import QrFehler, qr_matrix


class Schalter(QAbstractButton):
    """Ein/Aus-Schalter wie im Dummy (38 × 22): grün = an. Gezeichnet mit den Farben des aktuellen Modus."""

    def __init__(self, text_fuer_vorlese: str = "", parent=None):
        super().__init__(parent)
        self.setCheckable(True); self.setCursor(Qt.PointingHandCursor); self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleName(text_fuer_vorlese); self.setToolTip(text_fuer_vorlese)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)

    def sizeHint(self) -> QSize:
        return QSize(40, 24)

    def minimumSizeHint(self) -> QSize:
        return QSize(40, 24)

    def paintEvent(self, _e):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(1, 1, 38, 22)
        an = self.isChecked()
        bahn = QColor(farbe("primaer") if an else farbe("linie_stark"))
        if not self.isEnabled():
            bahn.setAlphaF(0.45)
        p.setPen(Qt.NoPen); p.setBrush(bahn); p.drawRoundedRect(r, 11, 11)
        f = FARBEN[aktuell()["name"]]
        knopf = QColor(f.get("schalterknopf") or (f["flaeche"] if aktuell()["name"] == "hell" else f["text"]))
        p.setBrush(knopf)
        p.drawEllipse(QRectF(r.x() + (19 if an else 3), r.y() + 3, 16, 16))
        if self.hasFocus():
            p.setPen(QColor(farbe("primaer"))); p.setBrush(Qt.NoBrush); p.drawRoundedRect(r.adjusted(-1, -1, 1, 1), 12, 12)
        p.end()


class Fluss(QLayout):
    """Elemente nebeneinander; was nicht mehr in die Zeile passt, rückt in die nächste (wie das „Flow Layout“-Beispiel von Qt). Für die
    Adresse im Heimnetz: Bonjour-Name „oder“ IP in einer Zeile, bei einem langen Rechnernamen bzw. schmalem Fenster die IP darunter."""

    def __init__(self, eltern=None, abstand: int = 6):
        super().__init__(eltern)
        self._teile = []; self.abstand = abstand; self.setContentsMargins(0, 0, 0, 0)

    def addItem(self, item) -> None:
        self._teile.append(item)

    def count(self) -> int:
        return len(self._teile)

    def itemAt(self, i):
        return self._teile[i] if 0 <= i < len(self._teile) else None

    def takeAt(self, i):
        return self._teile.pop(i) if 0 <= i < len(self._teile) else None

    def expandingDirections(self):
        return Qt.Orientation(0)

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, breite: int) -> int:
        return self._ordnen(QRect(0, 0, breite, 0), nur_rechnen=True)

    def setGeometry(self, r) -> None:
        super().setGeometry(r)
        self._ordnen(r, nur_rechnen=False)

    def sizeHint(self) -> QSize:
        sichtbar = [t for t in self._teile if not t.isEmpty()]
        if not sichtbar:
            return QSize(0, 0)
        return QSize(sum(t.sizeHint().width() for t in sichtbar) + self.abstand * (len(sichtbar) - 1),
                     max(t.sizeHint().height() for t in sichtbar))

    def minimumSize(self) -> QSize:
        s = QSize(0, 0)
        for t in self._teile:
            if not t.isEmpty():
                s = s.expandedTo(t.minimumSize())
        return s

    def _ordnen(self, r, nur_rechnen: bool) -> int:
        x, y, zeile = r.x(), r.y(), 0
        for t in self._teile:
            if t.isEmpty():                                   # ausgeblendet (z. B. keine IP)
                continue
            hint = t.sizeHint(); b = min(hint.width(), max(r.width(), t.minimumSize().width()))
            if x > r.x() and x + b > r.x() + r.width():
                x = r.x(); y += zeile + self.abstand; zeile = 0
            if not nur_rechnen:
                t.setGeometry(QRect(QPoint(x, y), QSize(b, hint.height())))
            x += b + self.abstand; zeile = max(zeile, hint.height())
        return y + zeile - r.y()


class AdressFeld(QLineEdit):
    """Adresse im Heimnetz (nur lesen): so breit wie die Adresse, solange die Seite Platz hat — sonst schmaler, der Text lässt sich im
    Feld verschieben und steht ganz im Hinweis (0.1.35: lange Rechnernamen, z. B. 67 Zeichen auf dem GitHub-Mac, machten die ganze
    Einstellungsseite breiter als das Fenster)."""

    def sizeHint(self) -> QSize:
        return QSize(self.fontMetrics().horizontalAdvance(self.text()) + 40, super().sizeHint().height())

    def minimumSizeHint(self) -> QSize:
        return QSize(min(180, self.sizeHint().width()), super().minimumSizeHint().height())


def ton_normal(w) -> None:
    """Ton zurücknehmen (normale Schriftfarbe)."""
    w.setProperty("ton", None); w.style().unpolish(w); w.style().polish(w)


def plakette(label: QLabel, text: str, t: str) -> None:
    """Kurzer Zustand („geladen · bereit“) als Plakette in einem Ton (gruen, gelb, rot, blau, leise) — Aussehen aus aussehen.py
    (QLabel#plakette[art=…], wie im Aufräumen); dazu der Ton der Schrift, falls die Plakette dort einmal fehlt."""
    label.setText(text)
    label.setObjectName("plakette")
    label.setProperty("art", {"blau": "neu"}.get(t, t))
    ton(label, t)


class QrBild(QWidget):
    """QR-Code (dunkel auf hell — auch im dunklen Modus, damit jede Kamera ihn liest)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.matrix: list[list[bool]] = []
        self.setFixedSize(156, 156)

    def setzen(self, text: str) -> bool:
        try:
            self.matrix = qr_matrix(text)
        except QrFehler:
            self.matrix = []
        self.update()
        return bool(self.matrix)

    def paintEvent(self, _e):
        if not self.matrix:
            return
        p = QPainter(self)
        n = len(self.matrix) + 8
        s = min(self.width(), self.height()) / n
        p.fillRect(self.rect(), QColor(FARBEN["hell"]["flaeche"]))
        dunkel = QColor(FARBEN["hell"]["text"])
        for y, zeile in enumerate(self.matrix):
            for x, d in enumerate(zeile):
                if d:
                    p.fillRect(QRectF((x + 4) * s, (y + 4) * s, s + 0.3, s + 0.3), dunkel)
        p.end()


class KennwortDialog(QDialog):
    """Benutzer festlegen bzw. ändern: Name + Kennwort (zweimal). Optional ein Knopf zum Entfernen (z. Z. nicht benutzt)."""
    entfernen = Signal()

    def __init__(self, eltern, titel: str, mit_name: bool, entfernen_text: str = ""):
        super().__init__(eltern)
        self.setWindowTitle(titel); self.setMinimumWidth(380)
        lay = QVBoxLayout(self)
        f = QFormLayout(); f.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        self.name = QLineEdit(); self.name.setPlaceholderText("Benutzername")
        self.kennwort = QLineEdit(); self.kennwort.setEchoMode(QLineEdit.Password)
        self.wieder = QLineEdit(); self.wieder.setEchoMode(QLineEdit.Password)
        if mit_name:
            f.addRow("Benutzer", self.name)
        f.addRow("Kennwort", self.kennwort); f.addRow("Noch einmal", self.wieder)
        lay.addLayout(f)
        self.meldung = QLabel(f"Mindestens {heimnetz.KENNWORT_MIN} Zeichen."); self.meldung.setWordWrap(True); ton(self.meldung, "leise")
        lay.addWidget(self.meldung)
        knoepfe = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        knoepfe.button(QDialogButtonBox.Ok).setText("Speichern"); knoepfe.button(QDialogButtonBox.Cancel).setText("Abbrechen")
        primaer(knoepfe.button(QDialogButtonBox.Ok))
        if entfernen_text:
            weg = knoepfe.addButton(entfernen_text, QDialogButtonBox.DestructiveRole); ton(weg, "rot")
            weg.clicked.connect(lambda: (self.entfernen.emit(), self.reject()))
        knoepfe.accepted.connect(self.pruefen); knoepfe.rejected.connect(self.reject)
        lay.addWidget(knoepfe)
        self.mit_name = mit_name

    def pruefen(self):
        if self.mit_name and not self.name.text().strip():
            ton(self.meldung, "rot"); self.meldung.setText("Bitte einen Benutzernamen eintragen."); return
        if len(self.kennwort.text()) < heimnetz.KENNWORT_MIN:
            ton(self.meldung, "rot"); self.meldung.setText(f"Kennwort: mindestens {heimnetz.KENNWORT_MIN} Zeichen."); return
        if self.kennwort.text() != self.wieder.text():
            ton(self.meldung, "rot"); self.meldung.setText("Die beiden Kennwörter sind nicht gleich."); return
        self.accept()


def _knopf_gruppe(texte: dict, gewaehlt: str, beim_klick) -> tuple[QWidget, dict]:
    """Nebeneinanderliegende Knöpfe wie die Umschalter im Dummy (eine Wahl, gedrückt = gewählt)."""
    aussen = QWidget(); ah = QHBoxLayout(aussen); ah.setContentsMargins(0, 0, 0, 0)
    w = QFrame(); w.setObjectName("quellleiste")                      # Umschalter wie „Quelle“ im Aufräumen (aussehen.py)
    h = QHBoxLayout(w); h.setContentsMargins(3, 3, 3, 3); h.setSpacing(3)
    g = QButtonGroup(w); g.setExclusive(True)
    knoepfe = {}
    for schluessel, text in texte.items():
        b = QPushButton(text); b.setCheckable(True); b.setChecked(schluessel == gewaehlt); b.setCursor(Qt.PointingHandCursor)
        b.clicked.connect(lambda _=False, s=schluessel: beim_klick(s))
        g.addButton(b); h.addWidget(b); knoepfe[schluessel] = b
    ah.addWidget(w); ah.addStretch()
    aussen._gruppe = g
    return aussen, knoepfe


class HeimnetzGruppe(QGroupBox):
    """Die Gruppe „Chat im Heimnetz“ (Einstellungen → Reiter „Heimnetz“)."""

    def __init__(self, dienst: "heimnetz.HeimnetzDienst", cfg: dict, speichern, ram: int | None, frage=None):
        super().__init__("Chat im Heimnetz")
        self.dienst, self.cfg, self.cfg_speichern, self.ram = dienst, cfg, speichern, ram
        self.frage = frage or (lambda titel, text: QMessageBox.question(self, titel, text) == QMessageBox.Yes)   # in Tests ersetzbar
        self.dialog_bauen = KennwortDialog                                                                           # in Tests ersetzbar
        self.raster = QGridLayout(self); self.raster.setColumnMinimumWidth(0, 190); self.raster.setColumnStretch(1, 1)
        self.raster.setHorizontalSpacing(14); self.raster.setVerticalSpacing(10)
        self._reihe = 0

        # Chat-Seite anbieten
        z = QWidget(); h = QHBoxLayout(z); h.setContentsMargins(0, 0, 0, 0)
        self.an = Schalter("Chat-Seite anbieten"); self.an.setChecked(self.e["an"]); self.an.toggled.connect(self.an_umschalten)
        self.stand = QLabel(""); h.addWidget(self.an); h.addWidget(self.stand); h.addStretch()
        self.reihe("Chat-Seite anbieten", z)

        # Adresse im Heimnetz
        # Name „oder“ IP in einer Zeile; reicht der Platz nicht (langer Rechnername, schmales Fenster), rückt „oder IP“ darunter (Fluss)
        z = QWidget(); fl = Fluss(z)
        self.adresse_name, self.adresse_ip = AdressFeld(), AdressFeld()
        for a in (self.adresse_name, self.adresse_ip):
            a.setReadOnly(True)
            a.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)            # nie breiter als die Adresse, schmaler nur wenn nötig
        self.oder = QLabel("oder"); ton(self.oder, "leise")
        self.ip_teil = QWidget(); ih = QHBoxLayout(self.ip_teil); ih.setContentsMargins(0, 0, 0, 0); ih.setSpacing(6)
        ih.addWidget(self.oder); ih.addWidget(self.adresse_ip)
        fl.addWidget(self.adresse_name); fl.addWidget(self.ip_teil)
        self.adresse_zeile = z
        self.reihe("Adresse im Heimnetz", z)
        z = QWidget(); h = QHBoxLayout(z); h.setContentsMargins(0, 0, 0, 0)
        self.port = QSpinBox(); self.port.setRange(1024, 65535); self.port.setValue(self.e["port"]); self.port.setMinimumWidth(90)
        kein_wischen(self.port)
        self.port.setToolTip("Anschluss der Chat-Seite (Vorgabe 8080); gilt nach dem Verlassen des Feldes")
        self.port.editingFinished.connect(self.port_gesetzt)
        pl = QLabel("Vorgabe 8080 — nur ändern, wenn ein anderes Programm ihn belegt."); ton(pl, "leise"); pl.setWordWrap(True)
        h.addWidget(self.port); h.addWidget(pl, 1)
        self.reihe("Anschluss", z)

        # Antworten (Jan.ai ist entfallen, 0.1.35)
        self.antworten = QLabel(""); self.antworten.setTextFormat(Qt.RichText); self.antworten.setWordWrap(True)
        self.reihe("Antworten", self.antworten)

        # Anmeldung
        self.anm_box, self.anm_knoepfe = _knopf_gruppe(heimnetz.ANMELDUNG_NAME, self.e["anmeldung"], self.anmeldung_setzen)
        self.reihe("Anmeldung", self.anm_box)
        self.warnung = QLabel("Ohne Kennwort kann jeder im WLAN fragen — auch Gäste und fremde Geräte."); self.warnung.setWordWrap(True)
        plakette(self.warnung, self.warnung.text(), "gelb")
        self.warn_reihe = self.reihe("", self.warnung)
        z = QWidget(); h = QHBoxLayout(z); h.setContentsMargins(0, 0, 0, 0)
        self.benutzer_text = QLabel(""); self.benutzer_text.setTextFormat(Qt.RichText)
        self.benutzer_knopf = QPushButton("Festlegen …"); self.benutzer_knopf.clicked.connect(self.benutzer_festlegen)
        hl = QLabel("ein fester Benutzer — Name und Kennwort legt man hier fest"); ton(hl, "leise"); hl.setWordWrap(True)
        h.addWidget(self.benutzer_text); h.addWidget(self.benutzer_knopf); h.addWidget(hl, 1)
        self.benutzer_reihe = self.reihe("Benutzer", z)

        # Gleichzeitig
        n = dienst.plaetze
        self.gleichzeitig = QLabel(f"bis zu <b>{n}</b> {'Frage' if n == 1 else 'Fragen'} gleichzeitig "
                                   f"<span style='font-size:12px'>({ram or '?'} GB Arbeitsspeicher — weitere warten)</span>")
        self.gleichzeitig.setTextFormat(Qt.RichText); self.gleichzeitig.setWordWrap(True)
        self.reihe("Gleichzeitig", self.gleichzeitig)

        # Vorlesen im Browser (0.1.35): aus = kein „Vorlesen“ unter den Antworten, der Mac lehnt ab
        z = QWidget(); h = QHBoxLayout(z); h.setContentsMargins(0, 0, 0, 0)
        self.vorlesen = Schalter("Vorlesen im Heimnetz"); self.vorlesen.setChecked(self.e["vorlesen"]); self.vorlesen.toggled.connect(self.vorlesen_umschalten)
        vl = QLabel("„Vorlesen“ unter jeder Antwort im Browser"); ton(vl, "leise"); vl.setWordWrap(True)
        h.addWidget(self.vorlesen); h.addWidget(vl, 1)
        self.reihe("Vorlesen", z)

        # Mikrofon / HTTPS
        z = QWidget(); v = QVBoxLayout(z); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(8)
        h = QHBoxLayout()
        self.https = Schalter("HTTPS einschalten"); self.https.setChecked(self.e["https"]); self.https.toggled.connect(self.https_umschalten)
        hb = QLabel("<b>HTTPS einschalten</b>"); hb.setTextFormat(Qt.RichText)
        self.https_text = QLabel(""); self.https_text.setWordWrap(True); ton(self.https_text, "leise")
        h.addWidget(self.https, 0, Qt.AlignTop); h.addWidget(hb, 0, Qt.AlignTop); h.addWidget(self.https_text, 1)
        v.addLayout(h)
        self.qr_zeile = QWidget(); qh = QHBoxLayout(self.qr_zeile); qh.setContentsMargins(0, 0, 0, 0); qh.setSpacing(14)
        self.qr = QrBild(); self.qr_text = QLabel(""); self.qr_text.setWordWrap(True); self.qr_text.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.qr_text.setTextFormat(Qt.RichText)
        qh.addWidget(self.qr); qh.addWidget(self.qr_text, 1)
        v.addWidget(self.qr_zeile)
        self.reihe("Mikrofon", z)
        hinweis = QLabel("Nur im eigenen Netz erreichbar (der Router gibt nichts nach außen frei, Anfragen von außerhalb werden abgewiesen). "
                         "Gespräche liegen auf diesem Mac. Vorlesen nutzt die feste Männerstimme (Einstellungen → Allgemein).")
        hinweis.setWordWrap(True); ton(hinweis, "leise")
        self.raster.addWidget(hinweis, self._reihe, 0, 1, 2); self._reihe += 1

        self.zeichnen()
        self.uhr = QTimer(self); self.uhr.timeout.connect(self.stand_zeigen); self.uhr.start(5000)

    # ---------- Aufbau ----------
    @property
    def e(self) -> dict:
        return heimnetz.einstellung(self.cfg)

    def reihe(self, titel: str, w: QWidget) -> list:
        lab = QLabel(titel)
        self.raster.addWidget(lab, self._reihe, 0, Qt.AlignLeft | Qt.AlignTop if titel in ("Mikrofon", "Antworten") else Qt.AlignLeft | Qt.AlignVCenter)
        self.raster.addWidget(w, self._reihe, 1)
        self._reihe += 1
        return [lab, w]

    def setzen(self, **werte) -> None:
        h = dict(self.cfg.get("heimnetz") or {})
        h.update(werte)
        self.cfg["heimnetz"] = h
        self.cfg_speichern(self.cfg)

    def anwenden(self) -> None:
        """Webserver passend zur Einstellung (neu) starten bzw. anhalten."""
        self.dienst.anwenden()
        self.zeichnen()

    # ---------- Anzeige ----------
    def zeichnen(self) -> None:
        e = self.e
        self.antworten.setText(f"vom Antwortmodell des Chats <span style='font-size:12px'>(Einstellungen → Chat · "
                               f"{self._eigen_name()})</span>")
        for k, b in self.anm_knoepfe.items():
            b.setChecked(k == e["anmeldung"])
        for w in self.warn_reihe:
            w.setVisible(e["anmeldung"] == "ohne")
        for w in self.benutzer_reihe:
            w.setVisible(e["anmeldung"] == "benutzer")
        b = self.dienst.zugaenge.benutzer()
        if b:
            self.benutzer_text.setText(f"<b>{b['name']}</b> · Kennwort gesetzt · zuletzt {heimnetz.zeit_text(b['zuletzt'])}" if b["zuletzt"]
                                       else f"<b>{b['name']}</b> · Kennwort gesetzt · noch nie angemeldet")
            ton_normal(self.benutzer_text)
        else:
            self.benutzer_text.setText("noch kein Benutzer festgelegt"); ton(self.benutzer_text, "gelb")
        self.benutzer_knopf.setText("Ändern …" if b else "Festlegen …")
        if self.vorlesen.isChecked() != e["vorlesen"]:
            self.vorlesen.blockSignals(True); self.vorlesen.setChecked(e["vorlesen"]); self.vorlesen.blockSignals(False)
        adr = self.dienst.adressen()
        self.adresse_name.setText(adr[0] if adr else ""); self.adresse_ip.setText(adr[1] if len(adr) > 1 else "")
        for a in (self.adresse_name, self.adresse_ip):               # so breit wie die Adresse, solange Platz ist (AdressFeld)
            a.ensurePolished(); a.updateGeometry(); a.setCursorPosition(0)
            a.setToolTip(f"{a.text()} — im Browser eines Geräts im selben WLAN öffnen (zum Kopieren markieren)")
        self.ip_teil.setVisible(len(adr) > 1)
        self.adresse_zeile.layout().invalidate()
        if e["https"]:
            self.https_text.setText("An: die App hat ein eigenes Zertifikat erzeugt. Jedes Gerät vertraut ihm einmal (Mac/PC: Warnung bestätigen "
                                    "oder Zertifikat übernehmen, iPhone/iPad: Profil über den QR-Code). Dann geht auch der Mikrofon-Knopf — "
                                    "erkannt wird auf diesem Mac.")
            ziel = self.dienst.einrichten_adresse()
            ok = self.qr.setzen(ziel)
            self.qr.setVisible(ok)
            self.qr_text.setText(f"<b>iPhone/iPad:</b> QR-Code mit der Kamera scannen oder <code>{ziel}</code> öffnen — dort Profil laden, "
                                 "installieren und unter Einstellungen → Allgemein → Info → Zertifikatsvertrauenseinstellungen einschalten.")
            self.qr_zeile.setVisible(bool(e["an"]))
        else:
            self.https_text.setText("Aus: Sprechen über das Diktieren des Geräts (Mikrofon auf der Tastatur am iPhone/iPad, „Diktieren“ am Mac, "
                                    "Spracheingabe bei Android) — geht ohne HTTPS in jedem Feld.")
            self.qr_zeile.setVisible(False)
        self.stand_zeigen()
        # Zeilen ein-/ausgeblendet: Raster sofort neu berechnen und die Seite (Scrollbereich) mitwachsen lassen — sonst bleibt ein eben
        # wieder gezeigter Knopf bis zum nächsten Durchlauf gestaucht (auf dem Mac vom Fenstertest gefunden, 0.1.34)
        self.raster.invalidate(); self.raster.activate(); self.updateGeometry()
        QTimer.singleShot(0, self, self._raster_neu)          # mit Bezug auf die Gruppe: entfällt, wenn sie vorher gelöscht wird

    def _eigen_name(self) -> str:
        try:
            eng = self.dienst.engine_holen() if self.dienst.engine_holen else None
            return eng.modell_name.replace(" (empfohlen)", "") if eng else "auf diesem Mac"
        except Exception:  # noqa: BLE001
            return "auf diesem Mac"

    def stand_zeigen(self) -> None:
        e = self.e
        if not e["an"]:
            plakette(self.stand, "aus", "gelb"); return
        st = self.dienst.stand()
        if st["fehler"]:
            plakette(self.stand, st["fehler"], "rot"); return
        if not st["laeuft"]:
            plakette(self.stand, "startet …", "gelb"); return
        if e["anmeldung"] == "ohne":
            plakette(self.stand, "läuft · ohne Anmeldung", "gruen"); return
        if not self.dienst.zugaenge.benutzer():
            plakette(self.stand, "läuft · noch kein Benutzer festgelegt", "gelb"); return
        n = st["geraete"] or 0
        plakette(self.stand, f"läuft · {n} {'Gerät' if n == 1 else 'Geräte'} angemeldet", "gruen")

    def resizeEvent(self, ev) -> None:
        super().resizeEvent(ev)
        self._hoehe_nach_breite()

    def _hoehe_nach_breite(self) -> None:
        """Umbrechende Texte (Hinweise, HTTPS-Text) brauchen je nach Schrift mehr Zeilen — die Seite reserviert sonst nur die Höhe ohne
        Umbruch und staucht die übrigen Zeilen (Mac: „+ Zugang“ 22 statt 30 Pixel). Deshalb Mindesthöhe = Höhe bei dieser Breite."""
        lay = self.layout()
        if lay is None or not lay.hasHeightForWidth():
            return
        h = lay.totalHeightForWidth(self.width())
        if h > 0 and h != self.minimumHeight():
            self.setMinimumHeight(h)

    def _raster_neu(self) -> None:
        # nach dem Gestalten (Stylesheet) neu rechnen — sonst bleiben Knöpfe auf dem Mac in einer zu niedrigen Zeile stehen (0.1.34)
        for w in self.findChildren(QWidget):
            w.ensurePolished(); w.updateGeometry()
        self.raster.invalidate(); self.raster.activate()
        self._hoehe_nach_breite()
        self.updateGeometry()

    # ---------- Aktionen ----------
    def an_umschalten(self, an: bool) -> None:
        self.setzen(an=an); self.anwenden()

    def port_gesetzt(self) -> None:
        if self.port.value() != self.e["port"]:
            self.setzen(port=self.port.value()); self.anwenden()

    def vorlesen_umschalten(self, an: bool) -> None:
        self.setzen(vorlesen=an); self.zeichnen()

    def anmeldung_setzen(self, art: str) -> None:
        if art == self.e["anmeldung"]:
            return
        self.setzen(anmeldung=art)
        self.dienst.sitzungen.beenden_fuer(None)               # andere Anmeldeart: alle Geräte melden sich neu an
        if art == "benutzer" and not self.dienst.zugaenge.benutzer():
            self.benutzer_festlegen()
        self.zeichnen()

    def benutzer_festlegen(self) -> None:
        b = self.dienst.zugaenge.benutzer()
        d = self.dialog_bauen(self, "Benutzer ändern" if b else "Benutzer festlegen", mit_name=True)
        if b:
            d.name.setText(b["name"])
        if d.exec() == QDialog.Accepted:
            try:
                zid = self.dienst.zugaenge.benutzer_setzen(d.name.text(), d.kennwort.text())
                self.dienst.sitzungen.beenden_fuer(zid)            # mit dem alten Kennwort angemeldete Geräte melden sich neu an
            except heimnetz.HeimnetzFehler as ex:
                QMessageBox.warning(self, "KAI KI", str(ex))
        self.zeichnen()

    def https_umschalten(self, an: bool) -> None:
        self.setzen(https=an)
        if self.e["an"]:
            self.anwenden()
        else:
            self.zeichnen()
