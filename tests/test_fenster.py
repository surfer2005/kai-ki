"""Fensteraufbau im echten macOS-Stil (läuft beim Bauen auf dem Mac-Runner von GitHub).

Peter 2026-11-18: „Anmeldefenster zu klein“ — in 0.1.14 standen KAI-Adresse und Code schmal in der Mitte und wurden in
der Höhe gestaucht, bis der Text abgeschnitten war. Geprüft wird: kein Eingabefeld/Knopf ist niedriger als nötig, die
Felder nutzen die Breite — auch in einem kleinen Fenster (dort scrollt die Seite statt zu stauchen)."""
import os
import sys

import pytest

# Auf dem Mac immer; anderswo mit KAI_KI_FENSTER=1 (Qt „offscreen“) — seit 0.1.25 Fusion-Stil, also überall gleich gezeichnet
pytestmark = pytest.mark.skipif(sys.platform != "darwin" and not os.environ.get("KAI_KI_FENSTER"), reason="Fensteraufbau nur im macOS-Stil prüfbar")


@pytest.fixture()
def fenster(tmp_path, monkeypatch):
    monkeypatch.setenv("KAI_KI_ORDNER", str(tmp_path))
    from kai_ki import einstellungen
    monkeypatch.setattr(einstellungen, "ORDNER", tmp_path)
    monkeypatch.setattr(einstellungen, "DATEI", tmp_path / "einstellungen.json")   # leer = keine Verbindung, nichts startet
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    app.setQuitOnLastWindowClosed(False)
    from kai_ki.app import Fenster
    f = Fenster(); f.show(); app.processEvents()
    f.reiter.setCurrentIndex(f.einstellungen_index); app.processEvents()      # Koppeln, Modell und Start stehen in den Einstellungen
    f.einst_reiter.setCurrentIndex(f.einst_index["kai"]); app.processEvents()  # … unter „KAI“ (0.1.35)
    yield f, app
    f.tray.hide(); f.hide(); f.deleteLater(); app.processEvents()


def _nicht_gestaucht(f):
    # 0.1.35: Einstellungen → Reiter „KAI“ (Verbindungen, Antwortmodell, Aufgaben mit „Alles anhalten/starten“)
    assert f.einst_reiter.currentIndex() == f.einst_index["kai"]
    for name in ("adresse", "code", "koppeln_knopf", "entfernen_knopf", "modell", "speichern_knopf", "alles_knopf"):
        w = getattr(f, name)
        assert w.height() >= w.minimumSizeHint().height(), f"{name} gestaucht: {w.height()} < {w.minimumSizeHint().height()}"


def test_koppeln_felder_breit_und_lesbar(fenster):
    f, app = fenster
    _nicht_gestaucht(f)
    assert f.adresse.width() >= 350, f"KAI-Adresse zu schmal: {f.adresse.width()}"
    assert f.code.width() == f.adresse.width()


def test_kleines_fenster_scrollt_statt_zu_stauchen(fenster):
    f, app = fenster
    f.resize(560, 480); app.processEvents()
    _nicht_gestaucht(f)


def test_reiter_training_ohne_kopplung(fenster):
    """Reiter „Training“ (0.1.18): ohne Kopplung und ohne Daten ist nur „Einrichten“ möglich, nichts ist gestaucht."""
    f, app = fenster
    reiter = f.centralWidget()
    namen = [reiter.tabText(i) for i in range(reiter.count())]
    assert namen == ["Chat", "Aktivität", "Training", "Aufräumen", "Einstellungen"]
    reiter.setCurrentIndex(2); app.processEvents()
    t = f.training
    assert not t.holen_knopf.isEnabled() and not t.start_knopf.isEnabled() and not t.abbruch_knopf.isEnabled()
    assert "koppeln" in t.daten_text.text()
    for w in (t.einricht_knopf, t.holen_knopf, t.start_knopf, t.quelle):
        assert w.height() >= w.minimumSizeHint().height()


def test_reiter_aufraeumen_ohne_ordner(fenster):
    """Reiter „Aufräumen“ (ab 0.1.34 in Schritten, Klick-Dummy 05.12.2026): ohne Ordner und ohne Modell ist nur „Startordner wählen“
    möglich, der Grund steht neben „Vorschlag erstellen“, nichts ist gestaucht — auch im kleinen Fenster bleibt die Leiste unten
    sichtbar (nur der Inhalt des Schritts scrollt)."""
    f, app = fenster
    reiter = f.centralWidget()
    reiter.setCurrentIndex(3); app.processEvents()
    a = f.aufraeumen
    assert a.ordner_knopf.isEnabled() and not a.start_knopf.isEnabled() and not a.ausfuehren_knopf.isEnabled()
    assert a.o_grund.isVisible() and a.o_grund.text() == "Erst einen Startordner wählen."
    assert not a.abbruch_knopf.isEnabled() and a.auswahl_baum.topLevelItemCount() == 0 and a.baum_leer.isVisible()
    assert [c[0].isVisible() for c in a.schritt_leisten["ordner"].chips] == [True, True, True]
    for w in (a.ordner_knopf, a.start_knopf, a.max_dateien, a.seiten, *a.quelle_knoepfe.values()):
        assert w.height() >= w.minimumSizeHint().height(), w
    f.resize(560, 480); app.processEvents()
    unten = a.start_knopf.mapTo(a, a.start_knopf.rect().bottomLeft()).y()
    assert a.start_knopf.isVisible() and unten <= a.height(), (unten, a.height())
    for c, _nr, _tx in a.schritt_leisten["ordner"].chips:
        assert c.height() >= c.minimumSizeHint().height()


def test_reiter_aufraeumen_postfach(fenster):
    """Quelle „Postfach“: ohne Konto steht Schritt ① Konto mit den Anbieter-Kacheln (auch Gmail) offen, nichts gestaucht — je
    Anbieter die passenden Felder (Outlook: Client-ID statt Passwort, anderer Server: Server und Port)."""
    f, app = fenster
    reiter = f.centralWidget()
    reiter.setCurrentIndex(3); app.processEvents()
    a = f.aufraeumen
    a.quelle_setzen("postfach"); app.processEvents()
    assert a.stapel.currentIndex() == a.seiten_index["konto"] and a.konto_form.isVisible() and not a.konten_karte.isVisible()
    assert not a.start_knopf.isEnabled() and a.konto_form.ok_knopf.isEnabled()
    d = a.konto_form
    assert list(d.kacheln) == ["icloud", "webde", "gmail", "outlook", "anders"]
    for k, pw, cid in (("icloud", True, False), ("webde", True, False), ("gmail", True, False), ("outlook", False, True), ("anders", True, False)):
        d.anbieter_setzen(k); app.processEvents()
        assert d.passwort.isVisible() == pw and d.client_id.isVisible() == cid and d.host.isVisible() == (k == "anders")
        for w in (d.adresse, d.ok_knopf, *([d.passwort] if pw else [d.client_id]), *d.kacheln.values()):
            assert w.height() >= w.minimumSizeHint().height(), (k, w)
    f.resize(560, 480); app.processEvents()
    for w in (d.adresse, d.ok_knopf):
        assert w.height() >= w.minimumSizeHint().height()
    a.schritt_setzen(1); app.processEvents()
    for w in (a.pf_max, a.pf_ungelesen, a.p_start_knopf, *a.pf_tage_knoepfe.values()):
        assert w.height() >= w.minimumSizeHint().height(), w
    a.quelle_setzen("ordner"); app.processEvents()
    assert a.stapel.currentIndex() == a.seiten_index["ordner_auswahl"] and a.schritt_leisten["ordner"].isVisible()
    assert not a.schritt_leisten["postfach"].isVisible()


def test_start_mit_eigenem_chat_modell(tmp_path, monkeypatch):
    """0.1.40 startete nicht (AttributeError 'Fenster' has no attribute 'modellliste'), sobald unter Chat ein eigenes Modell gewählt war:
    die Modellliste fragt beim Aufbau schon nach dem Chat-Modell (Mac mini 10.12.2026). Fenster muss mit dieser Einstellung starten."""
    import json
    monkeypatch.setenv("KAI_KI_ORDNER", str(tmp_path))
    from kai_ki import einstellungen
    monkeypatch.setattr(einstellungen, "ORDNER", tmp_path)
    datei = tmp_path / "einstellungen.json"
    datei.write_text(json.dumps({"chat_modell": "qwen35-27b", "modell": "qwen35-9b"}))
    monkeypatch.setattr(einstellungen, "DATEI", datei)
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    app.setQuitOnLastWindowClosed(False)
    from kai_ki.app import Fenster
    f = Fenster(); f.show(); app.processEvents()
    assert f.chat_modell_key() == "qwen35-9b"   # das eigene Modell liegt nicht auf dem Mac → Modell des KAI-Dienstes
    f.tray.hide(); f.hide(); f.deleteLater(); app.processEvents()
