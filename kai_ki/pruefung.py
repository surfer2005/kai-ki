"""Herkunft und Prüfsummen (0.1.40, Peter 2026-12-09: „Qwen 4 testen, aber nur aus sicheren Quellen“). Modelldateien sind nicht
signiert — sicher heißt hier: feste Quelle (Hugging-Face-Ablage + Revision = Commit) und je Datei die SHA-256 aus der Hugging-Face-API
(`/api/models/<ablage>?blobs=true` → siblings[].lfs.sha256), fest in der App. Die App lädt genau diese Revision selbst
(`/resolve/<revision>/<datei>`), prüft beim Laden und vor jedem Start (Zwischenspeicher nach Größe + Änderungszeit, damit nicht jedes
Mal 30 GB gelesen werden) und startet ein Modell mit abweichender Datei NICHT. Ebenso das Rechenprogramm (llama.cpp, feste Ausgabe mit
SHA-256 aus der GitHub-API, assets[].digest, selbst nachgerechnet) und die Gewichte von Stimme und Mikrofon (mlx-community).

Neues Modell eintragen: Werte NICHT abschreiben, sondern abrufen (Revision = `sha`, je Datei `lfs.sha256` + `size`) — Bildteil (mmproj)
und bei geteilten Dateien ALLE Teile (-00001-of-0000n …)."""
import hashlib
import json
import os
import threading
import time
from pathlib import Path

from . import einstellungen

# ---------- feste Quellen der Antwort-Modelle (Stand 2026-12-09) ----------
# Je Modell: Ablage, Revision und je Datei (SHA-256, Bytes). Reihenfolge: Modelldatei(en) zuerst, Bildteil (mmproj-…) zuletzt.
QUELLEN = {
    "qwen35-9b": {"repo": "unsloth/Qwen3.5-9B-GGUF", "revision": "3885219b6810b007914f3a7950a8d1b469d598a5", "bild_alt": {"mmproj-BF16.gguf": ("853698ce7aa6c7ba732478bad280240969ddf7b0fcbf93900046f63903a83383", 921705024)}, "dateien": {
        "Qwen3.5-9B-Q4_K_M.gguf": ("03b74727a860a56338e042c4420bb3f04b2fec5734175f4cb9fa853daf52b7e8", 5680522464),
        "mmproj-F16.gguf": ("f70dc3509053962b0d0d3ee8a7eacebf5d60aa560cad78254ae8698516ae029f", 918166080),
    }},
    "qwen3vl-8b": {"repo": "Qwen/Qwen3-VL-8B-Instruct-GGUF", "revision": "f982a07559d4a2f6c8744d840bf6fccab30eea96", "dateien": {
        "Qwen3VL-8B-Instruct-Q4_K_M.gguf": ("67d1659bfe71b89d50b45a4ad1a9e5b997e5bb16ce5da66a6a6167abd569e9e2", 5027784800),
        "mmproj-Qwen3VL-8B-Instruct-Q8_0.gguf": ("c6ba85508d82f42590e6eb77d5340369ab6fecf107a7561d809523d8aa5f3bfd", 752289728),
    }},
    "qwen3vl-8b-q8": {"repo": "Qwen/Qwen3-VL-8B-Instruct-GGUF", "revision": "f982a07559d4a2f6c8744d840bf6fccab30eea96", "dateien": {
        "Qwen3VL-8B-Instruct-Q8_0.gguf": ("0d264b3941185d00a74f75c4245521dae088ff1efc90ab8d1754e83f5844adb0", 8709519456),
        "mmproj-Qwen3VL-8B-Instruct-Q8_0.gguf": ("c6ba85508d82f42590e6eb77d5340369ab6fecf107a7561d809523d8aa5f3bfd", 752289728),
    }},
    "qwen25vl-7b": {"repo": "ggml-org/Qwen2.5-VL-7B-Instruct-GGUF", "revision": "508edd0afaa66bb9e9f40587acc2184f02daf1f6", "dateien": {
        "Qwen2.5-VL-7B-Instruct-Q4_K_M.gguf": ("9258bf05b12686d097ff3b6b18d968ab393649780aa2b3cd67fec43d50554392", 4683072032),
        "mmproj-Qwen2.5-VL-7B-Instruct-Q8_0.gguf": ("2ddb555391bae966e412deab9e07b58afa18bcc06930ba0f1c78a3695ab9e506", 853119712),
    }},
    "qwen25vl-3b": {"repo": "ggml-org/Qwen2.5-VL-3B-Instruct-GGUF", "revision": "5037fcf163dd95d1e41d1974465f0898ed108ca2", "dateien": {
        "Qwen2.5-VL-3B-Instruct-Q4_K_M.gguf": ("d02fe9b69ad8cadbbd228e387667af66612c44bed29ffc8eb1e7caf9ac486c12", 1929901056),
        "mmproj-Qwen2.5-VL-3B-Instruct-Q8_0.gguf": ("980c9b2f78c04e6cff93d277ada09e768394f112d75db3b4e9dea8a69f9fb904", 844757728),
    }},
    "qwen35-27b": {"repo": "unsloth/Qwen3.5-27B-GGUF", "revision": "3221f178a6b842d04f1fb42f1c413534adcc0a6a", "bild_alt": {"mmproj-BF16.gguf": ("29fe388bf3a45b981b2b38b966834f90cbabf998158d75ff1dd1b70a9f5f121c", 931145984)}, "dateien": {
        "Qwen3.5-27B-Q4_K_M.gguf": ("84b5f7f112156d63836a01a69dc3f11a6ba63b10a23b8ca7a7efaf52d5a2d806", 16740812704),
        "mmproj-F16.gguf": ("458bc46d8f275866fde5d88c9c554d9d462a6e8e3a028090d9850e17ab6a1217", 927607040),
    }},
    "qwen35-27b-q8": {"repo": "unsloth/Qwen3.5-27B-GGUF", "revision": "3221f178a6b842d04f1fb42f1c413534adcc0a6a", "bild_alt": {"mmproj-BF16.gguf": ("29fe388bf3a45b981b2b38b966834f90cbabf998158d75ff1dd1b70a9f5f121c", 931145984)}, "dateien": {
        "Qwen3.5-27B-Q8_0.gguf": ("6b0a101b0a86697fe11eabcc1a7db72699a9f3d4b18b6a1ac75ea3fb2c26c450", 28595763104),
        "mmproj-F16.gguf": ("458bc46d8f275866fde5d88c9c554d9d462a6e8e3a028090d9850e17ab6a1217", 927607040),
    }},
    "qwen35-35b-a3b": {"repo": "unsloth/Qwen3.5-35B-A3B-GGUF", "revision": "bc014a17be43adabd7066b7a86075ff935c6a4e2", "bild_alt": {"mmproj-BF16.gguf": ("abe81a7212be307a7723ab47a51a87e5c46d0622273ccb04a6a6feba18b21d63", 902822592)}, "dateien": {
        "Qwen3.5-35B-A3B-Q4_K_M.gguf": ("3b46d1066bc91cc2d613e3bc22ce691dd77e6f0d33c9060690d24ce6de494375", 22016023168),
        "mmproj-F16.gguf": ("a516ab92e8240da4734d68352bdfba84c16e830ee40010b8fac80d69c77272ff", 899283648),
    }},
    "qwen4-35b-a3b": {"repo": "ggml-org/Qwen4-35B-A3B-GGUF", "revision": "a13293c9b6e09d4a3d767b3f5cad8e0b8491eb11", "dateien": {
        "Qwen4-35B-A3B-Q4_K_M-00001-of-00003.gguf": ("3541f3a49fa532033534566924d059f408365636fb0bb7e43743e3a1868e972c", 10948032),
        "Qwen4-35B-A3B-Q4_K_M-00002-of-00003.gguf": ("5adee87dac6970b651dae0221d822f8ffbe99f3dbd49b9f654c750ae091a0634", 27989660224),
        "Qwen4-35B-A3B-Q4_K_M-00003-of-00003.gguf": ("70d8ede707bb6c36bdd91c3d728b76378e61a991177cdcc7b65bee70dde5f5e7", 4897230240),
        "mmproj-Qwen4-35B-A3B-Q8_0.gguf": ("a9a7a9f782a7865bf7df063814d0c7914d4c726979c397f9bcad7bd8a79cc491", 614194208),
    }},
    "gemma4-31b": {"repo": "ggml-org/gemma-4-31B-it-GGUF", "revision": "f39d380138390ea246513ff0f087352f3cfc3a1b", "dateien": {
        "gemma-4-31B-it-Q4_0.gguf": ("031dc1c5fa9c5a0abbf3c39c5173fb2af65f5ac2dc2a090268561d3c72dcd834", 17992313088),
        "mmproj-gemma-4-31B-it-Q8_0.gguf": ("8872f1dd7ba6a750a039c04b45812511f4ecf004e229420cea58c8049a970fb6", 809541728),
    }},
    "qwen38-27b": {"repo": "ggml-org/Qwen3.8-27B-GGUF", "revision": "04022f64f79dd60cc01a1916a0021683f6bf5a06", "dateien": {
        "Qwen3.8-27B-Q4_K_M.gguf": ("53c76c79094c8f908c185c12a7b341454be014f18bf43f140c4589890657c8cb", 19403678976),
        "mmproj-Qwen3.8-27B-Q8_0.gguf": ("2e968a6af97ce35d8971890b257b9b7edabf20ad91450501fa53162a19ee33eb", 629247008),
    }},
}

# ---------- Stimme und Mikrofon (mlx-community, Hugging-Face-Zwischenspeicher der jeweiligen Python-Umgebung) ----------
# Geprüft werden die Gewichte (LFS-Dateien); kleine Text-Dateien (config.json …) enthalten keinen ausführbaren Inhalt.
SPRACH_QUELLEN = {
    "mlx-community/Qwen3-TTS-12Hz-1.7B-Base-bf16": {"revision": "a6eb4f68e4b056f1215157bb696209bc82a6db48", "dateien": {
        "model.safetensors": ("81fb76175ff74e69be25fef2cc3e54f016df3034f1514c8e1c89da06a3510cff", 3857414009),
        "speech_tokenizer/model.safetensors": ("836b7b357f5ea43e889936a3709af68dfe3751881acefe4ecf0dbd30ba571258", 682293092),
    }},
    "mlx-community/Qwen3-TTS-12Hz-1.7B-VoiceDesign-bf16": {"revision": "7d3824abff87e49756bb0f83fb5411de75d160c4", "dateien": {
        "model.safetensors": ("96ae28bec2205ec0b5e0c750bea2b8a5deac4f14d33a8a25a5f753299486b70e", 3833402589),
        "speech_tokenizer/model.safetensors": ("836b7b357f5ea43e889936a3709af68dfe3751881acefe4ecf0dbd30ba571258", 682293092),
    }},
    "mlx-community/Qwen3-TTS-12Hz-0.6B-Base-8bit": {"revision": "50f45ef0047cde7e84c2ef04326acb8ada2436a7", "dateien": {
        "model.safetensors": ("9488e7005cc0cf44f8804eb543668d0763bb1c649ce6f1eddc663519524b3182", 1304461214),
        "speech_tokenizer/model.safetensors": ("836b7b357f5ea43e889936a3709af68dfe3751881acefe4ecf0dbd30ba571258", 682293092),
    }},
    "mlx-community/whisper-large-v3-turbo": {"revision": "a4aaeec0636e6fef84abdcbe3544cb2bf7e9f6fb", "dateien": {
        "weights.safetensors": ("951ed3fc1203e6a62467abb2144a96ce7eafca8fa77e3704fdb8635ff3e7f8a6", 1613977612),
    }},
}

# ---------- vorgemerkt: Qwen4 35B-A3B als MLX-Fassung (Peter 2026-12-09, Vergleich mit llama.cpp) ----------
# NOCH NICHT in der Modellliste: die Fassung wurde mit dem unveröffentlichten Zweig von mlx-lm (PR 2141, offen) erzeugt; mlx-vlm 0.8.4
# kennt qwen4_moe, ob es diese Ablage lädt, ist auf einem Mac zu prüfen. Werte hier, damit ein späterer MLX-Weg dieselbe Prüfung hat.
# „git:…“ = Git-Blob-SHA-1 kleiner Textdateien (kein LFS), sonst SHA-256.
MLX_VORGEMERKT = {"mlx-community/Qwen4-35B-A3B-4bit": {"revision": "8f55c0174eea7d6ee46ccaefdc1b59b219800209", "dateien": {
    "chat_template.jinja": ("git:b197b4ac286fe3d94b5958305738eb4467f7fd0c", 11897),
    "config.json": ("git:5db7f48126571555a513fc3a2b60a577ca0d0027", 4765),
    "generation_config.json": ("git:8fd7f7dbbded6006f8dd45e83fca0bafe48f4a04", 201),
    "merges.txt": ("git:082fa0b34cdf962184f3a67d538477c5dc2ee7d8", 3600846),
    "model-00001-of-00007.safetensors": ("5e92b2bce2d6d16b1109e88368a5a9719742e28a30ff00ebe3d8fa8715ffaa46", 4840536296),
    "model-00002-of-00007.safetensors": ("6394247eb54b945dd0d29cd29fc77a26573575d419c73c8b8075d63b89e89cbd", 5040107375),
    "model-00003-of-00007.safetensors": ("677267e5808516df50aacf7ea9b388156901aac6b70c77a781708c6fe4c421bd", 5309039490),
    "model-00004-of-00007.safetensors": ("cab1e494c925968c31be7502034576f4046c26e71fc23ee6f59a40063317c229", 5269865294),
    "model-00005-of-00007.safetensors": ("cce33105d02b5ce64e8d4d45ddda0e90c760be25c1c683255510d903691ba8c2", 5266925558),
    "model-00006-of-00007.safetensors": ("27fecdee1a97dc43e943c2541e0989b3e23c1c977df691f3a7332986e0ce62bc", 5360164735),
    "model-00007-of-00007.safetensors": ("dc74cdf43a2e5f072801154001fe05b290117a73d8d6def012bfe8b3ade488a3", 1068319037),
    "model.safetensors.index.json": ("git:2ce82d6978e082662316ee581408b9d5ef6b5077", 251324),
    "preprocessor_config.json": ("git:dd2ec73d9ed74b0d90b5db1a4bb0114e8a3ce600", 348),
    "tokenizer.json": ("acfb8b5f1aefe5b6705cb33f4bd82e0525efcd6c26658f26a15397696983262e", 13305274),
    "tokenizer_config.json": ("git:3d4cff7c4b6ccdd4b1eecebdd23568b6508997ca", 8645),
    "video_preprocessor_config.json": ("git:3fa9225863807683f66050c9e1a39406bc524837", 343),
    "vocab.json": ("git:c36b3f76fb349636411f482a284d25df1bf7fdd1", 6970804),
}}}

# ---------- Rechenprogramm llama.cpp (fest, geprüft) ----------
# b13104 (2026-12-09) enthält qwen4_moe (PR 33626, gemergt 2026-12-03). SHA-256 = GitHub assets[].digest, selbst nachgerechnet.
LLAMA = {"tag": "b13104",
         "url": "https://github.com/ggml-org/llama.cpp/releases/download/b13104/llama-b13104-bin-macos-arm64.tar.gz",
         "sha256": "559333ba5472d4fad64994eb354db987545db9347bb1cf30948b400c6effd009", "bytes": 17257257}


class PruefFehler(Exception):
    """Datei fehlt oder ihre Prüfsumme weicht ab — das Modell wird nicht gestartet."""


def llama_nummer(tag: str | None) -> int:
    """„b13104“ → 13104 (unbekannt/leer → 0, also immer „älter“)."""
    t = (tag or "").strip().lower()
    return int(t[1:]) if t.startswith("b") and t[1:].isdigit() else 0


def url(key: str, datei: str) -> str:
    q = QUELLEN[key]
    return f"https://huggingface.co/{q['repo']}/resolve/{q['revision']}/{datei}"


def flach_name(key: str, datei: str) -> str:
    """Ablage im Modell-Ordner wie llama.cpp sie früher (flach) anlegte: „unsloth_Qwen3.5-9B-GGUF_Qwen3.5-9B-Q4_K_M.gguf“ — geteilte
    Dateien behalten ihr „-0000i-of-0000n.gguf“, damit llama.cpp die übrigen Teile neben dem ersten findet."""
    return QUELLEN[key]["repo"].replace("/", "_") + "_" + datei


def ist_bildteil(datei: str) -> bool:
    return "mmproj" in Path(datei).name.lower()


def finden(key: str, datei: str, ordner: Path) -> Path | None:
    """Wo liegt diese Datei des Modells im Modell-Ordner? Flach (`flach_name`, auch von älteren llama.cpp) oder in der
    Hugging-Face-Ablage („models--org--name/snapshots/<rev>/<datei>“, neuere llama.cpp). Halbe Downloads zählen nicht."""
    f = ordner / flach_name(key, datei)
    if f.is_file():
        return f
    hub = ordner / ("models--" + QUELLEN[key]["repo"].replace("/", "--")) / "snapshots"
    if hub.is_dir():
        for snap in sorted(hub.iterdir(), key=lambda p: p.name != QUELLEN[key]["revision"]):   # die feste Revision zuerst
            p = snap / datei
            if p.is_file():
                return p
    return None



def dateien(key: str, ordner: Path) -> dict:
    """Die Dateien, die für dieses Modell gelten → {datei: (sha256, bytes)}. Der Bildteil darf eine hinterlegte Alternative sein
    („bild_alt“, gleiche Ablage + Revision, eigene Prüfsumme): ältere App-Fassungen ließen llama.cpp laden, das je nach Version
    mmproj-BF16 statt mmproj-F16 holte (Mac mini 10.12.2026: Qwen3.5 27B Q8 lag vollständig da, galt aber als „nicht geladen“).
    Liegt der hinterlegte Bildteil nicht in voller Größe da, eine Alternative aber schon, gilt die Alternative."""
    q = QUELLEN[key]
    raus = dict(q["dateien"])
    for datei, (sha, groesse) in q["dateien"].items():
        if not ist_bildteil(datei) or _da(key, datei, groesse, ordner):
            continue
        for alt, (asha, agroesse) in (q.get("bild_alt") or {}).items():
            if _da(key, alt, agroesse, ordner):
                raus = {(alt if d == datei else d): ((asha, agroesse) if d == datei else w) for d, w in raus.items()}
                break
    return raus


def _da(key: str, datei: str, groesse: int, ordner: Path) -> bool:
    p = finden(key, datei, ordner)
    try:
        return p is not None and p.stat().st_size == groesse
    except OSError:
        return False

# ---------- Prüfen mit Zwischenspeicher ----------
_sperre = threading.Lock()


def _merkdatei() -> Path:
    return einstellungen.ORDNER / "pruefsummen.json"


def _merk_lesen() -> dict:
    try:
        return json.loads(_merkdatei().read_text("utf-8"))
    except (OSError, ValueError):
        return {}


def merken(pfad: Path, sha: str) -> None:
    """Prüfsumme einer Datei festhalten (Schlüssel: echter Pfad; gilt, solange Größe und Änderungszeit gleich bleiben)."""
    echt = Path(pfad).resolve()
    st = echt.stat()
    with _sperre:
        d = _merk_lesen()
        d[str(echt)] = {"groesse": st.st_size, "mtime_ns": st.st_mtime_ns, "sha256": sha}
        try:
            einstellungen.ORDNER.mkdir(parents=True, exist_ok=True)
            tmp = _merkdatei().with_suffix(".tmp"); tmp.write_text(json.dumps(d, indent=1), "utf-8"); tmp.replace(_merkdatei())
        except OSError:
            pass


def sha256(pfad: Path, fortschritt=lambda gelesen: None, halt: threading.Event | None = None) -> str:
    """SHA-256 einer Datei — aus dem Zwischenspeicher, wenn Größe + Änderungszeit gleich sind, sonst lesen (und merken)."""
    echt = Path(pfad).resolve()
    st = echt.stat()
    alt = _merk_lesen().get(str(echt))
    if alt and alt.get("groesse") == st.st_size and alt.get("mtime_ns") == st.st_mtime_ns and alt.get("sha256"):
        return alt["sha256"]
    h, n, letzt = hashlib.sha256(), 0, 0.0
    with open(echt, "rb") as f:
        while True:
            if halt is not None and halt.is_set():
                raise PruefFehler("abgebrochen")
            b = f.read(8 << 20)
            if not b:
                break
            h.update(b); n += len(b)
            if time.time() - letzt > 1:
                letzt = time.time(); fortschritt(n)
    wert = h.hexdigest()
    merken(echt, wert)
    return wert


def datei_pruefen(pfad: Path, soll_sha: str, soll_bytes: int, anzeige: str, fortschritt=lambda gelesen: None) -> None:
    """Größe (schnell) und SHA-256 einer Datei gegen die hinterlegten Werte — sonst PruefFehler mit klarer Meldung."""
    try:
        groesse = Path(pfad).stat().st_size
    except OSError:
        raise PruefFehler(f"{anzeige} fehlt") from None
    if groesse != soll_bytes:
        raise PruefFehler(f"{anzeige}: Größe {groesse:,} statt {soll_bytes:,} Bytes — Prüfsumme stimmt nicht".replace(",", "."))
    ist = sha256(pfad, fortschritt)
    if ist != soll_sha:
        raise PruefFehler(f"{anzeige}: Prüfsumme stimmt nicht (SHA-256 {ist[:12]}… statt {soll_sha[:12]}…)")


def vollstaendig(key: str, ordner: Path) -> bool:
    """Liegen alle hinterlegten Dateien des Modells in voller Größe da? (schnell, ohne Prüfsumme)"""
    for datei, (_sha, groesse) in dateien(key, ordner).items():
        p = finden(key, datei, ordner)
        try:
            if p is None or p.stat().st_size != groesse:
                return False
        except OSError:
            return False
    return True


def bestaetigt(key: str, ordner: Path) -> bool:
    """Liegt das Modell vollständig da UND ist jede Datei schon einmal mit passender SHA-256 bestätigt (Zwischenspeicher, gleiche Größe
    und Änderungszeit)? Liest keine Datei — für das Lebenszeichen an KAI (`modelle`), alle 30 s."""
    if key not in QUELLEN:
        return False
    merk = _merk_lesen()
    for datei, (sha, groesse) in dateien(key, ordner).items():
        p = finden(key, datei, ordner)
        if p is None:
            return False
        try:
            echt = p.resolve(); st = echt.stat()
        except OSError:
            return False
        m = merk.get(str(echt)) or {}
        if st.st_size != groesse or m.get("groesse") != st.st_size or m.get("mtime_ns") != st.st_mtime_ns or m.get("sha256") != sha:
            return False
    return True


def modell_pruefen(key: str, ordner: Path, fortschritt=lambda text, prozent: None) -> dict[str, Path]:
    """Alle Dateien eines Antwort-Modells prüfen → {datei: Pfad}. Fehlt eine oder weicht ihre Prüfsumme ab: PruefFehler."""
    gilt = dateien(key, ordner)
    gesamt = sum(b for _s, b in gilt.values()) or 1
    fertig, raus = 0, {}
    for datei, (sha, groesse) in gilt.items():
        p = finden(key, datei, ordner)
        if p is None:
            raise PruefFehler(f"{datei} fehlt — Modell unter Einstellungen → Modelle laden")
        datei_pruefen(p, sha, groesse, datei,
                      lambda n, f=fertig: fortschritt(f"Prüfe Modelldateien (SHA-256) … {min(99, int((f + n) * 100 / gesamt))} %", None))
        fertig += groesse
        raus[datei] = p
    return raus


# ---------- Stimme/Mikrofon im Hugging-Face-Zwischenspeicher ----------

def hub_snapshot(hf_home: Path, repo: str) -> Path | None:
    """Ordner des geladenen Stands (refs/main → snapshots/<commit>) im Zwischenspeicher `hf_home/hub`."""
    d = Path(hf_home) / "hub" / ("models--" + repo.replace("/", "--"))
    try:
        rev = (d / "refs" / "main").read_text().strip()
    except OSError:
        return None
    s = d / "snapshots" / rev
    return s if s.is_dir() else None


def hub_pruefen(hf_home: Path, repo: str) -> None:
    """Gewichte eines Sprech-/Hörmodells gegen die hinterlegten SHA-256 prüfen. Kein Eintrag → nichts zu prüfen."""
    q = SPRACH_QUELLEN.get(repo)
    if not q:
        return
    snap = hub_snapshot(hf_home, repo)
    if snap is None:
        raise PruefFehler(f"{repo} ist nicht vollständig geladen")
    for datei, (sha, groesse) in q["dateien"].items():
        datei_pruefen(snap / datei, sha, groesse, f"{repo.split('/')[-1]}/{datei}")


def merk_entfernen(pfade) -> None:
    """Einträge gelöschter Dateien aus dem Zwischenspeicher nehmen."""
    with _sperre:
        d = _merk_lesen()
        for p in pfade:
            d.pop(str(Path(p).resolve()), None)
            d.pop(str(p), None)
        try:
            if _merkdatei().exists():
                _merkdatei().write_text(json.dumps(d, indent=1), "utf-8")
        except OSError:
            pass


