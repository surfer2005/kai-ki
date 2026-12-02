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
    monkeypatch.setenv("KAI_KI_ORDNER", str(tmp_path))
    from kai_ki import einstellungen
    monkeypatch.setattr(einstellungen, "ORDNER", tmp_path)
    monkeypatch.setattr(einstellungen, "DATEI", tmp_path / "einstellungen.json")
    from kai_ki.app import Fenster
    f = Fenster(); f.show(); app.processEvents()
    try:
        r = f.centralWidget()
        assert [r.tabText(i) for i in range(r.count())] == ["Gerät", "Chat", "Training", "Aufräumen"]
        r.setCurrentIndex(1); app.processEvents()
        assert r.currentIndex() == 1 and r.stapel.currentIndex() == 1
        # Umschalten über die Leiste speichert den Modus und färbt sofort um
        r.modus_knoepfe["dunkel"].click(); app.processEvents()
        assert f.cfg["aussehen"] == "dunkel" and einstellungen.laden()["aussehen"] == "dunkel"
        assert r.modus_knoepfe["dunkel"].property("an") is True and r.modus_knoepfe["hell"].property("an") is False
        assert app.palette().color(app.palette().ColorRole.Window).name().upper() == "#101613"
        r.modus_knoepfe["hell"].click(); app.processEvents()
        assert f.cfg["aussehen"] == "hell"
        # Sprechen: Qwen3-TTS wählen → eingebaute Stimme wählbar, beides gespeichert
        assert not f.stimme_wahl.isEnabled()
        f.sprecher_wahl.setCurrentIndex(f.sprecher_wahl.findData("qwen3")); app.processEvents()
        assert f.cfg["sprecher_modell"] == "qwen3" and f.stimme_wahl.isEnabled() and "Qwen3-TTS" in f.sprecher_hilfe.text()
        f.stimme_wahl.setCurrentIndex(f.stimme_wahl.findData("weiblich")); app.processEvents()
        assert einstellungen.laden()["sprecher_stimme"] == "weiblich"
        assert f.sprecher_holen().modell() == "qwen3"
    finally:
        f.tray.hide(); f.hide(); f.deleteLater(); app.processEvents()
