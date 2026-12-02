"""Zweiter Sprecher Qwen3-TTS (0.1.25, Peter 2026-12-02): Wahl je Auftrag, eingebaute Männer-/Frauenstimme, Mitschrift der
Stimmprobe nur einmal, der Dienst ist gültiges Python. Ohne Mac/Modell prüfbar (Sprecher werden durch Attrappen ersetzt)."""
import base64

import pytest

from kai_ki import sprecher_qwen, sprecher_wahl
from kai_ki.sprecher_wahl import SprecherWahl, modell_waehlen, stimme_waehlen


def test_modell_waehlen_auftrag_vor_einstellung():
    assert modell_waehlen("qwen3", "chatterbox") == "qwen3"
    assert modell_waehlen(None, "qwen3") == "qwen3"
    assert modell_waehlen("unbekannt", None) == "chatterbox"
    assert modell_waehlen(None, None) == "chatterbox"


def test_stimme_waehlen():
    assert stimme_waehlen("weiblich", "maennlich") == "weiblich"
    assert stimme_waehlen(None, "weiblich") == "weiblich"
    assert stimme_waehlen("sopran", None) == "maennlich"


def test_dienste_sind_gueltiges_python():
    from kai_ki import sprecher
    compile(sprecher_qwen.DIENST, "dienst-qwen.py", "exec")
    compile(sprecher.DIENST, "dienst-chatterbox.py", "exec")
    assert sprecher_qwen.PAKET.startswith("mlx-audio==")
    assert set(sprecher_qwen.EINGEBAUT) == set(sprecher_wahl.STIMMEN)


class Attrappe:
    def __init__(self):
        self.aufrufe = []; self.gestoppt = 0; self.laeuft = False

    def bereit(self):
        return self.laeuft

    def stoppen(self):
        self.gestoppt += 1; self.laeuft = False

    def sprechen(self, text, *args, **kw):
        self.laeuft = True; self.aufrufe.append((text, args, kw))
        return b"RIFF", 1.5


def test_auftrag_ohne_geladenes_modell_laedt_nicht_still(monkeypatch, tmp_path):
    """0.1.27: verlangt ein Auftrag (z. B. Vertonen der Erklärvideos) einen Sprecher, der nicht auf dem Mac liegt, kommt eine klare
    Meldung statt eines stillen Downloads von mehreren GB."""
    from kai_ki import modelle, sprecher_qwen
    monkeypatch.setattr(sprecher_qwen, "STIMMEN", tmp_path)
    da = {"chatterbox", "qwen-klon"}
    monkeypatch.setattr(modelle, "auf_dem_mac", lambda mid: mid in da)
    assert sprecher_wahl.fehlt("chatterbox", False, None) == []
    assert sprecher_wahl.fehlt("qwen3", True, None) == []                              # mit Stimmprobe reicht das Grundmodell
    assert sprecher_wahl.fehlt("qwen3", False, "weiblich") == ["qwen-entwurf"]         # eingebaute Stimme braucht den Entwurf
    (tmp_path / f"eingebaut-weiblich-{sprecher_qwen.STAND}.wav").write_bytes(b"RIFF")
    assert sprecher_wahl.fehlt("qwen3", False, "weiblich") == []                       # … außer sie wurde schon erzeugt
    w = SprecherWahl({"sprecher_modell": "chatterbox"})
    with pytest.raises(sprecher_wahl.SprecherFehler, match="Qwen3-TTS eingebaute Stimmen .* liegt nicht auf diesem Mac"):
        w.sprechen("Hallo", "de", modell="qwen3", eingebaut="maennlich")


def test_sprecherwahl_leitet_um_und_gibt_speicher_frei(monkeypatch, tmp_path):
    monkeypatch.setattr(sprecher_wahl, "fehlt", lambda *a: [])
    cfg = {"sprecher_modell": "chatterbox", "sprecher_stimme": "weiblich"}
    w = SprecherWahl(cfg)
    cb, qw = Attrappe(), Attrappe()
    w.chatterbox = cb; w._qwen = qw
    # Einstellung Chatterbox
    assert w.sprechen("Hallo", "de", 0.5, 0.5, None) == (b"RIFF", 1.5)
    assert len(cb.aufrufe) == 1 and not qw.aufrufe
    # Auftrag gibt Qwen3-TTS vor → Chatterbox wird beendet (Arbeitsspeicher), eingebaute Stimme aus der Einstellung
    w.sprechen("Hallo", "de", modell="qwen3")
    assert cb.gestoppt == 1 and len(qw.aufrufe) == 1
    text, args, kw = qw.aufrufe[0]
    assert kw["eingebaut"] == "weiblich" and kw["stimme_pfad"] is None
    # Auftrag gibt Männerstimme vor
    w.sprechen("Hallo", "de", modell="qwen3", eingebaut="maennlich")
    assert qw.aufrufe[-1][2]["eingebaut"] == "maennlich"
    # mit Stimmprobe: vorbereitet (afconvert gibt es nur auf dem Mac → Attrappe), Schlüssel = Prüfsumme der Probe
    probe = tmp_path / "probe.wav"; probe.write_bytes(b"WAV")
    monkeypatch.setattr(sprecher_wahl, "stimme_vorbereiten", lambda daten, mime: str(probe))
    w.sprechen("Hallo", "de", stimme={"data": base64.b64encode(b"PROBE").decode(), "mime": "audio/wav"}, modell="qwen3")
    kw = qw.aufrufe[-1][2]
    assert kw["stimme_pfad"] == str(probe) and kw["stimme_schluessel"] == sprecher_qwen.pruefsumme(b"PROBE")
    assert not probe.exists()                     # vorbereitete Probe wird danach weggeräumt
    # zurück zu Chatterbox → Qwen wird beendet
    cfg["sprecher_modell"] = "chatterbox"; w.sprechen("Hallo")
    assert qw.gestoppt == 1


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


def test_arbeiter_gibt_sprecher_und_stimme_weiter():
    from kai_ki.arbeiter import Arbeiter

    class KaiAttrappe:
        def __init__(self):
            self.ergebnisse = []

        def ergebnis(self, i, **kw):
            self.ergebnisse.append((i, kw))

        def zustand(self, *a, **k):
            pass

    sp = Attrappe()
    a = Arbeiter(KaiAttrappe(), engine=None, sprecher=sp, hoerer=object())
    a.melden_kai = lambda *x, **k: None
    a.sprechen({"id": 7, "text": "Hallo", "sprache": "de", "sprecher": "qwen3", "stimme_art": "weiblich"})
    assert sp.aufrufe[0][2]["modell"] == "qwen3" and sp.aufrufe[0][2]["eingebaut"] == "weiblich"
    assert a.kai.ergebnisse[0][0] == 7 and "ton" in a.kai.ergebnisse[0][1]
