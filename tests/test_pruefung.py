"""0.1.40 (Peter 2026-12-09: „Qwen 4 testen, aber nur aus sicheren Quellen“): feste Quellen + SHA-256 je Datei, llama.cpp fest,
Abweichung = kein Start; Modell je Auftrag aus KAI (Schalter „Modell aus KAI umschalten erlauben“)."""
import hashlib
import io
import os
import tarfile
import threading
import time

import pytest

from kai_ki import arbeiter as ar
from kai_ki import einstellungen, engine, pruefung


@pytest.fixture()
def ordner(tmp_path, monkeypatch):
    monkeypatch.setattr(einstellungen, "ORDNER", tmp_path)
    monkeypatch.setattr(engine, "MODELL_ORDNER", tmp_path / "modelle")
    monkeypatch.setattr(engine, "PROGRAMM", tmp_path / "llama")
    (tmp_path / "modelle").mkdir()
    return tmp_path


# ---------- Modellliste ----------

def test_jedes_download_modell_hat_feste_quelle():
    """Jedes Modell zum Herunterladen hat Revision (40 Zeichen) und je Datei SHA-256 (64 hex) + Größe; die Summe passt zu „bytes“."""
    for key, m in einstellungen.MODELLE.items():
        if m.get("datei"):
            continue
        q = pruefung.QUELLEN[key]
        assert m["hf"].split(":")[0] == q["repo"], key
        assert len(q["revision"]) == 40 and all(c in "0123456789abcdef" for c in q["revision"]), key
        gesamt = 0
        for d, (sha, groesse) in q["dateien"].items():
            assert len(sha) == 64 and int(sha, 16) >= 0 and groesse > 0, (key, d)
            gesamt += groesse
        assert sum(1 for d in q["dateien"] if pruefung.ist_bildteil(d)) == 1, key      # alle lesen Bilder
        assert abs(gesamt - m["bytes"]) / gesamt < 0.06, (key, gesamt, m["bytes"])
    assert set(pruefung.QUELLEN) <= set(einstellungen.MODELLE)


def test_testmodelle_nicht_vorgabe():
    M = einstellungen.MODELLE
    assert einstellungen.VORGABE_MODELL == "qwen35-9b"
    for k, name in (("qwen4-35b-a3b", "Qwen4 35B-A3B (Test, neu)"), ("gemma4-31b", "Gemma 4 31B (Test, Dokumente)"),
                    ("qwen38-27b", "Qwen3.8 27B (Test, Dokumente)")):
        assert M[k]["name"] == name and "Test" in name and "empfohlen" not in name
        assert M[k]["hf"].startswith("ggml-org/") and M[k]["ram"] >= 32 and M[k]["groesse"].startswith("ca.")
    q4 = pruefung.QUELLEN["qwen4-35b-a3b"]["dateien"]
    assert [d for d in q4 if "-of-" in d] == [f"Qwen4-35B-A3B-Q4_K_M-0000{i}-of-00003.gguf" for i in (1, 2, 3)]
    assert "mmproj-Qwen4-35B-A3B-Q8_0.gguf" in q4 and not any(d.startswith("mtp-") for d in q4)
    assert M["qwen4-35b-a3b"]["llama_min"] == "b13104"


def test_qwen4_geteilt_startet_mit_teil_1(ordner):
    """Geteilte Datei: -m zeigt auf Teil 1, die übrigen liegen mit gleichem Vorsatz daneben (so findet llama.cpp sie)."""
    m = ordner / "modelle"
    pfade = {}
    for d, (_s, g) in pruefung.QUELLEN["qwen4-35b-a3b"]["dateien"].items():
        p = m / pruefung.flach_name("qwen4-35b-a3b", d)
        with open(p, "wb") as f:
            f.truncate(g)
        pfade[d] = p
    assert engine.auf_dem_mac("qwen4-35b-a3b")
    q = engine.modell_quelle("qwen4-35b-a3b", dateien=pfade)
    assert q[1].endswith("ggml-org_Qwen4-35B-A3B-GGUF_Qwen4-35B-A3B-Q4_K_M-00001-of-00003.gguf")
    assert q[2:] == ["--mmproj", str(pfade["mmproj-Qwen4-35B-A3B-Q8_0.gguf"])]
    assert [f.name.split("-of-")[0][-5:] for f in engine.gguf_dateien("qwen4-35b-a3b")] == ["00001", "00002", "00003"]
    os.unlink(pfade["Qwen4-35B-A3B-Q4_K_M-00002-of-00003.gguf"])
    assert not engine.auf_dem_mac("qwen4-35b-a3b")              # ein Teil fehlt → nicht auf dem Mac


# ---------- Prüfsummen ----------

def _quelle(monkeypatch, inhalte: dict):
    """Ein Testmodell mit echten (kleinen) Dateien als hinterlegte Quelle."""
    dateien = {d: (hashlib.sha256(b).hexdigest(), len(b)) for d, b in inhalte.items()}
    monkeypatch.setitem(pruefung.QUELLEN, "qwen35-9b", {"repo": "unsloth/Qwen3.5-9B-GGUF", "revision": "a" * 40, "dateien": dateien})


def test_pruefsumme_passt_und_zwischenspeicher(ordner, monkeypatch):
    inhalt = {"Qwen3.5-9B-Q4_K_M.gguf": b"modell" * 100, "mmproj-F16.gguf": b"bild" * 50}
    _quelle(monkeypatch, inhalt)
    m = ordner / "modelle"
    for d, b in inhalt.items():
        (m / pruefung.flach_name("qwen35-9b", d)).write_bytes(b)
    assert not pruefung.bestaetigt("qwen35-9b", m)
    raus = pruefung.modell_pruefen("qwen35-9b", m)
    assert set(raus) == set(inhalt) and pruefung.bestaetigt("qwen35-9b", m)
    assert engine.bestaetigte_modelle() == [{"id": "qwen35-9b", "name": einstellungen.MODELLE["qwen35-9b"]["name"]}]
    # zweites Mal: aus dem Zwischenspeicher (gleiche Größe + Änderungszeit), die Datei wird nicht gelesen
    gelesen = []
    echt_open = open
    monkeypatch.setattr("builtins.open", lambda p, *a, **k: (gelesen.append(str(p)), echt_open(p, *a, **k))[1])
    pruefung.modell_pruefen("qwen35-9b", m)
    assert not [p for p in gelesen if p.endswith(".gguf")]


def test_abweichung_startet_nicht(ordner, monkeypatch):
    inhalt = {"Qwen3.5-9B-Q4_K_M.gguf": b"modell" * 100, "mmproj-F16.gguf": b"bild" * 50}
    _quelle(monkeypatch, inhalt)
    m = ordner / "modelle"
    for d, b in inhalt.items():
        (m / pruefung.flach_name("qwen35-9b", d)).write_bytes(b)
    pruefung.modell_pruefen("qwen35-9b", m)
    # gleich groß, anderer Inhalt, neue Änderungszeit → wird neu gerechnet und abgelehnt
    p = m / pruefung.flach_name("qwen35-9b", "Qwen3.5-9B-Q4_K_M.gguf")
    p.write_bytes(b"MODELL" * 100); os.utime(p, ns=(time.time_ns() + 10**9, time.time_ns() + 10**9))
    with pytest.raises(pruefung.PruefFehler, match="Prüfsumme stimmt nicht"):
        pruefung.modell_pruefen("qwen35-9b", m)
    assert not pruefung.bestaetigt("qwen35-9b", m) and engine.bestaetigte_modelle() == []
    # die Engine startet dann kein Rechenprogramm und versucht es auch nicht erneut
    monkeypatch.setattr(engine, "programm_laden", lambda *a, **k: ordner / "llama-server")
    monkeypatch.setattr(engine, "uebrig_gebliebene_beenden", lambda *a, **k: None)
    monkeypatch.setattr(engine.subprocess, "Popen", lambda *a, **k: pytest.fail("darf nicht starten"))
    monkeypatch.setattr(engine.time, "sleep", lambda s: None)
    e = engine.Engine("qwen35-9b", melden=lambda *_: None, plaetze=1)
    with pytest.raises(pruefung.PruefFehler):
        e.starten(versuche=3)


def test_download_prueft_und_setzt_fort(ordner, monkeypatch):
    daten = b"0123456789" * 1000
    sha = hashlib.sha256(daten).hexdigest()

    class Antwort:
        def __init__(self, start):
            self.status_code, self.start = (206 if start else 200), start

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def iter_content(self, n):
            for i in range(self.start, len(daten), 3000):
                yield daten[i:i + 3000]
    anfragen = []

    def get(url, headers=None, **k):
        anfragen.append(headers.get("Range"))
        start = int(headers["Range"].split("=")[1].rstrip("-")) if headers.get("Range") else 0
        return Antwort(start)
    monkeypatch.setattr(engine.requests, "get", get)
    ziel = ordner / "modelle" / "x.gguf"
    (ordner / "modelle" / "x.gguf.downloadInProgress").write_bytes(daten[:4000])     # halb geladen
    engine.datei_laden("u", ziel, sha, len(daten))
    assert ziel.read_bytes() == daten and anfragen == ["bytes=4000-"] and pruefung.sha256(ziel) == sha
    # falscher Inhalt → verworfen, nicht abgelegt
    with pytest.raises(pruefung.PruefFehler):
        engine.datei_laden("u", ordner / "modelle" / "y.gguf", "0" * 64, len(daten))
    assert not (ordner / "modelle" / "y.gguf").exists() and not (ordner / "modelle" / "y.gguf.downloadInProgress").exists()


def test_sprachmodelle_pruefen(tmp_path, monkeypatch):
    repo = "mlx-community/whisper-large-v3-turbo"
    w = b"gewichte" * 10
    monkeypatch.setitem(pruefung.SPRACH_QUELLEN, repo, {"revision": "r", "dateien": {"weights.safetensors": (hashlib.sha256(w).hexdigest(), len(w))}})
    monkeypatch.setattr(einstellungen, "ORDNER", tmp_path)
    d = tmp_path / "hf" / "hub" / "models--mlx-community--whisper-large-v3-turbo"
    (d / "refs").mkdir(parents=True); (d / "refs" / "main").write_text("abc")
    (d / "snapshots" / "abc").mkdir(parents=True); (d / "snapshots" / "abc" / "weights.safetensors").write_bytes(w)
    pruefung.hub_pruefen(tmp_path / "hf", repo)
    from kai_ki import hoerer
    hoerer.gewichte_pruefen(tmp_path / "hf", repo)
    (d / "snapshots" / "abc" / "weights.safetensors").write_bytes(b"X" * len(w))
    os.utime(d / "snapshots" / "abc" / "weights.safetensors", ns=(time.time_ns() + 10**9,) * 2)
    with pytest.raises(hoerer.HoererFehler, match="Prüfsumme"):
        hoerer.gewichte_pruefen(tmp_path / "hf", repo)
    hoerer.gewichte_pruefen(tmp_path / "leer", repo, nur_wenn_da=True)        # noch nicht geladen: nichts zu prüfen
    for r in ("mlx-community/Qwen3-TTS-12Hz-1.7B-Base-bf16", "mlx-community/Qwen3-TTS-12Hz-0.6B-Base-8bit",
              "mlx-community/Qwen3-TTS-12Hz-1.7B-VoiceDesign-bf16", "mlx-community/whisper-large-v3-turbo"):
        assert r in pruefung.SPRACH_QUELLEN


# ---------- llama.cpp fest ----------

def test_llama_fassung_vergleich():
    assert pruefung.llama_nummer("b13104") == 13104 and pruefung.llama_nummer("") == 0 and pruefung.llama_nummer("v1") == 0
    assert pruefung.LLAMA["tag"] == "b13104" and len(pruefung.LLAMA["sha256"]) == 64
    assert pruefung.LLAMA["url"].endswith("/b13104/llama-b13104-bin-macos-arm64.tar.gz")
    assert engine.braucht_neues_programm("b12473") and engine.braucht_neues_programm("")
    assert not engine.braucht_neues_programm("b13104") and not engine.braucht_neues_programm("b13200")


def _archiv(tag):
    puf = io.BytesIO()
    with tarfile.open(fileobj=puf, mode="w:gz") as t:
        inhalt = b"#!/bin/sh\n"
        ti = tarfile.TarInfo(f"llama-{tag}/llama-server"); ti.size = len(inhalt); ti.mode = 0o755
        t.addfile(ti, io.BytesIO(inhalt))
    return puf.getvalue()


def test_llama_aelter_wird_ersetzt_und_geprueft(ordner, monkeypatch):
    alt = ordner / "llama" / "llama-b12473"; alt.mkdir(parents=True)
    (alt / "llama-server").write_text("alt"); (ordner / "llama" / "version.txt").write_text("b12473")
    neu = _archiv("b13104")
    monkeypatch.setitem(pruefung.LLAMA, "sha256", hashlib.sha256(neu).hexdigest())
    monkeypatch.setitem(pruefung.LLAMA, "bytes", len(neu))

    class R:
        content = neu

        def raise_for_status(self):
            pass
    monkeypatch.setattr(engine.requests, "get", lambda *a, **k: R())
    p = engine.programm_laden(lambda *_: None)
    assert p == ordner / "llama" / "llama-b13104" / "llama-server" and engine.installierte_fassung() == "b13104"
    assert not alt.exists()
    # jetzt aktuell: kein Download mehr
    monkeypatch.setattr(engine.requests, "get", lambda *a, **k: pytest.fail("schon aktuell"))
    assert engine.programm_laden(lambda *_: None) == p


def test_llama_falsche_pruefsumme(ordner, monkeypatch):
    class R:
        content = _archiv("b13104")

        def raise_for_status(self):
            pass
    monkeypatch.setattr(engine.requests, "get", lambda *a, **k: R())
    with pytest.raises(pruefung.PruefFehler):          # nichts installiert, nichts älteres da
        engine.programm_laden(lambda *_: None)
    assert not (ordner / "llama" / "llama-b13104").exists()
    # ältere Ausgabe da: bleibt, solange sie die Mindestfassung des Modells hat
    alt = ordner / "llama" / "llama-b12473"; alt.mkdir(parents=True); (alt / "llama-server").write_text("alt")
    (ordner / "llama" / "version.txt").write_text("b12473")
    assert engine.programm_laden(lambda *_: None) == alt / "llama-server"
    with pytest.raises(pruefung.PruefFehler):          # Qwen4 braucht b13104
        engine.programm_laden(lambda *_: None, mindest="b13104")


# ---------- Modell je Auftrag aus KAI ----------

def test_gewuenschtes_modell_aus_auftrag():
    g = ar.gewuenschtes_modell
    assert g({}) is None and g({"modell": None}) is None and g({"modell": "standard"}) is None
    assert g({"modell": "qwen4-35b-a3b"}) == "qwen4-35b-a3b"
    assert g({"optionen_json": '{"modell": "gemma4-31b"}'}) == "gemma4-31b"
    assert g({"optionen_json": {"modell": "qwen38-27b"}}) == "qwen38-27b"
    assert g({"optionen": {"modell": "qwen38-27b"}}) == "qwen38-27b"
    assert g({"optionen_json": "kaputt"}) is None


def test_modell_entscheiden():
    da = lambda k: k == "qwen4-35b-a3b"   # noqa: E731
    e = ar.modell_entscheiden
    assert e(None, "qwen35-9b", False, da) == ("qwen35-9b", None)                 # ohne Feld: immer Grundeinstellung
    assert e("qwen35-9b", "qwen35-9b", False, da) == ("qwen35-9b", None)
    assert e("qwen4-35b-a3b", "qwen35-9b", False, da) == (None, ar.NICHT_ERLAUBT)
    assert e("qwen4-35b-a3b", "qwen35-9b", True, da) == ("qwen4-35b-a3b", None)
    k, f = e("gemma4-31b", "qwen35-9b", True, da)
    assert k is None and "nicht auf diesem Mac" in f
    k, f = e("gibt-es-nicht", "qwen35-9b", True, da)
    assert k is None and "unbekannt" in f


class KaiAttrappe:
    def __init__(self):
        self.ergebnisse = []

    def zwischenstand(self, *a):
        return True

    def ergebnis(self, auftrag_id, **k):
        self.ergebnisse.append({"id": auftrag_id, **k})


class EngineAttrappe(engine.Engine):
    """Echte Wechsel-Logik (benutzen/wechseln), ohne Rechenprogramm."""
    def __init__(self, key):
        super().__init__(key, melden=lambda *_: None, plaetze=2)
        self.starts, self.laeuft = [], 0
        self.gleichzeitig_max = 0

    def starten(self, warten_s=0, fortschritt=None, versuche=1):
        self.starts.append(self.modell_key)

    def stoppen(self):
        pass

    def chat(self, n, m, t, beim_schreiben, zaehler=None):
        self.laeuft += 1; self.gleichzeitig_max = max(self.gleichzeitig_max, self.laeuft)
        key = self.modell_key
        time.sleep(0.05)
        assert self.modell_key == key               # während des Rechnens wechselt niemand das Modell
        self.laeuft -= 1
        return f"Antwort von {key}", 10, 5

    def fragen(self, png, aufgabe, m, zaehler=None):
        return '{"ok": 1}', 3, 2


def test_auftrag_mit_modell_wechselt_und_meldet(monkeypatch):
    monkeypatch.setattr(engine, "auf_dem_mac", lambda k: k in ("qwen35-9b", "qwen4-35b-a3b"))
    monkeypatch.setattr(engine, "bestaetigte_modelle", lambda: [{"id": "qwen4-35b-a3b", "name": "Qwen4"}])
    schalter = {"umschalten": False}
    eng, kai = EngineAttrappe("qwen35-9b"), KaiAttrappe()
    a = ar.Arbeiter(kai, eng, sprecher=object(), hoerer=object(), einstellung=lambda: dict(schalter))
    z = a.zusatz()
    assert z["modell"] == "qwen35-9b" and z["umschalten"] is False and z["modelle"] == [{"id": "qwen4-35b-a3b", "name": "Qwen4"}]
    frage = [{"role": "user", "content": "Hallo"}]
    # Schalter aus → nicht rechnen, klarer Fehler
    a.chatten({"id": 1, "modell": "qwen4-35b-a3b", "nachrichten": frage})
    assert kai.ergebnisse[-1]["fehler"] == ar.NICHT_ERLAUBT and "text" not in kai.ergebnisse[-1] and eng.starts == []
    # Schalter an → wechseln, rechnen, Ergebnis mit modell + rechenzeit_s
    schalter["umschalten"] = True
    a.chatten({"id": 2, "optionen_json": '{"modell": "qwen4-35b-a3b"}', "nachrichten": frage})
    r = kai.ergebnisse[-1]
    assert r["text"] == "Antwort von qwen4-35b-a3b" and r["modell"] == "qwen4-35b-a3b" and r["rechenzeit_s"] >= 0
    assert eng.starts == ["qwen4-35b-a3b"] and eng.modell_key == "qwen4-35b-a3b"
    # nicht da → Fehler, kein Wechsel
    a.chatten({"id": 3, "modell": "gemma4-31b", "nachrichten": frage})
    assert "nicht auf diesem Mac" in kai.ergebnisse[-1]["fehler"] and eng.starts == ["qwen4-35b-a3b"]
    # Auftrag OHNE modell (z. B. Produktion) → zurück zur Grundeinstellung, auch beim Lesen
    monkeypatch.setattr(ar, "zu_png", lambda d, m: b"png")
    a.bearbeiten({"id": 4, "seiten": [{"data": "eA=="}], "aufgabe": "lies"})
    r = kai.ergebnisse[-1]
    assert r["modell"] == "qwen35-9b" and eng.starts == ["qwen4-35b-a3b", "qwen35-9b"] and "rechenzeit_s" in r


def test_wechsel_wartet_auf_laufende_auftraege(monkeypatch):
    """Punkt 5: während ein Chat mit dem alten Modell rechnet, wird nicht gewechselt — und während gewechselt wird, rechnet keiner."""
    monkeypatch.setattr(engine, "auf_dem_mac", lambda k: True)
    eng, kai = EngineAttrappe("qwen35-9b"), KaiAttrappe()
    a = ar.Arbeiter(kai, eng, sprecher=object(), hoerer=object(), einstellung=lambda: {"umschalten": True})
    frage = [{"role": "user", "content": "x"}]
    faeden = [threading.Thread(target=a.chatten, args=({"id": i, "modell": m, "nachrichten": frage},))
              for i, m in enumerate(["qwen35-9b", "qwen35-9b", "qwen4-35b-a3b", None, "qwen4-35b-a3b"])]
    for f in faeden:
        f.start(); time.sleep(0.005)
    for f in faeden:
        f.join(5)
    assert len(kai.ergebnisse) == 5 and all(r.get("text") for r in kai.ergebnisse)
    for r in kai.ergebnisse:                            # jede Antwort kam vom Modell, das im Ergebnis steht
        assert r["text"] == f"Antwort von {r['modell']}"
