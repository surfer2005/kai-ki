"""Feste Stimme (0.1.34, Peter 2026-12-05, Klick-Dummy „Chat & Vorlesen“): Männerstimme · Qwen3-TTS für alles, keine Wahl mehr;
Vorgaben eines Auftrags aus KAI werden nicht benutzt (und vermerkt); „Stimme beim Start laden“ — Vorgabe nach Arbeitsspeicher,
aus = nach 15 Minuten ohne Vorlesen frei. Ohne Mac/Modell prüfbar (Sprecher werden durch Attrappen ersetzt)."""
import base64
import threading

import pytest

from kai_ki import sprecher_qwen, sprecher_wahl
from kai_ki.sprecher_wahl import FREIGABE_S, SprecherWahl, abweichung, vorladen_an, vorladen_vorgabe


def test_dienste_sind_gueltiges_python():
    from kai_ki import sprecher
    compile(sprecher_qwen.DIENST, "dienst-qwen.py", "exec")
    compile(sprecher.DIENST, "dienst-chatterbox.py", "exec")
    assert sprecher_qwen.PAKET.startswith("mlx-audio==")
    assert sprecher_wahl.FEST == {"sprecher": "qwen3", "eingebaut": "maennlich"} and "maennlich" in sprecher_qwen.EINGEBAUT
    assert sprecher_wahl.STIMME_NAME == "Männerstimme · Qwen3-TTS"


def test_vorgabe_nach_arbeitsspeicher():
    assert vorladen_vorgabe(16) is False and vorladen_vorgabe(23) is False
    assert vorladen_vorgabe(24) is True and vorladen_vorgabe(64) is True
    assert vorladen_vorgabe(None) is False                         # unbekannt: lieber nicht 4 GB belegen
    # gewählt (gemerkt) geht vor der Vorgabe
    assert vorladen_an({}, 64) is True and vorladen_an({"vorlesen_vorladen": False}, 64) is False
    assert vorladen_an({"vorlesen_vorladen": True}, 16) is True and vorladen_an({}, 16) is False


def test_abweichung_aus_dem_auftrag():
    assert abweichung() == "" and abweichung("qwen3", "maennlich") == ""
    t = abweichung("chatterbox", "weiblich", {"data": "UFJPQkU=", "mime": "audio/wav"})
    assert "Sprecher „chatterbox“" in t and "Stimme „weiblich“" in t and "Stimmprobe" in t and "Männerstimme · Qwen3-TTS" in t


class QwenAttrappe:
    def __init__(self):
        self.aufrufe = []; self.gestoppt = 0; self.laeuft = False; self.lock = threading.Lock(); self.entworfen = []

    def bereit(self):
        return self.laeuft

    def starten(self, fortschritt=lambda t: None):
        self.laeuft = True

    def eingebaute_stimme(self, art, sprache, fortschritt=lambda t: None):
        self.entworfen.append(art)
        return "/tmp/x.wav", "Satz"

    def stoppen(self):
        self.gestoppt += 1; self.laeuft = False

    def sprechen(self, text, sprache="de", stimme_pfad=None, stimme_schluessel=None, eingebaut="maennlich", temperatur=None,
                 fortschritt=lambda t: None):
        with self.lock:
            self.laeuft = True; self.aufrufe.append({"text": text, "stimme_pfad": stimme_pfad, "eingebaut": eingebaut})
            return b"RIFF", 1.5


class Uhr:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def wahl(monkeypatch, tmp_path, cfg=None, ram=16):
    monkeypatch.setattr(sprecher_wahl, "fehlt", lambda: [])
    monkeypatch.setattr(sprecher_qwen, "LOG", tmp_path / "sprecher-qwen.log")
    uhr = Uhr()
    w = SprecherWahl(cfg if cfg is not None else {}, ram_gb=ram, uhr=uhr)
    q = QwenAttrappe(); w._qwen = q
    return w, q, uhr


def test_immer_die_feste_stimme_vorgaben_werden_vermerkt(monkeypatch, tmp_path):
    w, q, _uhr = wahl(monkeypatch, tmp_path, {"sprecher_modell": "chatterbox", "sprecher_stimme": "weiblich"})
    assert w.sprechen("Hallo") == (b"RIFF", 1.5)
    assert q.aufrufe[-1] == {"text": "Hallo", "stimme_pfad": None, "eingebaut": "maennlich"}      # alte Einstellungen wirken nicht
    # Auftrag aus KAI gibt Chatterbox, Frauenstimme und eine Stimmprobe vor → nichts davon wird benutzt
    w.sprechen("Hallo", "de", 0.5, 0.5, {"data": base64.b64encode(b"PROBE").decode(), "mime": "audio/wav"}, modell="chatterbox", eingebaut="weiblich")
    assert q.aufrufe[-1]["eingebaut"] == "maennlich" and q.aufrufe[-1]["stimme_pfad"] is None
    log = (tmp_path / "sprecher-qwen.log").read_text("utf-8")
    assert "Sprecher „chatterbox“" in log and "Stimmprobe" in log and "nicht benutzt" in log


def test_fehlt_meldet_klar(monkeypatch, tmp_path):
    """Liegt Qwen3-TTS nicht auf dem Mac, kommt eine klare Meldung statt eines stillen Downloads von mehreren GB."""
    from kai_ki import modelle
    monkeypatch.setattr(sprecher_qwen, "STIMMEN", tmp_path)
    da = {"qwen-klon"}
    monkeypatch.setattr(modelle, "auf_dem_mac", lambda mid: mid in da)
    assert sprecher_wahl.fehlt() == ["qwen-entwurf"]                         # Männerstimme noch nie erzeugt → Entwurfsmodell nötig
    assert sprecher_wahl.braucht() == ["qwen-klon", "qwen-entwurf"]
    (tmp_path / f"eingebaut-maennlich-{sprecher_qwen.STAND}.wav").write_bytes(b"RIFF")
    assert sprecher_wahl.fehlt() == [] and sprecher_wahl.braucht() == ["qwen-klon"]
    da.clear()
    w = SprecherWahl({})
    with pytest.raises(sprecher_wahl.SprecherFehler, match="liegt nicht auf diesem Mac"):
        w.sprechen("Hallo")
    assert w.zustand() == "fehlt"


def test_aus_freigabe_nach_15_minuten(monkeypatch, tmp_path):
    """„Stimme beim Start laden“ aus (16 GB, nichts gewählt): nach 15 Minuten ohne Vorlesen wird der Sprecher beendet — nie früher,
    nie während gesprochen wird."""
    w, q, uhr = wahl(monkeypatch, tmp_path, ram=16)
    gemeldet = []; w.melden = gemeldet.append
    assert not w.vorladen_an
    w.sprechen("Hallo"); assert q.bereit() and w.zustand() == "geladen"
    uhr.t += FREIGABE_S - 1
    assert not w.frei_geben_wenn_ruhig() and q.bereit()
    uhr.t += 2
    with q.lock:                                                  # spricht gerade (anderer Weg) → nicht freigeben
        assert not w.frei_geben_wenn_ruhig() and q.bereit()
    assert w.frei_geben_wenn_ruhig() and not q.bereit() and q.gestoppt == 1
    assert w.zustand() == "aus" and "freigegeben" in gemeldet[-1]
    # neues Vorlesen lädt wieder, die Uhr beginnt von vorn
    w.sprechen("Noch einmal"); assert q.bereit()
    uhr.t += 60
    assert not w.frei_geben_wenn_ruhig()


def test_an_bleibt_im_speicher_und_laedt_beim_start(monkeypatch, tmp_path):
    w, q, uhr = wahl(monkeypatch, tmp_path, ram=64)
    assert w.vorladen_an
    assert w.vorladen() and q.bereit() and q.entworfen == ["maennlich"]      # Männerstimme gleich erzeugt → erstes Vorlesen sofort
    uhr.t += 10 * FREIGABE_S
    assert not w.frei_geben_wenn_ruhig() and q.bereit()
    # umgestellt auf aus → ab dann gilt die Freigabe
    w.cfg["vorlesen_vorladen"] = False
    assert w.frei_geben_wenn_ruhig() and not q.bereit()


def test_vorladen_ohne_modell_laedt_nichts(monkeypatch, tmp_path):
    w, q, _uhr = wahl(monkeypatch, tmp_path, ram=64)
    monkeypatch.setattr(sprecher_wahl, "fehlt", lambda: ["qwen-klon"])
    assert not w.vorladen() and not q.bereit()


def test_ein_exemplar_mehrere_wege_nacheinander(monkeypatch, tmp_path):
    """Chat, Heimnetz und KAI-Aufträge sprechen über dasselbe Exemplar — gleichzeitig angestoßen, nacheinander ausgeführt."""
    w, q, _uhr = wahl(monkeypatch, tmp_path, ram=16)
    faeden = [threading.Thread(target=w.sprechen, args=(f"Satz {i}",)) for i in range(6)]
    for f in faeden:
        f.start()
    for f in faeden:
        f.join(5)
    assert len(q.aufrufe) == 6 and w._aktiv == 0


def test_mitschrift_nur_einmal(monkeypatch, tmp_path):
    monkeypatch.setattr(sprecher_qwen, "STIMMEN", tmp_path)
    probe = tmp_path / "p.wav"; probe.write_bytes(b"WAV")
    gehoert = []

    def hoeren(daten):
        gehoert.append(daten); return "  Guten Tag, das ist meine Stimme.  "
    assert sprecher_qwen.mitschrift_holen(str(probe), "abc", hoeren) == "Guten Tag, das ist meine Stimme."
    assert sprecher_qwen.mitschrift_holen(str(probe), "abc", hoeren) == "Guten Tag, das ist meine Stimme."
    assert len(gehoert) == 1                      # beim zweiten Mal aus der Ablage
    with pytest.raises(sprecher_qwen.SprecherFehler):
        sprecher_qwen.mitschrift_holen(str(probe), "leer", lambda d: "   ")


class Attrappe:
    def __init__(self):
        self.aufrufe = []

    def sprechen(self, text, *args, **kw):
        self.aufrufe.append((text, args, kw))
        return b"RIFF", 1.5

    def stoppen(self):
        raise AssertionError("die feste Stimme gehört der App — ein anhaltender Ablauf beendet sie nicht")

    def ablauf_endet(self):
        pass


def test_arbeiter_vermerkt_vorgaben_und_laesst_die_stimme_stehen():
    from kai_ki.arbeiter import Arbeiter

    class KaiAttrappe:
        def __init__(self):
            self.ergebnisse = []

        def ergebnis(self, i, **kw):
            self.ergebnisse.append((i, kw))

    class HoererAttrappe:
        def stoppen(self):
            pass

    sp = Attrappe(); gemeldet = []
    a = Arbeiter(KaiAttrappe(), engine=None, sprecher=sp, hoerer=HoererAttrappe(), melden=gemeldet.append)
    a.melden_kai = lambda *x, **k: None
    a.sprechen({"id": 7, "text": "Hallo", "sprache": "de", "sprecher": "chatterbox", "stimme_art": "weiblich"})
    assert a.kai.ergebnisse[0][0] == 7 and "ton" in a.kai.ergebnisse[0][1]
    assert any("Sprechauftrag 7" in m and "nicht benutzt" in m for m in gemeldet)
    gemeldet.clear()
    a.sprechen({"id": 8, "text": "Hallo", "sprache": "de"})          # ohne Vorgabe: keine Meldung
    assert not gemeldet
    a.stoppen()                                                      # wirft nicht: ablauf_endet statt stoppen
