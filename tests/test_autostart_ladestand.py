"""0.1.38 (Peter 2026-12-09): „Beim Anmelden starten“ (LaunchAgent) und Ladeanzeige nur für das eigene Modell — ein gleichzeitiger
Download eines anderen Modells in denselben Ordner (Qwen3.5 27B Q8) zeigte „Download 27,5 von ca. 6,6 GB“, obwohl Qwen3.5 9B längst da war."""
import os
import plistlib
import sys
from pathlib import Path

import pytest


# ---------- Ladestand ----------

@pytest.fixture()
def ordner(tmp_path, monkeypatch):
    from kai_ki import engine
    monkeypatch.setattr(engine, "MODELL_ORDNER", tmp_path)
    return tmp_path


def _datei(p: Path, groesse: int) -> Path:
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "wb") as f:
        f.truncate(groesse)                 # dünn angelegt, belegt keinen Platz
    return p


def test_fremder_download_zaehlt_nicht(ordner):
    from kai_ki.engine import modell_bytes, start_stand, gguf_dateien
    # eigenes Modell (Qwen3.5 9B Q4_K_M) vollständig da, samt Bildteil
    _datei(ordner / "unsloth_Qwen3.5-9B-GGUF_Qwen3.5-9B-Q4_K_M.gguf", 5_700_000_000)
    _datei(ordner / "unsloth_Qwen3.5-9B-GGUF_mmproj-F16.gguf", 900_000_000)
    eigen = modell_bytes("qwen35-9b")
    assert eigen == 6_600_000_000
    # gleichzeitig lädt unter „Modelle auf diesem Mac“ das 27B Q8 in denselben Ordner
    _datei(ordner / "unsloth_Qwen3.5-27B-GGUF_Qwen3.5-27B-Q8_0.gguf.downloadInProgress", 27_500_000_000)
    _datei(ordner / "unsloth_Qwen3.5-27B-GGUF_mmproj-F16.gguf", 1_000_000_000)
    # auch eine andere Stufe desselben Modells zählt nicht
    _datei(ordner / "unsloth_Qwen3.5-9B-GGUF_Qwen3.5-9B-Q8_0.gguf.downloadInProgress", 3_000_000_000)
    assert modell_bytes("qwen35-9b") == eigen
    assert gguf_dateien("qwen35-9b")
    # Modell lag schon da → keine Download-Anzeige, auch wenn sich der Ordner ändert
    assert start_stand(modell_bytes("qwen35-9b"), 6_600_000_000, True, True, 5) == ("Modell wird vorbereitet …", 0)
    text, pz = start_stand(modell_bytes("qwen35-9b"), 6_600_000_000, True, True, 60)
    assert text == "Modell wird in den Arbeitsspeicher geladen …" and "Download" not in text


def test_eigener_download_zaehlt(ordner):
    from kai_ki.engine import modell_bytes, start_stand
    _datei(ordner / "unsloth_Qwen3.5-27B-GGUF_Qwen3.5-27B-Q8_0.gguf.downloadInProgress", 27_500_000_000)
    _datei(ordner / "unsloth_Qwen3.5-9B-GGUF_Qwen3.5-9B-Q4_K_M.gguf.downloadInProgress", 3_300_000_000)
    assert modell_bytes("qwen35-9b") == 3_300_000_000
    assert start_stand(modell_bytes("qwen35-9b"), 6_600_000_000, False, True, 10) == ("Download 3,3 von ca. 6,6 GB (50 %)", 50)


def test_prozent_nie_ueber_eigene_groesse():
    from kai_ki.engine import ladestand
    text, pz = ladestand(27_500_000_000, 6_600_000_000, True, 10)
    assert text.startswith("Download 6,6 von ca. 6,6 GB (99 %)") and pz == 99


# ---------- Autostart ----------

def test_autostart_an_aus(tmp_path):
    from kai_ki import autostart
    assert not autostart.ist_an(tmp_path)                                  # Vorgabe aus
    app = Path("/Applications/KAI KI.app")
    autostart.setzen(True, tmp_path, app)
    datei = tmp_path / "Library" / "LaunchAgents" / "de.bsb.kai-ki.plist"
    assert autostart.ist_an(tmp_path) and datei.is_file()
    with open(datei, "rb") as f:
        d = plistlib.load(f)
    assert d["Label"] == "de.bsb.kai-ki" and d["RunAtLoad"] is True
    assert d["ProgramArguments"] == ["/usr/bin/open", "-a", "/Applications/KAI KI.app"]
    assert autostart.nachziehen(tmp_path, app) is False                    # gleicher Ort → nichts tun
    assert autostart.nachziehen(tmp_path, Path("/Users/x/Downloads/KAI KI.app")) is True
    with open(datei, "rb") as f:
        assert plistlib.load(f)["ProgramArguments"][-1] == "/Users/x/Downloads/KAI KI.app"
    autostart.setzen(False, tmp_path)
    assert not autostart.ist_an(tmp_path) and not datei.exists()
    assert autostart.nachziehen(tmp_path, app) is False                    # aus bleibt aus
    autostart.setzen(False, tmp_path)                                      # zweimal aus geht


def test_app_pfad():
    from kai_ki import autostart
    assert autostart.app_pfad("/Applications/KAI KI.app/Contents/MacOS/KAI KI", True) == Path("/Applications/KAI KI.app")
    assert autostart.app_pfad("/Users/a/Desktop/KAI KI.app/Contents/MacOS/KAI KI", True) == Path("/Users/a/Desktop/KAI KI.app")
    assert autostart.app_pfad("/usr/bin/python3", False) == Path("/Applications/KAI KI.app")


def test_heim_aus_umgebung(tmp_path, monkeypatch):
    from kai_ki import autostart
    monkeypatch.setenv("KAI_KI_HEIM", str(tmp_path))
    assert autostart.plist_pfad() == tmp_path / "Library" / "LaunchAgents" / "de.bsb.kai-ki.plist"


@pytest.mark.skipif(sys.platform != "darwin" and not os.environ.get("KAI_KI_FENSTER"), reason="Fenster nur mit Qt prüfbar")
def test_schalter_in_allgemein(tmp_path, monkeypatch):
    monkeypatch.setenv("KAI_KI_HEIM", str(tmp_path))
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from kai_ki.app import AutostartGruppe
    from kai_ki import autostart
    g = AutostartGruppe()
    assert not g.schalter.isChecked() and "Aus" in g.text.text()
    assert "Automatisch anmelden" in g.hinweis.text() and "Nach Stromausfall automatisch starten" in g.hinweis.text()
    g.schalter.setChecked(True)
    assert autostart.ist_an() and "An" in g.text.text()
    g.schalter.setChecked(False)
    assert not autostart.ist_an()
