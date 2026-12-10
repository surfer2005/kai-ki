"""Kein Text abgeschnitten (Peter 2026-12-10: „die Höhe der Kästen, wo das Modell ist, sind einfach zu klein … generell die Größen prüfen“).
Geprüft in allen Reitern der Einstellungen und in mehreren Fensterbreiten: jeder sichtbare, umbrechende Text bekommt mindestens die
Höhe, die er bei seiner Breite braucht (QLabel.heightForWidth)."""
import os
import sys

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "darwin" and not os.environ.get("KAI_KI_FENSTER"), reason="Fensteraufbau nur im macOS-Stil prüfbar")


def abgeschnitten(f, app):
    from PySide6.QtWidgets import QLabel
    raus = []
    for lab in f.findChildren(QLabel):
        if not lab.isVisible() or not lab.wordWrap() or not lab.text().strip():
            continue
        brauch = lab.heightForWidth(lab.width())
        if brauch > 0 and lab.height() + 2 < brauch:
            raus.append((lab.text()[:60], lab.width(), lab.height(), brauch))
    return raus


@pytest.mark.parametrize("breite", [900, 1100, 1300])
def test_kein_text_abgeschnitten(tmp_path, monkeypatch, breite):
    monkeypatch.setenv("KAI_KI_ORDNER", str(tmp_path))
    from kai_ki import einstellungen
    monkeypatch.setattr(einstellungen, "ORDNER", tmp_path)
    monkeypatch.setattr(einstellungen, "DATEI", tmp_path / "einstellungen.json")
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    app.setQuitOnLastWindowClosed(False)
    from kai_ki.app import Fenster
    f = Fenster(); f.resize(breite, 800); f.show(); app.processEvents()
    f.reiter.setCurrentIndex(f.einstellungen_index); app.processEvents()
    fehler = {}
    for i in range(f.reiter.count()):
        f.reiter.setCurrentIndex(i)
        for _ in range(3): app.processEvents()
        r = abgeschnitten(f, app)
        if r: fehler[f'reiter{i}'] = r
    f.reiter.setCurrentIndex(f.einstellungen_index); app.processEvents()
    for name, idx in f.einst_index.items():
        f.einst_reiter.setCurrentIndex(idx)
        for _ in range(3): app.processEvents()
        r = abgeschnitten(f, app)
        if r: fehler[name] = r
    f.tray.hide(); f.hide(); f.deleteLater(); app.processEvents()
    assert not fehler, fehler
