"""Aussehen (0.1.25, Peter 2026-12-02: „optisch schöner, ähnlich der Claude-App … auch den Hell-/Dunkel-Modus“): KAI-Farben,
drei Modi, Umschalten wirkt sofort, Töne statt fester Farben, Seitenleiste mit gleicher Reiter-Schnittstelle. Läuft mit Qt
„offscreen“ auf jedem Rechner."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtWidgets = pytest.importorskip("PySide6.QtWidgets")

from kai_ki import aussehen  # noqa: E402


@pytest.fixture()
def app():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def test_farben_wie_kai_und_beide_modi_vollstaendig():
    assert aussehen.FARBEN["hell"]["primaer"] == "#1F6E5C" and aussehen.FARBEN["dunkel"]["primaer"] == "#54BC9F"
    assert aussehen.FARBEN["hell"]["bg"] == "#F3F1EA" and aussehen.FARBEN["dunkel"]["bg"] == "#101613"
    assert set(aussehen.FARBEN["hell"]) == set(aussehen.FARBEN["dunkel"])


def test_umschalten_hell_dunkel(app):
    assert aussehen.anwenden(app, "dunkel") == "dunkel"
    assert app.palette().color(app.palette().ColorRole.Window).name().upper() == "#101613"
    assert "#54BC9F" in app.styleSheet()
    assert aussehen.anwenden(app, "hell") == "hell"
    assert app.palette().color(app.palette().ColorRole.Window).name().upper() == "#F3F1EA"
    assert aussehen.aktuell() == {"modus": "hell", "name": "hell"}
    assert aussehen.anwenden(app, "quatsch") in ("hell", "dunkel")      # Unbekanntes → „wie macOS“
    assert aussehen.aktuell()["modus"] == "system"


def test_ton_statt_fester_farbe(app):
    lab = QtWidgets.QLabel("x")
    aussehen.ton(lab, "#b3412f")
    assert lab.property("ton") == "rot" and lab.styleSheet() == ""
    aussehen.ton(lab, "#666")
    assert lab.property("ton") == "leise"
    aussehen.ton(lab, "gruen")
    assert lab.property("ton") == "gruen"


def test_symbole_in_beiden_modi(app):
    for modus in ("hell", "dunkel"):
        aussehen.anwenden(app, modus)
        for name in aussehen.SYMBOLE:
            assert not aussehen.symbol(name).isNull(), (modus, name)


def test_seitenleiste_wie_reiter(app, tmp_path, monkeypatch):
    """0.1.27 (Klick-Dummy): Chat · Aktivität · Training · Aufräumen, ganz unten Einstellungen; KAI-Dienst wirkt erst mit „Speichern“;
    Wischen über ein Auswahlfeld ändert nichts."""
    monkeypatch.setenv("KAI_KI_ORDNER", str(tmp_path))
    from kai_ki import einstellungen, modelle
    monkeypatch.setattr(einstellungen, "ORDNER", tmp_path)
    monkeypatch.setattr(einstellungen, "DATEI", tmp_path / "einstellungen.json")
    monkeypatch.setattr(modelle, "auf_dem_mac", lambda mid: mid in ("chatterbox", "qwen-klon", "qwen-entwurf", "whisper", "llm:qwen35-9b"))
    from kai_ki.app import Fenster
    f = Fenster(); f.show(); app.processEvents()
    try:
        r = f.centralWidget()
        assert [r.tabText(i) for i in range(r.count())] == ["Chat", "Aktivität", "Training", "Aufräumen", "Einstellungen"]
        assert r.currentIndex() == 0
        r.setCurrentIndex(f.einstellungen_index); app.processEvents()
        assert r.stapel.currentIndex() == 4 and r.nav_unten.currentRow() == 0 and r.nav.currentRow() == -1
        r.setCurrentIndex(1); app.processEvents()
        assert r.stapel.currentIndex() == 1 and r.nav.currentRow() == 1 and r.nav_unten.currentRow() == -1
        # Umschalten über die Leiste speichert den Modus und färbt sofort um
        r.modus_knoepfe["dunkel"].click(); app.processEvents()
        assert f.cfg["aussehen"] == "dunkel" and einstellungen.laden()["aussehen"] == "dunkel"
        assert r.modus_knoepfe["dunkel"].property("an") is True and r.modus_knoepfe["hell"].property("an") is False
        assert app.palette().color(app.palette().ColorRole.Window).name().upper() == "#101613"
        r.modus_knoepfe["hell"].click(); app.processEvents()
        assert f.cfg["aussehen"] == "hell"
        # KAI-Dienst: nur Geladenes zur Wahl (+ „Weitere … laden“), wirkt erst mit „Speichern“
        modelle_text = [f.modell.itemText(i) for i in range(f.modell.count())]
        assert modelle_text[0].startswith("Qwen3.5 9B") and modelle_text[-1] == "Weitere Modelle laden …" and len(modelle_text) == 2
        assert not f.speichern_knopf.isEnabled() and f.speichern_knopf.text() == "✓ Gespeichert"
        i = f.sprecher_wahl.findData("qwen3"); f.sprecher_wahl.setCurrentIndex(i); f.sprecher_wahl.activated.emit(i)
        j = f.stimme_wahl.findData("weiblich"); f.stimme_wahl.setCurrentIndex(j); f.stimme_wahl.activated.emit(j); app.processEvents()
        assert f.cfg.get("sprecher_modell", "chatterbox") == "chatterbox"          # noch nicht gespeichert
        assert f.speichern_knopf.isEnabled() and f.gespeichert.text() == "Nicht gespeichert" and f.stimme_wahl.isEnabled()
        f.speichern_knopf.click(); app.processEvents()
        assert einstellungen.laden()["sprecher_modell"] == "qwen3" and einstellungen.laden()["sprecher_stimme"] == "weiblich"
        assert not f.speichern_knopf.isEnabled() and f.sprecher_holen().modell() == "qwen3"
        # „Weitere Sprecher laden …“ führt zu Einstellungen → Modelle
        r.setCurrentIndex(0); k = f.sprecher_wahl.findData(f.WEITERE); f.sprecher_wahl.setCurrentIndex(k); f.sprecher_wahl.activated.emit(k)
        app.processEvents()
        assert r.currentIndex() == f.einstellungen_index and f.sprecher_wahl.currentData() == "qwen3"
        # Wischen über ein Auswahlfeld ändert nichts (02.12.: so wurde das KAI-Modell versehentlich umgestellt)
        from PySide6.QtCore import QPoint, QPointF, Qt
        from PySide6.QtGui import QWheelEvent
        vorher = f.sprecher_wahl.currentIndex()
        ev = QWheelEvent(QPointF(5, 5), QPointF(5, 5), QPoint(0, 0), QPoint(0, -120), Qt.NoButton, Qt.NoModifier, Qt.NoScrollPhase, False)
        app.sendEvent(f.sprecher_wahl, ev); app.processEvents()
        assert f.sprecher_wahl.currentIndex() == vorher
    finally:
        f.tray.hide(); f.hide(); f.deleteLater(); app.processEvents()
