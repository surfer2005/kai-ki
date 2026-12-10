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


def _duenn(p, groesse):
    """Datei in genau der Größe anlegen, ohne Platz zu belegen (dünn)."""
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "wb") as f:
        f.truncate(groesse)
    return p


def _soll(key, datei):
    from kai_ki.pruefung import QUELLEN
    return QUELLEN[key]["dateien"][datei][1]


def test_gguf_erkennen_flach_und_hf_ablage(ordner):
    """0.1.40: erkannt werden genau die hinterlegten Dateien (Name + Ablage) in voller Größe — flach oder Hugging-Face-Ablage."""
    m = ordner / "modelle"
    # flach (ältere llama.cpp): Qwen3.5 9B Q4_K_M + Bildteil
    _duenn(m / "unsloth_Qwen3.5-9B-GGUF_Qwen3.5-9B-Q4_K_M.gguf", _soll("qwen35-9b", "Qwen3.5-9B-Q4_K_M.gguf"))
    _duenn(m / "unsloth_Qwen3.5-9B-GGUF_mmproj-F16.gguf", _soll("qwen35-9b", "mmproj-F16.gguf"))
    # Hugging-Face-Ablage (neuere llama.cpp): Qwen3-VL 8B Q4 als Verweis auf die Datei in blobs, Q8 nur halb geladen
    hub = m / "models--Qwen--Qwen3-VL-8B-Instruct-GGUF"; (hub / "snapshots" / "abc").mkdir(parents=True)
    q4 = _soll("qwen3vl-8b", "Qwen3VL-8B-Instruct-Q4_K_M.gguf")
    _duenn(hub / "blobs" / "b1", q4)
    _duenn(hub / "blobs" / "b2", _soll("qwen3vl-8b", "mmproj-Qwen3VL-8B-Instruct-Q8_0.gguf"))
    (hub / "snapshots" / "abc" / "Qwen3VL-8B-Instruct-Q4_K_M.gguf").symlink_to(hub / "blobs" / "b1")
    (hub / "snapshots" / "abc" / "mmproj-Qwen3VL-8B-Instruct-Q8_0.gguf").symlink_to(hub / "blobs" / "b2")
    (hub / "snapshots" / "abc" / "Qwen3VL-8B-Instruct-Q8_0.gguf.downloadInProgress").write_bytes(b"z")
    assert [f.name for f in engine.gguf_dateien("qwen35-9b")] == ["unsloth_Qwen3.5-9B-GGUF_Qwen3.5-9B-Q4_K_M.gguf"]
    assert engine.auf_dem_mac("qwen35-9b")
    assert engine.auf_dem_mac("qwen3vl-8b") and not engine.auf_dem_mac("qwen3vl-8b-q8")
    assert not engine.auf_dem_mac("qwen35-27b") and not engine.auf_dem_mac("qwen35-27b-q8")     # „27b“ ≠ „9b“, Q8 ≠ Q4
    assert modelle.belegt_bytes("llm:qwen3vl-8b") == q4
    # zu klein (abgebrochen o. ä.) = nicht auf dem Mac
    _duenn(m / "unsloth_Qwen3.5-27B-GGUF_Qwen3.5-27B-Q4_K_M.gguf", 10)
    _duenn(m / "unsloth_Qwen3.5-27B-GGUF_mmproj-F16.gguf", _soll("qwen35-27b", "mmproj-F16.gguf"))
    assert not engine.auf_dem_mac("qwen35-27b")
    # Entfernen: Verweis UND Datei dahinter, der Bildteil bleibt
    assert engine.entfernen("qwen3vl-8b") == q4
    assert not (hub / "blobs" / "b1").exists() and not engine.auf_dem_mac("qwen3vl-8b")
    assert engine.entfernen("qwen35-9b") == _soll("qwen35-9b", "Qwen3.5-9B-Q4_K_M.gguf")
    assert (m / "unsloth_Qwen3.5-9B-GGUF_mmproj-F16.gguf").exists()


def test_merkliste_reicht_nicht_mehr(ordner):
    """0.1.40: „einmal geladen“ allein heißt nicht mehr „auf dem Mac“ — es zählen die hinterlegten Dateien (der Start prüft sie)."""
    assert not engine.auf_dem_mac("qwen35-9b")
    einstellungen.geladen_merken("llm:qwen35-9b")
    assert not engine.auf_dem_mac("qwen35-9b") and not modelle.auf_dem_mac("llm:qwen35-9b")
    engine.entfernen("qwen35-9b")
    assert "llm:qwen35-9b" not in einstellungen.geladen_liste()
    einstellungen.geladen_merken("whisper"); assert modelle.auf_dem_mac("whisper")
    modelle.entfernen("whisper"); assert "whisper" not in einstellungen.geladen_liste()


def test_herunterladen_nichts_zu_tun_wenn_da(ordner, monkeypatch):
    m = ordner / "modelle"
    for d, (_sha, groesse) in __import__("kai_ki.pruefung", fromlist=["x"]).QUELLEN["qwen35-9b"]["dateien"].items():
        _duenn(m / ("unsloth_Qwen3.5-9B-GGUF_" + d), groesse)
    monkeypatch.setattr(engine, "datei_laden", lambda *_a, **_k: pytest.fail("darf nichts laden"))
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
    # 0.1.35 (Klick-Dummy Version 8): nach Zweck gruppiert — Antworten · Vorlesen · Mikrofon · Nicht mehr benutzt
    gruppen = list(dict.fromkeys(e["gruppe"] for e in modelle.eintraege()))
    assert gruppen == ["Antworten", "Vorlesen", "Mikrofon", "Nicht mehr benutzt"]
    namen = {e["id"]: e["name"] for e in modelle.eintraege()}
    assert namen["qwen-klon"] == "Qwen3-TTS" and namen["qwen-entwurf"] == "Qwen3-TTS Stimmentwurf" and namen["whisper"] == "Whisper"
    cb = next(e for e in modelle.eintraege() if e["id"] == "chatterbox")
    assert cb["gruppe"] == "Nicht mehr benutzt" and cb.get("nur_entfernen")
    assert "nur einmal nötig" in modelle.ZWECK["qwen-entwurf"] and "danach entfernbar" in modelle.ZWECK["qwen-entwurf"]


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
    assert h == {"anzahl": 2, "tokens_ein": 5039, "tokens_aus": 238, "sekunden": 51.6, "ton_s": 0}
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

        def chat(self, n, m, t, beim_schreiben, zaehler=None):
            zaehler and zaehler({"ein": 5039, "gelesen": 5039, "aus": 12, "je_s": 14.2})
            beim_schreiben("…")
            return "Antwort", 5039, 238
    begonnen, erledigt = [], []
    a = Arbeiter(Kai(), Eng(), sprecher=object(), hoerer=object(), quelle="Test", begonnen=begonnen.append, erledigt=erledigt.append)
    a.chatten({"id": 213, "nachrichten": [{"role": "user", "content": "Wie viele Meldungen sind offen?"}]})
    assert begonnen == [{"id": 213, "art": "chat", "text": "Wie viele Meldungen sind offen?", "quelle": "Test", "modell": "qwen35-9b"}]
    assert erledigt[0]["tokens_ein"] == 5039 and erledigt[0]["tokens_aus"] == 238 and erledigt[0]["quelle"] == "Test"
    assert erledigt[0]["je_s"] == 14.2


def test_arbeiter_zaehlt_live():
    """0.1.30: der Zählerstand geht während des Rechnens unter dem Schlüssel der Aktivität („<quelle>:<id>“) hinaus."""
    from kai_ki.arbeiter import Arbeiter

    class Kai:
        def zwischenstand(self, *a):
            return True

        def ergebnis(self, *a, **k):
            pass

    class Eng:
        modell_key = "qwen35-9b"

        def chat(self, n, m, t, beim_schreiben, zaehler=None):
            zaehler({"ein": 3412, "gelesen": 1024, "aus": 0, "je_s": 0.0})
            zaehler({"ein": 3412, "gelesen": 3412, "aus": 87, "je_s": 14.2})
            return "Antwort", 3412, 87
    stand = []
    a = Arbeiter(Kai(), Eng(), sprecher=object(), hoerer=object(), quelle="Test", zaehlen=lambda k, live: stand.append((k, live["aus"])))
    a.chatten({"id": 9, "nachrichten": [{"role": "user", "content": "Hallo"}]})
    assert stand == [("Test:9", 0), ("Test:9", 87)]


def test_engine_zaehlt_aus_dem_strom(monkeypatch):
    """Stream von llama-server: erst prompt_progress (liest), dann timings je Token, am Ende usage — und ohne diese Felder
    (ältere llama.cpp) wird je Textstück gezählt."""
    import json as js
    from kai_ki import engine

    class Antwort:
        status_code, encoding = 200, None

        def __init__(self, stuecke):
            self.zeilen = ["data: " + js.dumps(x) for x in stuecke] + ["data: [DONE]"]

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def iter_lines(self, decode_unicode=True):
            return iter(self.zeilen)
    neu = [{"choices": [], "prompt_progress": {"total": 3412, "cache": 0, "processed": 1024, "time_ms": 900}},
           {"choices": [], "prompt_progress": {"total": 3412, "cache": 0, "processed": 3412, "time_ms": 2800}},
           {"choices": [{"delta": {"content": "Es "}}], "timings": {"prompt_n": 3412, "predicted_n": 1, "predicted_per_second": 11.0}},
           {"choices": [{"delta": {"content": "sind 12."}}], "timings": {"prompt_n": 3412, "predicted_n": 2, "predicted_per_second": 14.24}},
           {"choices": [], "usage": {"prompt_tokens": 3412, "completion_tokens": 2}}]
    alt = [{"choices": [{"delta": {"content": "Es "}}]}, {"choices": [{"delta": {"content": "sind 12."}}]}]
    gesendet = []
    for stuecke, erwartet in ((neu, (3412, 2)), (alt, (0, 2))):
        monkeypatch.setattr(engine.requests, "post", lambda url, json=None, stream=False, timeout=None, s=stuecke: (gesendet.append(json), Antwort(s))[1])
        e = engine.Engine("qwen35-9b"); live = []
        text, ein, aus = e.chat([{"role": "user", "content": "?"}], zaehler=live.append)
        assert text == "Es sind 12." and (ein, aus) == erwartet
        if stuecke is neu:
            assert [(x["gelesen"], x["aus"]) for x in live][:3] == [(1024, 0), (3412, 0), (3412, 1)]
            assert live[-1] == {"ein": 3412, "gelesen": 3412, "aus": 2, "je_s": 14.2}
        else:
            assert live[-1]["aus"] == 2
    assert gesendet[0]["timings_per_token"] and gesendet[0]["return_progress"] and gesendet[0]["stream"]


def test_live_text_und_token_uebersicht():
    from datetime import datetime
    h = datetime(2026, 12, 2, 12, 0)
    assert aktivitaet.live_text(None) == ""
    assert aktivitaet.live_text({"ein": 3412, "gelesen": 1024, "aus": 0}) == "liest 1.024 von 3.412 Tokens"
    assert aktivitaet.live_text({"ein": 3412, "gelesen": 3412, "aus": 87, "je_s": 14.2}) == "3.412 Tokens hinein · 87 heraus · 14,2 Tokens/s"
    erledigt = [
        {"zeit": "2026-12-02T10:00:00", "von": "Test", "art": "chat", "ok": True, "dauer_s": 20, "tokens_ein": 3000, "tokens_aus": 200, "je_s": 14.0},
        {"zeit": "2026-12-02T09:00:00", "von": "Test", "art": "chat", "ok": True, "dauer_s": 40, "tokens_ein": 5000, "tokens_aus": 400, "je_s": 12.0},
        {"zeit": "2026-12-02T08:00:00", "von": "Test", "art": "sprechen", "ok": True, "dauer_s": 9, "tokens_ein": 0, "tokens_aus": 0, "ton_s": 6.7},
        {"zeit": "2026-12-01T17:00:00", "von": "Produktion", "art": "lesen", "ok": True, "dauer_s": 120, "tokens_ein": 2500, "tokens_aus": 600},
        {"zeit": "2026-12-01T16:00:00", "von": "Produktion", "art": "lesen", "ok": False, "dauer_s": 3, "tokens_ein": 0, "tokens_aus": 0}]
    u = aktivitaet.token_uebersicht(erledigt)
    assert [(t["tag"], t["anzahl"], t["ein"], t["aus"]) for t in u["je_tag"]] == [("2026-12-02", 2, 8000, 600), ("2026-12-01", 1, 2500, 600)]
    assert u["je_tag"][0]["je_s"] == 13.0 and u["je_tag"][1]["je_s"] == 5.0      # ohne Messung: heraus je Sekunde Rechenzeit
    assert [(a["art"], a["von"], a["anzahl"], a["ein_max"]) for a in u["je_art"]] == [("chat", "Test", 2, 5000), ("lesen", "Produktion", 1, 2500)]
    assert u["gesamt"]["anzahl"] == 3 and u["gesamt"]["ein"] == 10500
    assert aktivitaet.tag_text("2026-12-02", h) == "heute" and aktivitaet.tag_text("2026-12-01", h) == "gestern"
    assert aktivitaet.tag_text("2026-11-30", h) == "Mo 30.11."


def test_tempo_markierungen():
    """0.1.31: deutlich langsamer (< 70 %) als der Median der Aufträge davor (gleiche Art, gleiches Modell) → markiert."""
    e = lambda je, art="chat", modell="qwen35-9b": {"ok": True, "art": art, "modell": modell, "je_s": je}  # noqa: E731
    liste = [e(8.0), e(14.0), e(13.0, modell="qwen35-27b"), e(14.2), e(13.6), e(12.9), e(9.5, art="lesen")]
    assert aktivitaet.ueblich_tempo(liste[1:], "chat", "qwen35-9b") == 13.8
    assert aktivitaet.tempo_markierungen(liste) == {0: 13.8}
    assert aktivitaet.ueblich_tempo(liste[4:], "chat", "qwen35-9b") is None        # unter drei Messungen: kein „üblich“


def test_rechner_zerlegen():
    from kai_ki import rechner
    vm = ("Mach Virtual Memory Statistics: (page size of 16384 bytes)\nPages free:  12000.\nPages active:  300000.\n"
          "Pages inactive:  250000.\nPages wired down:  150000.\nPages occupied by compressor:  100000.\n")
    assert rechner.vm_stat_lesen(vm) == 550000 * 16384
    assert rechner.swap_lesen("total = 2048.00M  used = 1162.25M  free = 885.75M  (encrypted)") == int(1162.25 * 1024 ** 2)
    assert rechner.groesse_bytes("5321M+") == 5321 * 1024 ** 2 and rechner.groesse_bytes("1.5G") == int(1.5 * 1024 ** 3)
    batt = "Now drawing from 'Battery Power'\n -InternalBattery-0 (id=1234)\t54%; discharging; 3:12 remaining present: true\n"
    assert rechner.strom_lesen(batt, " lowpowermode         1\n") == {"quelle": "Akku", "prozent": 54, "laedt": False, "sparmodus": True}
    netz = "Now drawing from 'AC Power'\n -InternalBattery-0 (id=1234)\t87%; charging; 0:40 remaining present: true\n"
    assert rechner.strom_lesen(netz) == {"quelle": "Netzteil", "prozent": 87, "laedt": True, "sparmodus": False}
    assert rechner.strom_lesen("Now drawing from 'AC Power'\n") == {"quelle": "Netzteil", "prozent": None, "laedt": False, "sparmodus": False}
    assert rechner.waerme_aus_pmset("Note: No thermal warning level has been recorded\n") == 0
    assert rechner.waerme_aus_pmset("CPU_Scheduler_Limit \t= 100\nCPU_Available_CPUs \t= 8\nCPU_Speed_Limit \t= 70\n") == 2
    top = "Processes: 512 total\nPID    MEM\n4711   6210M+\n4712   812M\n"
    assert rechner.top_lesen(top) == {4711: 6210 * 1024 ** 2, 4712: 812 * 1024 ** 2}
    assert rechner.etime_sekunden("02:10:00") == 7800 and rechner.etime_sekunden("1-00:00:05") == 86405 and rechner.etime_sekunden("05:07") == 307
    assert rechner.gb(int(9.8 * 1024 ** 3)) == "9,8 GB" and rechner.gb(640 * 1024 ** 2) == "640 MB"
    assert rechner.seit_text(30) == "seit eben" and rechner.seit_text(7800) == "seit 2 h 10 min"


def test_kai_merkt_kontakt_fehler_und_wartende(monkeypatch):
    from kai_ki import kai as kai_modul

    class R:
        def __init__(self, code, daten):
            self.status_code, self._d = code, daten

        def json(self):
            return self._d
    k = kai_modul.Kai("https://kai-bsb.de/test", "geheim")
    monkeypatch.setattr(k.s, "post", lambda *a, **kw: R(200, {"ok": True, "offen": 3}))
    k.hallo("Qwen3.5 9B", "bereit")
    assert k.offen == 3 and k.kontakt and k.fehler is None
    monkeypatch.setattr(k.s, "post", lambda *a, **kw: R(500, {"error": "Datenbank belegt"}))
    with pytest.raises(kai_modul.KaiFehler):
        k.auftrag(10)
    assert k.fehler == "Datenbank belegt" and k.fehler_seit
    seit = k.fehler_seit
    with pytest.raises(kai_modul.KaiFehler):
        k.auftrag(10)
    assert k.fehler_seit == seit                       # „getrennt seit“ bleibt beim ersten Fehler
    monkeypatch.setattr(k.s, "post", lambda *a, **kw: R(200, {"id": None}))
    k.auftrag(10)
    assert k.fehler is None and k.fehler_seit is None


def test_protokoll_zaehlt_vor_dem_beginn(ordner):
    """Der Zählerstand kommt aus dem Rechen-Faden, „begonnen“ über die Oberfläche — die Reihenfolge darf nichts verlieren."""
    p = aktivitaet.Protokoll()
    p.zaehlen("Test:5", {"ein": 100, "gelesen": 50, "aus": 0, "je_s": 0})
    p.begonnen("Test:5", "Test", "chat", "Frage")
    assert p.laufend["Test:5"]["live"]["gelesen"] == 50 and p.laufend["Test:5"]["von"] == "Test"
    p.zaehlen("Test:5", {"ein": 100, "gelesen": 100, "aus": 3, "je_s": 9.5})
    p.beendet("Test:5", {"von": "Test", "art": "chat", "ok": True, "dauer_s": 2, "tokens_ein": 100, "tokens_aus": 3, "je_s": 9.5})
    assert not p.laufend and p.erledigt[0]["je_s"] == 9.5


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
    „Wie für KAI“, auf 64 GB auch ein eigenes geladenes Modell; eine Chat-Antwort landet mit Tokens in der Aktivität."""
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
        assert ml.zeilen["llm:qwen35-9b"]["stand"].text() == "✓ auf dem Mac" and ml.zeilen["llm:qwen35-9b"]["wer"].text() == "KAI, Chat"
        assert not ml.knoepfe["llm:qwen35-9b"].isEnabled()                    # für KAI und den Chat benutzt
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
        # Chat: auf 16 GB nur „Wie für KAI“ (35B-A3B gesperrt), dann „Weitere Modelle laden …“
        c = f.chat
        eintraege = [(c.modell_wahl.itemText(i), c.modell_wahl.model().item(i).isEnabled()) for i in range(c.modell_wahl.count())]
        assert eintraege[0] == ("Wie für KAI (Qwen3.5 9B)", True) and eintraege[-1][0] == "Weitere Modelle laden …"
        assert ("Qwen3.5 35B-A3B (groß, aber schnell) — zu wenig Arbeitsspeicher neben dem KAI-Modell", False) in eintraege
        assert f.chat_modell_key() == "qwen35-9b"
        # auf 64 GB: eigenes Modell wählbar, eigene Engine auf dem zweiten Anschluss
        f.ram = 64; f.auswahlen_fuellen()
        i = c.modell_wahl.findData("qwen35-35b-a3b"); assert c.modell_wahl.model().item(i).isEnabled()
        c.modell_wahl.setCurrentIndex(i); c.modell_wahl.activated.emit(i)
        # 0.1.44: Auswahl ist erst ein Entwurf (wie unter KAI) — gilt mit „Speichern“
        assert "chat_modell" not in f.cfg or f.cfg["chat_modell"] != "qwen35-35b-a3b"
        assert f.chat_speichern_knopf.isEnabled() and f.chat_gespeichert.text() == "Nicht gespeichert"
        f.chat_speichern_knopf.click()
        assert not f.chat_speichern_knopf.isEnabled() and f.chat_speichern_knopf.text() == "✓ Gespeichert"
        assert f.cfg["chat_modell"] == "qwen35-35b-a3b" and f.chat_modell_key() == "qwen35-35b-a3b"
        e = f.chat_engine(); assert e.modell_key == "qwen35-35b-a3b" and e.port == app_modul.PORT_CHAT
        # 0.1.32: ohne Aufträge mit Tokens keine leeren Tabellen, nur Hinweis + Erklärung; Kacheln sagen „nur Chat und Lesen“
        leer = f.aktivitaet
        leer.tabelle_fuellen()
        assert leer.gesamt.text().startswith("Noch keine Aufträge mit Tokens gespeichert. Tokens entstehen nur beim Chat")
        assert leer.je_tag.isHidden() and leer.je_art.isHidden()          # ausdrücklich ausgeblendet (Reiter selbst ist hier nicht offen)
        kachel = leer.kennzahlen["tokens_ein"].parent().findChildren(type(leer.gesamt))
        assert any("nur Chat und Lesen" in k.text() for k in kachel)
        # Chat-Antwort → Aktivität mit Tokens
        class Eng:
            modell_key = "qwen35-9b"; modell_name = "Qwen3.5 9B"

            def bereit(self):
                return True

            def chat(self, n, m=1500, t=0.3, beim_schreiben=lambda x: True, zaehler=None):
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
        # 0.1.30: Reiter Erledigt · Tokens · Meldungen, live mitgezählt, Ton gesprochen in den Kacheln
        akt = f.aktivitaet
        assert [akt.reiter.tabText(i) for i in range(akt.reiter.count())] == ["Erledigt", "Tokens", "Meldungen"]
        assert akt.je_tag.item(0, 0).text() == "heute" and akt.je_tag.item(0, 2).text() == "1.200"
        assert not akt.je_tag.isHidden() and not akt.je_art.isHidden()          # mit Tokens wieder da (0.1.32)
        # Reiterwechsel ändert die Höhe der Seite nicht (Peter 03.12.: „die App wird größer und kleiner“)
        hoehen = set()
        for i in range(akt.reiter.count()):
            akt.reiter.setCurrentIndex(i); app.processEvents(); hoehen.add(akt.sizeHint().height())
        assert len(hoehen) == 1, hoehen
        f.protokoll.begonnen("Test:77", "Test", "chat", "Wie viele Meldungen?")
        f.protokoll.zaehlen("Test:77", {"ein": 3412, "gelesen": 1024, "aus": 0, "je_s": 0})
        akt.auffrischen()
        _w, text, balken, balken_text, _z = akt._zeilen["Test:77"]
        assert "liest 1.024 von 3.412 Tokens" in text.text() and not akt.laeuft.isVisibleTo(akt)
        assert balken.value() == 3412 and balken_text.text() == "Frage 3.412 von 12.288 Tokens (28 %)"
        # 0.1.31: Arbeitsspeicher, Strom und Wärme, Verbindung zu KAI (Zahlen wie auf dem MacBook Air)
        f.mac_stand = {"gesamt": 16 * 1024 ** 3, "belegt": int(13.2 * 1024 ** 3), "druck": 2, "swap": int(1.1 * 1024 ** 3),
                       "strom": {"quelle": "Akku", "prozent": 54, "laedt": False, "sparmodus": False}, "waerme": 2,
                       "prozesse": {111: {"bytes": int(6.1 * 1024 ** 3), "seit_s": 7800}},
                       "geladen": [{"name": "Qwen3.5 9B", "rolle": "KAI und Chat", "pid": 111}]}
        akt.auffrischen()
        assert akt.speicher_text.text() == "13,2 GB von 16,0 GB" and akt.speicher_balken.property("ton") == "gelb"
        assert "erhöht" in akt.speicher_info.text() and "ausgelagert 1,1 GB" in akt.speicher_info.text()
        assert "Qwen3.5 9B</b> · KAI und Chat · 6,1 GB · seit 2 h 10 min" in akt.geladen_text.text()
        assert "Akku 54 %" in akt.strom_text.text() and "macOS bremst" in akt.strom_text.text()
        assert "Dienst aus" in akt.verbindung_text.text() or "gekoppelt" in akt.verbindung_text.text()
        f.protokoll.beendet("Test:77", {"von": "Test", "art": "sprechen", "ok": True, "dauer_s": 9, "ton_s": 6.7})
        akt.auffrischen()
        assert akt.kennzahlen["ton_s"].text() == "6,7 s" and akt.tabelle.item(0, 7).text().strip() == "✓ fertig · 6,7 s Ton"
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
