"""Chatterbox ganz entfernen (0.1.35, Peter 2026-12-05, Klick-Dummy „KAI KI“ Version 8): Modell, eigene Umgebung, Marke, Protokoll, alte
Stimmproben und aus dem gemeinsamen Zwischenspeicher NUR die Pakete, die allein Chatterbox brauchte. NIE gelöscht: `sprecher/python`,
`sprecher/uv`, `sprecher/cache` — darauf laufen Qwen3-TTS, Whisper und das Training. Ohne Mac prüfbar (uv wird gespielt)."""
import pytest

from kai_ki import modelle, umgebung


def _paket(umg, name):
    (umg / "lib" / "python3.11" / "site-packages" / f"{name}.dist-info").mkdir(parents=True)


@pytest.fixture()
def mac(tmp_path, monkeypatch):
    w = tmp_path / "sprecher"
    monkeypatch.setattr(umgebung, "ORDNER", tmp_path)
    monkeypatch.setattr(umgebung, "WERKZEUG", w)
    monkeypatch.setattr(umgebung, "UV_ENV", {"UV_PYTHON_INSTALL_DIR": str(w / "python"), "UV_CACHE_DIR": str(w / "cache")})
    monkeypatch.setattr(umgebung, "CHATTERBOX_UMGEBUNG", w / "umgebung")
    monkeypatch.setattr(umgebung, "CHATTERBOX_HF", w / "hf")
    monkeypatch.setattr(umgebung, "CHATTERBOX_LOG", w / "sprecher.log")
    monkeypatch.setattr(umgebung, "CHATTERBOX_DIENST", w / "dienst.py")
    # gemeinsam (bleibt)
    (w / "python" / "cpython-3.11").mkdir(parents=True); (w / "python" / "cpython-3.11" / "python3").write_bytes(b"x" * 100)
    uv = w / "uv" / "uv-aarch64-apple-darwin" / "uv"; uv.parent.mkdir(parents=True); uv.write_bytes(b"uv")
    (w / "cache" / "wheels").mkdir(parents=True); (w / "cache" / "wheels" / "numpy.whl").write_bytes(b"n" * 50)
    # nur Chatterbox (geht)
    for p in ("chatterbox_tts-0.1.4", "torch-2.5.1", "numpy-2.0.2", "huggingface_hub-0.26.1", "Resemble.Perth-1.0.1"):
        _paket(w / "umgebung", p)
    (w / "umgebung" / "bin").mkdir(); (w / "umgebung" / "bin" / "groß").write_bytes(b"t" * 5000)
    (w / "hf" / "models--ResembleAI--chatterbox").mkdir(parents=True)
    (w / "hf" / "models--ResembleAI--chatterbox" / "t3.safetensors").write_bytes(b"m" * 20000)
    for f in ("eingerichtet-0.1.4", "sprecher.log", "dienst.py", "probe.wav", "alt.probe.wav", "tmpab12"):
        (w / f).write_bytes(b"d" * 10)
    # eine andere Umgebung der App (Stimme Qwen3-TTS) teilt numpy und huggingface_hub — die bleiben im Zwischenspeicher
    for p in ("numpy-2.0.2", "huggingface_hub-0.26.1", "mlx_audio-0.2.6"):
        _paket(tmp_path / "sprecher-qwen" / "umgebung", p)
    return w


def test_pakete_nur_von_chatterbox(mac):
    assert umgebung.pakete(mac / "umgebung") == {"chatterbox-tts", "torch", "numpy", "huggingface-hub", "resemble-perth"}
    assert umgebung.andere_umgebungen() == [mac.parent / "sprecher-qwen" / "umgebung"]
    assert umgebung.nur_chatterbox_pakete() == ["chatterbox-tts", "resemble-perth", "torch"]


def test_chatterbox_entfernen_laesst_gemeinsames_stehen(mac):
    assert umgebung.chatterbox_da()
    aufrufe = []
    frei = umgebung.chatterbox_entfernen(lauf=lambda cmd, **k: aufrufe.append((cmd, k)))
    assert frei >= 20000 + 5000
    for weg in ("umgebung", "hf", "eingerichtet-0.1.4", "sprecher.log", "dienst.py", "probe.wav", "alt.probe.wav", "tmpab12"):
        assert not (mac / weg).exists(), weg
    for bleibt in ("python/cpython-3.11/python3", "uv/uv-aarch64-apple-darwin/uv", "cache/wheels/numpy.whl"):
        assert (mac / bleibt).exists(), bleibt
    assert (mac.parent / "sprecher-qwen" / "umgebung").exists()
    (cmd, k), = aufrufe
    assert cmd == [str(mac / "uv" / "uv-aarch64-apple-darwin" / "uv"), "cache", "clean", "chatterbox-tts", "resemble-perth", "torch"]
    assert k["env"]["UV_CACHE_DIR"] == str(mac / "cache")
    assert not umgebung.chatterbox_da()
    assert umgebung.chatterbox_entfernen(lauf=lambda *a, **k: pytest.fail("nichts mehr zu tun")) == 0


def test_ohne_uv_nur_ordner_und_nichts_bricht(mac):
    (mac / "uv" / "uv-aarch64-apple-darwin" / "uv").unlink()
    assert umgebung.chatterbox_entfernen(lauf=lambda *a, **k: pytest.fail("ohne uv kein Aufräumen im Zwischenspeicher")) > 0
    assert not (mac / "umgebung").exists() and (mac / "cache" / "wheels" / "numpy.whl").exists()

    def kaputt(*a, **k):
        raise OSError("uv fehlt")
    _paket(mac / "umgebung", "torch-2.5.1")
    (mac / "uv" / "uv-aarch64-apple-darwin" / "uv").write_bytes(b"uv")
    umgebung.chatterbox_entfernen(lauf=kaputt)                       # Fehler beim Aufräumen des Zwischenspeichers: kein Absturz


def test_modelle_entfernen_geht_ueber_umgebung(monkeypatch):
    monkeypatch.setattr(umgebung, "chatterbox_entfernen", lambda: 1234)
    monkeypatch.setattr(modelle, "geladen_merken", lambda *a, **k: None)          # schreibt sonst in den echten Ordner der App
    assert modelle.entfernen("chatterbox") == 1234
