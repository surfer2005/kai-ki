"""0.1.27 (Peter 2026-12-02, Klick-Dummy https://claude.ai/artifact/7TKBuHUbg7i4PK97y6vAEA): Modelle auf diesem Mac (Erkennung,
Merkliste, Entfernen, Arbeitsspeicher-Regel), Laden im Hintergrund und die Aktivität mit Tokens (bleibt nach Neustart)."""
import os
import sys
import time
from datetime import datetime

import pytest

from kai_ki import aktivitaet, einstellungen, engine, modelle


@pytest.fixture()
def ordner(tmp_path, monkeypatch):
    monkeypatch.setattr(einstellungen, "ORDNER", tmp_path)
    monkeypatch.setattr(einstellungen, "DATEI", tmp_path / "einstellungen.json")
    monkeypatch.setattr(engine, "MODELL_ORDNER", tmp_path / "modelle")
    (tmp_path / "modelle").mkdir()
    return tmp_path


def test_gguf_erkennen_flach_und_hf_ablage(ordner):
    m = ordner / "modelle"
    # flach (ältere llama.cpp): Qwen3.5 9B Q4_K_M + Bildteil
    (m / "unsloth_Qwen3.5-9B-GGUF_Qwen3.5-9B-Q4_K_M.gguf").write_bytes(b"x" * 10)
    (m / "unsloth_Qwen3.5-9B-GGUF_mmproj-F16.gguf").write_bytes(b"x" * 5)
    # Hugging-Face-Ablage (neuere llama.cpp): Qwen3-VL 8B Q4 als Verweis auf die Datei in blobs, Q8 nur halb geladen
    hub = m / "models--Qwen--Qwen3-VL-8B-Instruct-GGUF"; (hub / "blobs").mkdir(parents=True); (hub / "snapshots" / "abc").mkdir(parents=True)
    (hub / "blobs" / "b1").write_bytes(b"y" * 20)
    (hub / "snapshots" / "abc" / "Qwen3VL-8B-Instruct-Q4_K_M.gguf").symlink_to(hub / "blobs" / "b1")
    (hub / "snapshots" / "abc" / "Qwen3VL-8B-Instruct-Q8_0.gguf.downloadInProgress").write_bytes(b"z")
    assert [f.name for f in engine.gguf_dateien("qwen35-9b")] == ["unsloth_Qwen3.5-9B-GGUF_Qwen3.5-9B-Q4_K_M.gguf"]
    assert engine.auf_dem_mac("qwen3vl-8b") and not engine.auf_dem_mac("qwen3vl-8b-q8")
    assert not engine.auf_dem_mac("qwen35-27b") and not engine.auf_dem_mac("qwen35-27b-q8")     # „27b“ ≠ „9b“, Q8 ≠ Q4
    assert modelle.belegt_bytes("llm:qwen3vl-8b") == 20
    # Entfernen: Verweis UND Datei dahinter, der Bildteil bleibt
    assert engine.entfernen("qwen3vl-8b") == 20
    assert not (hub / "blobs" / "b1").exists() and not engine.auf_dem_mac("qwen3vl-8b")
    assert engine.entfernen("qwen35-9b") == 10 and (m / "unsloth_Qwen3.5-9B-GGUF_mmproj-F16.gguf").exists()


def test_merkliste_als_rueckhalt(ordner):
    """Erkennt die Dateisuche ein Modell nicht (andere Ablage), reicht „einmal fertig geladen/gestartet“."""
    assert not engine.auf_dem_mac("qwen35-9b")
    einstellungen.geladen_merken("llm:qwen35-9b")
    assert engine.auf_dem_mac("qwen35-9b") and modelle.auf_dem_mac("llm:qwen35-9b")
    engine.entfernen("qwen35-9b")
    assert not engine.auf_dem_mac("qwen35-9b")
    einstellungen.geladen_merken("whisper"); assert modelle.auf_dem_mac("whisper")
    modelle.entfernen("whisper"); assert "whisper" not in einstellungen.geladen_liste()


def test_herunterladen_nichts_zu_tun_wenn_da(ordner, monkeypatch):
    einstellungen.geladen_merken("llm:qwen35-9b")
    monkeypatch.setattr(engine, "programm_laden", lambda *_a, **_k: pytest.fail("darf nichts starten"))
    engine.herunterladen("qwen35-9b")


def test_mac_mini_modelle_und_arbeitsspeicher():
    """Peter 2026-12-02: die Modelle für den Mac mini (64 GB) gleich anbieten — Größen von Hugging Face."""
    from kai_ki.einstellungen import MODELLE
    assert MODELLE["qwen35-27b"]["hf"] == "unsloth/Qwen3.5-27B-GGUF:Q4_K_M" and MODELLE["qwen35-27b"]["ram"] == 32
    assert MODELLE["qwen35-27b-q8"]["hf"].endswith(":Q8_0") and MODELLE["qwen35-35b-a3b"]["ram"] == 48
    e27 = next(e for e in modelle.eintraege() if e["id"] == "llm:qwen35-27b")
    assert not modelle.passt(e27, 16) and modelle.passt(e27, 64)
    # eigenes Antwort-Modell im Chat neben dem des KAI-Dienstes: auf 16 GB nie, auf 64 GB ja
    assert not modelle.parallel_passt("qwen35-9b", "qwen25vl-3b", 16)
    assert modelle.parallel_passt("qwen35-9b", "qwen35-35b-a3b", 64)
    assert not modelle.parallel_passt("qwen35-35b-a3b", "qwen35-27b-q8", 64)          # 22,9 + 29,5 + 14 > 64
    assert not modelle.parallel_passt("qwen35-9b", "qwen35-27b", None)
    gruppen = [e["gruppe"] for e in modelle.eintraege()]
    assert gruppen.index("Sprechen") > gruppen.index("Antworten") and gruppen[-1] == "Hören"


def test_protokoll_bleibt_nach_neustart(ordner):
    p = aktivitaet.Protokoll()
    p.begonnen("Test:213", "Test", "chat", "Wie viele Meldungen …")
    assert "Test:213" in p.laufend
    p.beendet("Test:213", {"von": "Test", "art": "chat", "ok": True, "dauer_s": 51.59, "tokens_ein": 5039, "tokens_aus": 238, "id": 213})
    assert not p.laufend and p.erledigt[0]["tokens_ein"] == 5039 and p.erledigt[0]["dauer_s"] == 51.6
    p.beendet(None, {"von": "Chat (Mac)", "art": "chat_mac", "ok": False, "fehler": "x" * 999})
    neu = aktivitaet.Protokoll()                     # „Neustart“
    assert [e["von"] for e in neu.erledigt] == ["Chat (Mac)", "Test"] and len(neu.erledigt[0]["fehler"]) == 300
    h = neu.heute()
    assert h == {"anzahl": 2, "tokens_ein": 5039, "tokens_aus": 238, "sekunden": 51.6}
    assert neu.heute(datetime(2020, 1, 1))["anzahl"] == 0


def test_protokoll_hoechstens_500(ordner, monkeypatch):
    monkeypatch.setattr(aktivitaet, "HOECHSTENS", 5)
    p = aktivitaet.Protokoll()
    for i in range(8):
        p.beendet(None, {"von": "Test", "art": "lesen", "ok": True, "id": i})
    assert [e["id"] for e in p.erledigt] == [7, 6, 5, 4, 3] and len(aktivitaet.Protokoll().erledigt) == 5


def test_texte():
    assert aktivitaet.zahl(5039) == "5.039" and aktivitaet.zahl(1234567) == "1.234.567"
    assert aktivitaet.dauer_text(51.59) == "51,6 s" and aktivitaet.dauer_text(125) == "2 min 05 s"
    h = datetime(2026, 12, 2, 9, 0)
    assert aktivitaet.zeit_text("2026-12-02T02:17:54", h) == "02:17:54"
    assert aktivitaet.zeit_text("2026-11-30T13:58:30", h) == "30.11. 13:58:30"


def test_arbeiter_meldet_beginn_und_tokens():
    from kai_ki.arbeiter import Arbeiter

    class Kai:
        def zwischenstand(self, *a):
            return True

        def ergebnis(self, *a, **k):
            pass

    class Eng:
        modell_key = "qwen35-9b"

        def chat(self, n, m, t, beim_schreiben):
            beim_schreiben("…")
            return "Antwort", 5039, 238
    begonnen, erledigt = [], []
    a = Arbeiter(Kai(), Eng(), sprecher=object(), hoerer=object(), quelle="Test", begonnen=begonnen.append, erledigt=erledigt.append)
    a.chatten({"id": 213, "nachrichten": [{"role": "user", "content": "Wie viele Meldungen sind offen?"}]})
    assert begonnen == [{"id": 213, "art": "chat", "text": "Wie viele Meldungen sind offen?", "quelle": "Test"}]
    assert erledigt[0]["tokens_ein"] == 5039 and erledigt[0]["tokens_aus"] == 238 and erledigt[0]["quelle"] == "Test"


# ---------- mit Qt ----------
fenster_nur = pytest.mark.skipif(sys.platform != "darwin" and not os.environ.get("KAI_KI_FENSTER"), reason="nur mit Qt prüfbar")


def _app():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


@fenster_nur
def test_lader_reihe_und_fehler(ordner):
    app = _app()
    from kai_ki.lader import Lader
    import threading
    geladen, los = [], threading.Event()

    def laden(mid, fortschritt, halt):
        los.wait(5)                                  # erst laden, wenn alles angestellt ist
        fortschritt("Download 1,0 von ca. 4,5 GB (22 %)", 22)
        if mid == "kaputt":
            raise RuntimeError("Netz weg")
        geladen.append(mid)
    lader = Lader(laden); fertig = []
    lader.fertig.connect(lambda m, f: fertig.append((m, f)))
    lader.anstellen("qwen-klon"); lader.anstellen("qwen-klon"); lader.anstellen("kaputt")
    assert list(lader.stand) == ["qwen-klon", "kaputt"]          # doppelt wird nicht angestellt
    los.set()
    ende = time.time() + 5
    while len(fertig) < 2 and time.time() < ende:
        app.processEvents(); time.sleep(0.02)
    assert geladen == ["qwen-klon"] and fertig == [("qwen-klon", ""), ("kaputt", "Netz weg")] and not lader.stand



@fenster_nur
def test_lader_anhalten(ordner):
    """Knopf „Anhalten“ (0.1.29): ein wartendes Modell fällt aus der Reihe, ein laufendes bekommt das Halt-Zeichen und meldet
    „abgebrochen“ statt eines Fehlers; danach lädt der Lader das nächste Modell weiter."""
    app = _app()
    from kai_ki.lader import ABGEBROCHEN, Lader
    import threading
    gestartet, geladen = threading.Event(), []

    def laden(mid, fortschritt, halt):
        if mid == "qwen-klon":
            gestartet.set()
            while not halt.is_set():                 # wie _snapshot: prüft das Halt-Zeichen, bricht dann ab
                time.sleep(0.01)
            raise RuntimeError("abgebrochen")
        geladen.append(mid)
    lader = Lader(laden); fertig = []
    lader.fertig.connect(lambda m, f: fertig.append((m, f)))
    lader.anstellen("qwen-klon"); lader.anstellen("qwen-entwurf"); lader.anstellen("whisper")
    assert gestartet.wait(5)
    lader.abbrechen("qwen-entwurf")                   # wartet noch → sofort aus der Reihe
    assert ("qwen-entwurf", ABGEBROCHEN) in fertig and "qwen-entwurf" not in lader.stand and "qwen-entwurf" not in lader.reihe
    lader.abbrechen("qwen-klon")                      # läuft → Halt-Zeichen
    ende = time.time() + 5
    while len(fertig) < 3 and time.time() < ende:
        app.processEvents(); time.sleep(0.02)
    assert fertig == [("qwen-entwurf", ABGEBROCHEN), ("qwen-klon", ABGEBROCHEN), ("whisper", "")]
    assert geladen == ["whisper"] and not lader.stand and not lader._halt
    lader.abbrechen("gibt-es-nicht")                  # unbekannt: nichts passiert
    assert fertig[-1] == ("whisper", "")

@fenster_nur
def test_einstellungen_modelle_und_chat_modell(ordner, monkeypatch):
    """Modell-Liste: Mac-mini-Modelle auf 16 GB nicht ladbar, Laden stellt an, Entfernen nur ohne Benutzer; Chat bietet auf 16 GB nur
    „Wie KAI-Dienst“, auf 64 GB auch ein eigenes geladenes Modell; eine Chat-Antwort landet mit Tokens in der Aktivität."""
    app = _app(); app.setQuitOnLastWindowClosed(False)
    da = {"llm:qwen35-9b", "llm:qwen35-35b-a3b", "chatterbox", "whisper"}
    monkeypatch.setattr(modelle, "auf_dem_mac", lambda mid: mid in da)
    from kai_ki import app as app_modul
    monkeypatch.setattr(app_modul, "ram_gb", lambda: 16)
    f = app_modul.Fenster(); f.show(); app.processEvents()
    try:
        ml = f.modellliste
        assert ml.mac.text() == "Dieser Mac: 16 GB Arbeitsspeicher"
        z27 = ml.zeilen["llm:qwen35-27b"]
        assert z27["aktion"].text() == "braucht ab 32 GB\nArbeitsspeicher" and "llm:qwen35-27b" not in ml.knoepfe
        assert "ab 32 GB" in z27["name"].text() and z27["groesse"].text() == "ca. 17,6 GB"
        assert ml.zeilen["llm:qwen35-9b"]["stand"].text() == "✓ auf dem Mac" and "KAI-Dienst" in ml.zeilen["llm:qwen35-9b"]["wer"].text()
        assert not ml.knoepfe["llm:qwen35-9b"].isEnabled()                    # vom KAI-Dienst und Chat benutzt
        assert ml.knoepfe["whisper"].isEnabled()                                # Mikrofon allein sperrt nicht
        angestellt = []
        monkeypatch.setattr(f.lader, "anstellen", angestellt.append)
        ml.knoepfe["llm:qwen3vl-8b"].click(); assert angestellt == ["llm:qwen3vl-8b"]
        # lädt gerade → Stand + „Anhalten“ statt „Laden“ (0.1.29)
        angehalten = []
        monkeypatch.setattr(f.lader, "abbrechen", angehalten.append)
        f.lader.stand["llm:qwen3vl-8b"] = {"text": "Download 0,4 von ca. 6,1 GB (6 %) · 0,3 MB/s · noch ca. 5 h", "prozent": 6,
                                           "seit": time.time(), "wartet": False}
        ml.zeichnen()
        assert ml.zeilen["llm:qwen3vl-8b"]["stand"].text() == "lädt … 6 %"
        assert ml.knoepfe["llm:qwen3vl-8b"].text() == "Anhalten"
        ml.knoepfe["llm:qwen3vl-8b"].click(); assert angehalten == ["llm:qwen3vl-8b"]
        f.lader.stand.pop("llm:qwen3vl-8b"); ml.zeichnen()
        assert ml.knoepfe["llm:qwen3vl-8b"].text() == "Laden"
        # Chat: auf 16 GB nur „Wie KAI-Dienst“ (35B-A3B gesperrt), dann „Weitere Modelle laden …“
        c = f.chat
        eintraege = [(c.modell_wahl.itemText(i), c.modell_wahl.model().item(i).isEnabled()) for i in range(c.modell_wahl.count())]
        assert eintraege[0] == ("Wie KAI-Dienst (Qwen3.5 9B)", True) and eintraege[-1][0] == "Weitere Modelle laden …"
        assert ("Qwen3.5 35B-A3B (groß, aber schnell) — zu wenig Arbeitsspeicher neben dem KAI-Modell", False) in eintraege
        assert f.chat_modell_key() == "qwen35-9b"
        # auf 64 GB: eigenes Modell wählbar, eigene Engine auf dem zweiten Anschluss
        f.ram = 64; f.auswahlen_fuellen()
        i = c.modell_wahl.findData("qwen35-35b-a3b"); assert c.modell_wahl.model().item(i).isEnabled()
        c.modell_wahl.setCurrentIndex(i); c.modell_wahl.activated.emit(i)
        assert f.cfg["chat_modell"] == "qwen35-35b-a3b" and f.chat_modell_key() == "qwen35-35b-a3b"
        e = f.chat_engine(); assert e.modell_key == "qwen35-35b-a3b" and e.port == app_modul.PORT_CHAT
        # Chat-Antwort → Aktivität mit Tokens
        class Eng:
            modell_key = "qwen35-9b"; modell_name = "Qwen3.5 9B"

            def bereit(self):
                return True

            def chat(self, n, m=1500, t=0.3, beim_schreiben=lambda x: True):
                return ("Antwort", 1200, 80) if m != 30 else ("Titel", 1, 1)
        monkeypatch.setattr(f, "chat_engine", lambda: Eng()); c.engine_holen = lambda: Eng()
        c.eingabe.setPlainText("Was ist eine Pivot-Tabelle?"); c.senden()
        ende = time.time() + 5
        while c.laeuft and time.time() < ende:
            app.processEvents(); time.sleep(0.02)
        letzte = f.protokoll.erledigt[0]
        assert letzte["von"] == "Chat (Mac)" and letzte["tokens_ein"] == 1200 and letzte["tokens_aus"] == 80
        f.aktivitaet.auffrischen()
        assert f.aktivitaet.tabelle.item(0, 1).text() == "Chat (Mac)" and f.aktivitaet.tabelle.item(0, 4).text() == "1.200"
        assert f.aktivitaet.kennzahlen["tokens_ein"].text() == "1.200"
    finally:
        f.tray.hide(); f.hide(); f.deleteLater(); app.processEvents()


def test_snapshot_stand_protokoll_und_stillstand(ordner, monkeypatch):
    """Peter 02.12.: „lädt seit 2 Minuten, aber kein Fortschritt“ — Ausgaben gehen ins Protokoll (keine ungelesene Leitung),
    der Stand nennt „ca. 4,5 GB“ richtig und meldet Stillstand; ein Fehler bringt das Ende des Protokolls mit."""
    import stat
    import threading
    py = ordner / "python-attrappe"
    py.write_text("#!/bin/sh\nmkdir -p \"$HF_HOME/hub\"\necho \"lade $3\"\nsleep 2.5\n"
                  "[ \"$3\" = kaputt ] && { echo 'HTTP 404 nicht gefunden'; exit 3; }\nexit 0\n")
    py.chmod(py.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setattr(modelle, "STILL_S", 1)
    staende = []
    log = ordner / "laden.log"
    modelle._snapshot(py, ordner / "hf", "mlx-community/x", lambda t, p: staende.append(t), 4.5, threading.Event(), log)
    assert staende and staende[0].startswith("Download 0,0 von ca. 4,5 GB (0 %)")
    assert any("kein Fortschritt" in t and "laden.log" in t for t in staende)
    assert "lade mlx-community/x" in log.read_text()
    with pytest.raises(RuntimeError, match="(?s)Code 3.*HTTP 404"):
        modelle._snapshot(py, ordner / "hf", "kaputt", lambda t, p: None, 4.5, threading.Event(), log)
