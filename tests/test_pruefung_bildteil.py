"""Mac mini 10.12.2026: Qwen3.5 27B Q8 lag vollständig in der Hugging-Face-Ablage, aber mit mmproj-BF16 statt mmproj-F16 (so hatte
llama.cpp in älteren App-Fassungen geladen) — 0.1.40/0.1.41 zeigten „nicht geladen“. Der BF16-Bildteil gilt jetzt als Alternative."""
from kai_ki import pruefung


def _ablage(ordner, key, dateien):
    q = pruefung.QUELLEN[key]
    hub = ordner / ("models--" + q["repo"].replace("/", "--"))
    snap = hub / "snapshots" / q["revision"]; blobs = hub / "blobs"
    snap.mkdir(parents=True); blobs.mkdir(parents=True)
    for name, groesse in dateien.items():
        b = blobs / ("x" + name)
        with open(b, "wb") as f:
            f.truncate(groesse)
        (snap / name).symlink_to(b)


def test_bf16_bildteil_gilt(tmp_path):
    key = "qwen35-27b-q8"
    haupt = "Qwen3.5-27B-Q8_0.gguf"
    _ablage(tmp_path, key, {haupt: pruefung.QUELLEN[key]["dateien"][haupt][1],
                            "mmproj-BF16.gguf": pruefung.QUELLEN[key]["bild_alt"]["mmproj-BF16.gguf"][1]})
    assert pruefung.vollstaendig(key, tmp_path)
    gilt = pruefung.dateien(key, tmp_path)
    assert "mmproj-BF16.gguf" in gilt and "mmproj-F16.gguf" not in gilt
    assert list(gilt)[0] == haupt                     # Modelldatei bleibt vorn (Startreihenfolge)


def test_ohne_bildteil_nicht_vollstaendig(tmp_path):
    key = "qwen35-27b-q8"
    haupt = "Qwen3.5-27B-Q8_0.gguf"
    _ablage(tmp_path, key, {haupt: pruefung.QUELLEN[key]["dateien"][haupt][1]})
    assert not pruefung.vollstaendig(key, tmp_path)
    assert "mmproj-F16.gguf" in pruefung.dateien(key, tmp_path)   # nachgeladen wird der hinterlegte F16
