"""Einstellungen → „Vorlesen“ und „Chat im Heimnetz“ (0.1.34, Klick-Dummy „Chat & Vorlesen“ / „Chat im Heimnetz“): feste Stimme ohne
Auswahl, Schalter „Stimme beim Start laden“ mit Vorgabe nach Arbeitsspeicher, Heimnetz-Gruppe mit Schalter, Stand, Adresse, Quelle,
Anmeldung (drei Arten), Zugängen und HTTPS mit QR-Code. Qt „offscreen“ (KAI_KI_FENSTER=1 bzw. auf dem Mac)."""
import os
import shutil
import socket
import sys

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "darwin" and not os.environ.get("KAI_KI_FENSTER"), reason="Fenster nur mit Qt prüfbar")


def freier_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


_BEHALTEN = []          # Fenster aller Tests dieses Moduls (s. Ende der Fixture)

@pytest.fixture()
def bauen(tmp_path, monkeypatch):
    monkeypatch.setenv("KAI_KI_ORDNER", str(tmp_path))
    from kai_ki import einstellungen, modelle
    monkeypatch.setattr(einstellungen, "ORDNER", tmp_path)
    monkeypatch.setattr(einstellungen, "DATEI", tmp_path / "einstellungen.json")
    monkeypatch.setattr(modelle, "auf_dem_mac", lambda mid: mid in ("llm:qwen35-9b", "chatterbox"))
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    app.setQuitOnLastWindowClosed(False)
    from kai_ki import app as kapp
    fenster = []

    def neu(ram=16, cfg=None):
        monkeypatch.setattr(kapp, "ram_gb", lambda: ram)
        if cfg:
            einstellungen.speichern(cfg)
        f = kapp.Fenster(); f.show(); app.processEvents()
        f.reiter.setCurrentIndex(f.einstellungen_index); app.processEvents()
        fenster.append(f)
        return f
    neu.app = app
    yield neu
    for f in fenster:
        f.heimnetz.stoppen(); f.tray.hide(); f.hide()
    # Fenster NICHT löschen, sondern bis zum Ende behalten: ein gelöschtes Fenster wurde erst im nächsten Test zerstört, und der
    # app-weite Ereignisfilter (KeinWischen) bekam dabei Ereignisse des halb zerstörten Fensters → Absturz (Segmentation fault)
    _BEHALTEN.extend(fenster)
    app.processEvents()


def test_vorlesen_feste_stimme_und_vorgabe_nach_arbeitsspeicher(bauen):
    f = bauen(ram=16)
    v = f.vorlesen
    texte = " ".join(w.text() for w in v.findChildren(type(v.zustand)))
    assert "Männerstimme · Qwen3-TTS" in texte and "(fest)" in texte
    assert not v.schalter.isChecked() and "Aus:" in v.text.text() and "15 Minuten" in v.text.text()
    assert "liegt nicht auf dem Mac" in v.zustand.text() and v.zustand.property("art") == "rot"       # Qwen3-TTS fehlt (hier)
    assert "Chatterbox wird nicht mehr benutzt" in v.hinweis.text() and "dieser Mac: 16 GB" in v.hinweis.text()
    v.schalter.click(); bauen.app.processEvents()
    from kai_ki import einstellungen
    assert einstellungen.laden()["vorlesen_vorladen"] is True and "An:" in v.text.text()
    # „Benutzt von“: Qwen3-TTS vom Vorlesen, Chatterbox von niemandem mehr
    assert f.benutzt_von("qwen-klon") == ["Vorlesen"] and f.benutzt_von("chatterbox") == []
    assert not hasattr(f, "sprecher_wahl") and not hasattr(f, "stimme_wahl")
    for w in (v.schalter, f.modell, f.speichern_knopf, f.start_knopf):
        assert w.height() >= w.minimumSizeHint().height(), w


def test_vorlesen_ab_24_gb_an(bauen):
    f = bauen(ram=64)
    assert f.vorlesen.schalter.isChecked() and "An:" in f.vorlesen.text.text()
    g = bauen(ram=64, cfg={"vorlesen_vorladen": False})                  # gewählt geht vor der Vorgabe
    assert not g.vorlesen.schalter.isChecked()


def test_heimnetz_gruppe(bauen, monkeypatch):
    f = bauen(ram=16, cfg={"heimnetz": {"port": freier_port()}})
    h = f.heimnetz_karte
    app = bauen.app
    assert h.title() == "Chat im Heimnetz" and not h.an.isChecked() and h.stand.text() == "aus" and not f.heimnetz.laeuft()
    assert h.adresse_name.text().startswith("http://") and h.adresse_name.text().endswith(f".local:{h.e['port']}")
    assert h.quelle_knoepfe["eigen"].isChecked() and h.quelle_knoepfe["eigen"].text().startswith("Eigenes Modell · ")
    assert not h.jan_zeile.isVisibleTo(h)
    assert "bis zu <b>1</b> Frage gleichzeitig" in h.gleichzeitig.text() and "16 GB" in h.gleichzeitig.text()
    # Anmeldung: je Person (Vorgabe) zeigt die Zugänge, „ohne“ die Warnung, „alle“ das gemeinsame Kennwort
    assert h.anm_knoepfe["person"].isChecked() and h.zugaenge_box.isVisibleTo(h) and not h.warnung.isVisibleTo(h)

    class Dialog:
        def __init__(self, eltern, titel, mit_name, entfernen_text=""):
            from PySide6.QtWidgets import QLineEdit
            self.name, self.kennwort = QLineEdit("Chef"), QLineEdit("geheim123")
            from PySide6.QtCore import QObject, Signal

            class Bote(QObject):
                entfernen = Signal()
            self._b = Bote(); self.entfernen = self._b.entfernen
            _BEHALTEN.append(self)   # nie mitten im Lauf vom Speicherbereiniger löschen lassen (Qt-Objekte ohne Eltern → Absturz im Ereignisfilter)

        def exec(self):
            from PySide6.QtWidgets import QDialog
            return QDialog.Accepted
    h.dialog_bauen = Dialog
    h.neu_knopf.click(); app.processEvents()
    assert [z["name"] for z in f.heimnetz.zugaenge.liste()] == ["Chef"] and h.zugang_knoepfe
    h.anm_knoepfe["ohne"].click(); app.processEvents()
    assert h.warnung.isVisibleTo(h) and not h.zugaenge_box.isVisibleTo(h) and "jeder im WLAN" in h.warnung.text()
    h.anm_knoepfe["alle"].click(); app.processEvents()                  # noch kein gemeinsames Kennwort → wird gleich festgelegt
    assert f.heimnetz.zugaenge.alle_gesetzt() and h.alle_text.text() == "••••••••"
    h.anm_knoepfe["person"].click(); app.processEvents()
    # Jan.ai: eigene Zeile nur mit Quelle Jan
    h.quelle_knoepfe["jan"].click(); app.processEvents()
    assert h.jan_zeile.isVisibleTo(h) and f.cfg["heimnetz"]["quelle"] == "jan" and h.jan_url.text() == "http://127.0.0.1:1337/v1"
    h.quelle_knoepfe["eigen"].click(); app.processEvents()
    # Anbieten: Server läuft, Stand zeigt die angemeldeten Geräte
    h.an.click(); app.processEvents()
    assert f.heimnetz.laeuft() and h.stand.text() == "läuft · 0 Geräte angemeldet" and h.stand.property("art") == "gruen"
    import requests
    r = requests.get(f"http://127.0.0.1:{h.e['port']}/api/stand", timeout=5)
    assert r.json()["anmeldung"] == "person"
    # mehrmals Ereignisse abarbeiten: nach dem Ein-/Ausblenden wächst die Seite über mehrere Ebenen (Gruppe → Seite → Scrollbereich),
    # je Ebene ein eigener Durchlauf — in der App erledigt das die laufende Ereignisschleife (auf dem Mac reichte einer nicht)
    for _ in range(10):
        app.processEvents()
    def diag():
        from PySide6.QtWidgets import QApplication as _A
        b, g = h.zugaenge_box, h
        zeile = next((r for r in range(g.raster.rowCount()) if g.raster.itemAtPosition(r, 1) and g.raster.itemAtPosition(r, 1).widget() is b), -1)
        seite = f.einstellungen_seite
        inhalt = seite.widget() if hasattr(seite, "widget") else seite
        return dict(plattform=_A.platformName(), knopf=(h.neu_knopf.geometry().getRect(), h.neu_knopf.minimumSizeHint().height(),
                    h.neu_knopf.sizeHint().height(), h.neu_knopf.isVisible()),
                    box=(b.geometry().getRect(), b.minimumHeight(), b.minimumSizeHint().height(), b.sizeHint().height(), b.isVisible()),
                    raster_zeile=(zeile, g.raster.cellRect(zeile, 1).getRect() if zeile >= 0 else None),
                    zugaenge=[(r, [g2.geometry().getRect() for g2 in [h.zugaenge_raster.itemAtPosition(r, c).widget()
                               for c in range(3) if h.zugaenge_raster.itemAtPosition(r, c)] if g2]) for r in range(h.zugaenge_raster.rowCount())],
                    gruppe=(g.geometry().getRect(), g.minimumSizeHint().height(), g.layout().totalHeightForWidth(g.width()), g.minimumHeight()), inhalt=(inhalt.geometry().getRect(), inhalt.minimumSizeHint().height()),
                    fenster=f.geometry().getRect())
    for w in (h.an, h.port, h.adresse_name, h.neu_knopf, *h.quelle_knoepfe.values(), *h.anm_knoepfe.values()):
        assert w.height() >= w.minimumSizeHint().height(), f"{getattr(w, 'text', lambda: '')()} {w.height()} < {w.minimumSizeHint().height()} · {diag()!s}"
    # Wischen über das Zahlenfeld „Anschluss“ ändert den Wert nicht (wie bei den Auswahlfeldern)
    from PySide6.QtCore import QPoint, QPointF, Qt
    from PySide6.QtGui import QWheelEvent
    vorher = h.port.value()
    app.sendEvent(h.port, QWheelEvent(QPointF(5, 5), QPointF(5, 5), QPoint(0, 0), QPoint(0, 120), Qt.NoButton, Qt.NoModifier,
                                      Qt.NoScrollPhase, False)); app.processEvents()
    assert h.port.value() == vorher
    if shutil.which("openssl"):
        h.https.click(); app.processEvents()
        assert f.heimnetz.laeuft() and h.qr_zeile.isVisibleTo(h) and h.qr.matrix and "/einrichten" in h.qr_text.text()
        assert h.adresse_name.text().startswith("https://")
    h.an.click(); app.processEvents()
    assert not f.heimnetz.laeuft() and h.stand.text() == "aus"


def test_seitenleiste_ganz_zu_sehen(bauen):
    """0.1.34: die Höhe der Seitenliste wird erst mit dem Stylesheet gerechnet — „Chat“ ist nicht mehr oben abgeschnitten."""
    f = bauen(ram=16)
    n = f.reiter.nav
    gesamt = sum(n.visualItemRect(n.item(i)).height() for i in range(n.count()))
    assert n.height() >= gesamt and n.verticalScrollBar().value() == 0
    assert n.visualItemRect(n.item(0)).top() >= 0
