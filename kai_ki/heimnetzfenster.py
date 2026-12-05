"""Einstellungen → „Chat im Heimnetz“ (ab 0.1.34, Klick-Dummy Ansicht „In der App: Einstellungen“): Schalter mit Stand, Adresse im
Heimnetz (Bonjour-Name und IP), woher die Antworten kommen (eigenes Modell oder Jan.ai), Anmeldung (je Person · ein Kennwort für alle ·
ohne Kennwort) mit den Zugängen, wie viele Fragen gleichzeitig gehen und der Schalter „HTTPS einschalten“ (mit QR-Code für
iPhone/iPad). Änderungen gelten sofort. Dazu die kleinen Bausteine Schalter und Plakette, die auch „Vorlesen“ benutzt.
Farben nur über aussehen.py (Töne, Eigenschaften, farbe()) — hell und dunkel."""
from PySide6.QtCore import QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (QAbstractButton, QButtonGroup, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QFrame, QGridLayout,
                               QGroupBox, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QSizePolicy, QSpinBox, QVBoxLayout,
                               QWidget)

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
    """Neuer Zugang (Name + Kennwort) bzw. neues Kennwort (zweimal). Optional „Zugang entfernen …“."""
    entfernen = Signal()

    def __init__(self, eltern, titel: str, mit_name: bool, entfernen_text: str = ""):
        super().__init__(eltern)
        self.setWindowTitle(titel); self.setMinimumWidth(380)
        lay = QVBoxLayout(self)
        f = QFormLayout(); f.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        self.name = QLineEdit(); self.name.setPlaceholderText("z. B. Chef, Familie")
        self.kennwort = QLineEdit(); self.kennwort.setEchoMode(QLineEdit.Password)
        self.wieder = QLineEdit(); self.wieder.setEchoMode(QLineEdit.Password)
        if mit_name:
            f.addRow("Zugang", self.name)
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
            ton(self.meldung, "rot"); self.meldung.setText("Bitte einen Namen für den Zugang eintragen."); return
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
    """Die Gruppe „Chat im Heimnetz“ in Einstellungen."""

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
        z = QWidget(); h = QHBoxLayout(z); h.setContentsMargins(0, 0, 0, 0); h.setSpacing(6)
        self.adresse_name, self.adresse_ip = QLineEdit(), QLineEdit()
        for a in (self.adresse_name, self.adresse_ip):
            a.setReadOnly(True); a.setToolTip("Im Browser eines Geräts im selben WLAN öffnen (zum Kopieren markieren)")
            a.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.oder = QLabel("oder"); ton(self.oder, "leise")
        h.addWidget(self.adresse_name); h.addWidget(self.oder); h.addWidget(self.adresse_ip); h.addStretch()
        self.reihe("Adresse im Heimnetz", z)
        z = QWidget(); h = QHBoxLayout(z); h.setContentsMargins(0, 0, 0, 0)
        self.port = QSpinBox(); self.port.setRange(1024, 65535); self.port.setValue(self.e["port"]); self.port.setMinimumWidth(90)
        kein_wischen(self.port)
        self.port.setToolTip("Anschluss der Chat-Seite (Vorgabe 8080); gilt nach dem Verlassen des Feldes")
        self.port.editingFinished.connect(self.port_gesetzt)
        pl = QLabel("Vorgabe 8080 — nur ändern, wenn ein anderes Programm ihn belegt."); ton(pl, "leise")
        h.addWidget(self.port); h.addWidget(pl); h.addStretch()
        self.reihe("Anschluss", z)

        # Antworten kommen von
        self.quelle_box, self.quelle_knoepfe = _knopf_gruppe({"eigen": "Eigenes Modell", "jan": "Jan.ai"}, self.e["quelle"], self.quelle_setzen)
        self.reihe("Antworten kommen von", self.quelle_box)

        # Jan.ai
        self.jan_zeile = QWidget(); jv = QVBoxLayout(self.jan_zeile); jv.setContentsMargins(0, 0, 0, 0); jv.setSpacing(6)
        h = QHBoxLayout(); h.setSpacing(6)
        self.jan_url = QLineEdit(self.e["jan_url"]); self.jan_url.setPlaceholderText(heimnetz.VORGABE["jan_url"]); self.jan_url.setMinimumWidth(190)
        self.jan_url.editingFinished.connect(self.jan_url_gesetzt)
        kl = QLabel("API-Schlüssel"); ton(kl, "leise")
        self.jan_schluessel = QLineEdit(); self.jan_schluessel.setEchoMode(QLineEdit.Password); self.jan_schluessel.setMinimumWidth(120)
        self.jan_schluessel.setPlaceholderText("gespeichert" if dienst.jan_schluessel() else "falls in Jan gesetzt")
        self.jan_schluessel.setToolTip("Liegt im Schlüsselbund dieses Macs, nie in einer Datei.")
        self.jan_schluessel.editingFinished.connect(self.jan_schluessel_gesetzt)
        self.jan_pruefen_knopf = QPushButton("Prüfen"); self.jan_pruefen_knopf.clicked.connect(self.jan_pruefen)
        h.addWidget(self.jan_url, 1); h.addWidget(kl); h.addWidget(self.jan_schluessel); h.addWidget(self.jan_pruefen_knopf)
        jv.addLayout(h)
        h2 = QHBoxLayout(); h2.setSpacing(6)
        ml = QLabel("Modell"); ton(ml, "leise")
        self.jan_modell = QComboBox(); self.jan_modell.setMinimumContentsLength(22); self.jan_modell.activated.connect(self.jan_modell_gewaehlt)
        if self.e["jan_modell"]:
            self.jan_modell.addItem(self.e["jan_modell"], self.e["jan_modell"])
        self.jan_stand = QLabel("„Prüfen“ fragt Jan nach seinen Modellen (GET /v1/models)."); self.jan_stand.setWordWrap(True); ton(self.jan_stand, "leise")
        h2.addWidget(ml); h2.addWidget(self.jan_modell); h2.addWidget(self.jan_stand, 1)
        jv.addLayout(h2)
        self.jan_reihe = self.reihe("Jan.ai", self.jan_zeile)

        # Anmeldung
        self.anm_box, self.anm_knoepfe = _knopf_gruppe(heimnetz.ANMELDUNG_NAME, self.e["anmeldung"], self.anmeldung_setzen)
        self.reihe("Anmeldung", self.anm_box)
        self.warnung = QLabel("Ohne Kennwort kann jeder im WLAN fragen — auch Gäste und fremde Geräte."); self.warnung.setWordWrap(True)
        plakette(self.warnung, self.warnung.text(), "gelb")
        self.warn_reihe = self.reihe("", self.warnung)
        z = QWidget(); h = QHBoxLayout(z); h.setContentsMargins(0, 0, 0, 0)
        self.alle_text = QLabel(""); self.alle_knopf = QPushButton("Ändern"); self.alle_knopf.clicked.connect(self.alle_kennwort)
        hl = QLabel("alle sehen dieselben Gespräche"); ton(hl, "leise")
        h.addWidget(self.alle_text); h.addWidget(self.alle_knopf); h.addWidget(hl); h.addStretch()
        self.alle_reihe = self.reihe("Gemeinsames Kennwort", z)
        self.zugaenge_box = QWidget(); self.zugaenge_lay = QVBoxLayout(self.zugaenge_box); self.zugaenge_lay.setContentsMargins(0, 0, 0, 0)
        self.zugaenge_raster = QGridLayout(); self.zugaenge_raster.setHorizontalSpacing(16); self.zugaenge_raster.setColumnStretch(3, 1)
        self.zugaenge_lay.addLayout(self.zugaenge_raster)
        self.neu_knopf = QPushButton("+ Zugang"); self.neu_knopf.clicked.connect(self.zugang_neu)
        zl = QHBoxLayout(); zl.addWidget(self.neu_knopf); zl.addStretch(); self.zugaenge_lay.addLayout(zl)
        self.zugang_reihe = self.reihe("Zugänge", self.zugaenge_box)

        # Gleichzeitig
        n = dienst.plaetze
        self.gleichzeitig = QLabel(f"bis zu <b>{n}</b> {'Frage' if n == 1 else 'Fragen'} gleichzeitig "
                                   f"<span style='font-size:12px'>({ram or '?'} GB Arbeitsspeicher — weitere warten)</span>")
        self.gleichzeitig.setTextFormat(Qt.RichText)
        self.reihe("Gleichzeitig", self.gleichzeitig)
        hinweis = QLabel("Nur im eigenen Netz erreichbar (der Router gibt nichts nach außen frei, Anfragen von außerhalb werden abgewiesen). "
                         "Gespräche liegen je Zugang auf diesem Mac. Vorlesen im Browser nutzt die feste Männerstimme.")
        hinweis.setWordWrap(True); ton(hinweis, "leise")
        self.raster.addWidget(hinweis, self._reihe, 0, 1, 2); self._reihe += 1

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

        self.zeichnen()
        self.uhr = QTimer(self); self.uhr.timeout.connect(self.stand_zeigen); self.uhr.start(5000)

    # ---------- Aufbau ----------
    @property
    def e(self) -> dict:
        return heimnetz.einstellung(self.cfg)

    def reihe(self, titel: str, w: QWidget) -> list:
        lab = QLabel(titel)
        self.raster.addWidget(lab, self._reihe, 0, Qt.AlignLeft | Qt.AlignTop if titel in ("Zugänge", "Mikrofon", "Jan.ai") else Qt.AlignLeft | Qt.AlignVCenter)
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
        self.quelle_knoepfe["eigen"].setText(f"Eigenes Modell · {self.dienst.quelle_text() if e['quelle'] == 'eigen' else self._eigen_name()}")
        for k, b in self.quelle_knoepfe.items():
            b.setChecked(k == e["quelle"])
        for w in self.jan_reihe:
            w.setVisible(e["quelle"] == "jan")
        for k, b in self.anm_knoepfe.items():
            b.setChecked(k == e["anmeldung"])
        for w in self.warn_reihe:
            w.setVisible(e["anmeldung"] == "ohne")
        for w in self.alle_reihe:
            w.setVisible(e["anmeldung"] == "alle")
        for w in self.zugang_reihe:
            w.setVisible(e["anmeldung"] == "person")
        gesetzt = self.dienst.zugaenge.alle_gesetzt()
        self.alle_text.setText("••••••••" if gesetzt else "noch keins festgelegt")
        ton_normal(self.alle_text) if gesetzt else ton(self.alle_text, "gelb")
        self.alle_knopf.setText("Ändern" if gesetzt else "Festlegen …")
        self.zugaenge_zeichnen()
        adr = self.dienst.adressen()
        self.adresse_name.setText(adr[0] if adr else ""); self.adresse_ip.setText(adr[1] if len(adr) > 1 else "")
        for a in (self.adresse_name, self.adresse_ip):               # so breit wie die Adresse (nichts abgeschnitten)
            a.setFixedWidth(a.fontMetrics().horizontalAdvance(a.text()) + 26); a.setCursorPosition(0)
        self.oder.setVisible(len(adr) > 1); self.adresse_ip.setVisible(len(adr) > 1)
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
        if e["anmeldung"] == "person" and not self.dienst.zugaenge.liste():
            plakette(self.stand, "läuft · noch kein Zugang angelegt", "gelb"); return
        if e["anmeldung"] == "alle" and not self.dienst.zugaenge.alle_gesetzt():
            plakette(self.stand, "läuft · noch kein Kennwort festgelegt", "gelb"); return
        n = st["geraete"] or 0
        plakette(self.stand, f"läuft · {n} {'Gerät' if n == 1 else 'Geräte'} angemeldet", "gruen")

    def zugaenge_zeichnen(self) -> None:
        while self.zugaenge_raster.count():
            w = self.zugaenge_raster.takeAt(0).widget()
            if w is not None:
                w.deleteLater()
        liste = self.dienst.zugaenge.liste()
        self.zugang_knoepfe = {}
        if not liste:
            leer = QLabel("Noch keine Zugänge — „+ Zugang“ legt den ersten an (Name und Kennwort)."); ton(leer, "leise")
            self.zugaenge_raster.addWidget(leer, 0, 0, 1, 4)
        for r, z in enumerate(liste):
            name = QLabel(f"<b>{z['name']}</b>"); name.setTextFormat(Qt.RichText)
            info = QLabel(f"Kennwort gesetzt · zuletzt {heimnetz.zeit_text(z['zuletzt'])}" if z["zuletzt"] else "Kennwort gesetzt · noch nie angemeldet")
            ton(info, "leise")
            k = QPushButton("Kennwort ändern"); k.clicked.connect(lambda _=False, z=z: self.kennwort_aendern(z))
            self.zugaenge_raster.addWidget(name, r, 0); self.zugaenge_raster.addWidget(info, r, 1); self.zugaenge_raster.addWidget(k, r, 2)
            self.zugang_knoepfe[z["id"]] = k
        # Das Raster rechnete auf dem Mac mit den Größen VOR dem Gestalten (Stylesheet): Knöpfe 22 statt 30 Pixel, die Zeile blieb zu
        # niedrig (Mac-Fenstertest, 0.1.34). Deshalb nach dem Gestalten — im nächsten Durchlauf der Ereignisschleife — neu rechnen.
        for w in self.zugaenge_box.findChildren(QWidget):
            w.ensurePolished(); w.updateGeometry()
        QTimer.singleShot(0, self, self._raster_neu)          # mit Bezug auf die Gruppe: entfällt, wenn sie vorher gelöscht wird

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
        # erst die Zugänge (setzt die Mindestgröße der Box), dann die Gruppe — beide sofort, nicht erst beim nächsten Layout-Durchlauf
        for w in self.findChildren(QWidget):
            w.ensurePolished()
        # updateGeometry() an der BOX: erst das löscht die zwischengespeicherte Größe, mit der das Raster der Gruppe die Box führt
        # (auf dem Mac blieb sie bei 50 statt 66 Pixel stehen — invalidate() allein erreicht diesen Zwischenspeicher nicht)
        self.zugaenge_lay.invalidate(); self.zugaenge_box.updateGeometry()
        self.raster.invalidate(); self.raster.activate()
        self._hoehe_nach_breite()
        self.updateGeometry()

    # ---------- Aktionen ----------
    def an_umschalten(self, an: bool) -> None:
        self.setzen(an=an); self.anwenden()

    def port_gesetzt(self) -> None:
        if self.port.value() != self.e["port"]:
            self.setzen(port=self.port.value()); self.anwenden()

    def quelle_setzen(self, q: str) -> None:
        self.setzen(quelle=q); self.zeichnen()

    def jan_url_gesetzt(self) -> None:
        a = heimnetz.jan_adresse(self.jan_url.text())
        if not a:
            ton(self.jan_stand, "rot"); self.jan_stand.setText("Adresse ungültig — z. B. http://127.0.0.1:1337/v1"); return
        self.jan_url.setText(a)
        if a != self.e["jan_url"]:
            self.setzen(jan_url=a)

    def jan_schluessel_gesetzt(self) -> None:
        wert = self.jan_schluessel.text().strip()
        if not wert:
            return
        try:
            self.dienst.jan_schluessel_setzen(wert)
            self.jan_schluessel.clear(); self.jan_schluessel.setPlaceholderText("gespeichert")
        except Exception as ex:  # noqa: BLE001
            ton(self.jan_stand, "rot"); self.jan_stand.setText(f"API-Schlüssel nicht gespeichert: {ex}")

    def jan_pruefen(self) -> None:
        self.jan_url_gesetzt(); self.jan_schluessel_gesetzt()
        try:
            namen = heimnetz.jan_modelle(self.e["jan_url"], self.dienst.jan_schluessel())
        except heimnetz.HeimnetzFehler as ex:
            ton(self.jan_stand, "rot"); self.jan_stand.setText(str(ex)); return
        self.jan_modell.clear()
        for n in namen:
            self.jan_modell.addItem(n, n)
        if not namen:
            ton(self.jan_stand, "gelb"); self.jan_stand.setText("Jan ist erreichbar, hat aber kein Modell geladen — in Jan ein Modell starten."); return
        gew = self.e["jan_modell"] if self.e["jan_modell"] in namen else namen[0]
        self.jan_modell.setCurrentIndex(namen.index(gew)); self.setzen(jan_modell=gew)
        ton(self.jan_stand, "gruen"); self.jan_stand.setText(f"✓ erreichbar · {len(namen)} {'Modell' if len(namen) == 1 else 'Modelle'}")

    def jan_modell_gewaehlt(self) -> None:
        if self.jan_modell.currentData():
            self.setzen(jan_modell=self.jan_modell.currentData())

    def anmeldung_setzen(self, art: str) -> None:
        if art == self.e["anmeldung"]:
            return
        self.setzen(anmeldung=art)
        self.dienst.sitzungen.beenden_fuer(None)               # andere Anmeldeart: alle Geräte melden sich neu an
        if art == "alle" and not self.dienst.zugaenge.alle_gesetzt():
            self.alle_kennwort()
        self.zeichnen()

    def alle_kennwort(self) -> None:
        d = self.dialog_bauen(self, "Gemeinsames Kennwort", mit_name=False)
        if d.exec() == QDialog.Accepted:
            self.dienst.zugaenge.alle_setzen(d.kennwort.text())
            self.dienst.sitzungen.beenden_fuer("alle")
        self.zeichnen()

    def zugang_neu(self) -> None:
        d = self.dialog_bauen(self, "Neuer Zugang", mit_name=True)
        if d.exec() != QDialog.Accepted:
            return
        try:
            self.dienst.zugaenge.anlegen(d.name.text(), d.kennwort.text())
        except heimnetz.HeimnetzFehler as ex:
            QMessageBox.warning(self, "KAI KI", str(ex))
        self.zeichnen()

    def kennwort_aendern(self, z: dict) -> None:
        d = self.dialog_bauen(self, f"Kennwort für „{z['name']}“", mit_name=False, entfernen_text="Zugang entfernen …")
        d.entfernen.connect(lambda: self.zugang_entfernen(z))
        if d.exec() == QDialog.Accepted:
            self.dienst.zugaenge.kennwort_setzen(z["id"], d.kennwort.text())
            self.dienst.sitzungen.beenden_fuer(z["id"])          # mit dem alten Kennwort angemeldete Geräte melden sich neu an
        self.zeichnen()

    def zugang_entfernen(self, z: dict) -> None:
        if self.frage("Zugang entfernen", f"Zugang „{z['name']}“ entfernen? Angemeldete Geräte werden abgemeldet; die Gespräche dieses "
                      "Zugangs bleiben auf dem Mac liegen."):
            self.dienst.zugaenge.entfernen(z["id"]); self.dienst.sitzungen.beenden_fuer(z["id"])
        self.zeichnen()

    def https_umschalten(self, an: bool) -> None:
        self.setzen(https=an)
        if self.e["an"]:
            self.anwenden()
        else:
            self.zeichnen()
