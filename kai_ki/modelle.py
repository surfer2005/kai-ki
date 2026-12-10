"""Modelle auf diesem Mac (0.1.27, Peter 2026-12-02, Klick-Dummy https://claude.ai/artifact/7TKBuHUbg7i4PK97y6vAEA): EINE Liste
von allem, was die App lädt — Antwort-Modelle (llama.cpp), Vorlesen (Qwen3-TTS) und Mikrofon (Whisper) — mit Größe,
Stand und den Wegen zum Laden und Entfernen. Regel (Peter): Auswahlfelder zeigen NUR, was hier „auf dem Mac“ ist; geladen wird
nur über „Laden“ in Einstellungen → Modelle (im Hintergrund, KAI und Chat rechnen weiter)."""
import os
import shutil
import subprocess
import threading
import time
from pathlib import Path

from . import engine
from .einstellungen import MODELLE, geladen_liste, geladen_merken, modelle_verfuegbar

TTS_GB = 4.5                         # Qwen3-TTS 1.7B bf16 je Modell (Hugging Face, mlx-community, gut 4,5 GB)
SCHNELL_GB = 2.0                     # Qwen3-TTS 0.6B 8 bit samt Sprach-Tokenizer (Hugging Face, mlx-community, 1,99 GB)


def antwort_eintraege() -> list[dict]:
    raus = []
    for k, m in modelle_verfuegbar().items():
        raus.append({"id": f"llm:{k}", "key": k, "gruppe": "Antworten", "name": m["name"], "groesse": m.get("groesse", ""),
                     "gb": (m.get("bytes") or 0) / 1e9, "ram": m.get("ram"), "eigen": bool(m.get("datei"))})
    return raus


# Gruppen nach Zweck (0.1.35, Klick-Dummy „KAI KI“ Version 8, Einstellungen → Allgemein → „Modelle auf diesem Mac“)
NICHT_MEHR = "Nicht mehr benutzt"
ZWECK = {"qwen-klon": "spricht die Männerstimme — Vertonen (Erklärvideos, Hörprobe); Vorlesen nur, solange „schnell“ fehlt",
         "qwen-schnell": "liest Antworten vor — schneller, gleiche Männerstimme; fehlt es, liest Qwen3-TTS vor",
         "qwen-entwurf": "nur einmal nötig, um die Männerstimme zu erzeugen — danach entfernbar",
         "whisper": "erkennt gesprochene Fragen",
         "chatterbox": "wird nicht mehr benutzt — „Entfernen …“ löscht Modell und eigene Python-Umgebung; was Vorlesen, Mikrofon und "
                       "Training gemeinsam brauchen, bleibt"}


def eintraege() -> list[dict]:
    """Alle Modelle in der Reihenfolge der Anzeige: Antworten · Vorlesen · Mikrofon · (Nicht mehr benutzt: Chatterbox)."""
    return antwort_eintraege() + [
        {"id": "qwen-klon", "gruppe": "Vorlesen", "name": "Qwen3-TTS", "groesse": "ca. 4,5 GB", "gb": TTS_GB},
        {"id": "qwen-schnell", "gruppe": "Vorlesen", "name": "Qwen3-TTS schnell (Vorlesen)", "groesse": "ca. 2 GB", "gb": SCHNELL_GB},
        {"id": "qwen-entwurf", "gruppe": "Vorlesen", "name": "Qwen3-TTS Stimmentwurf", "groesse": "ca. 4,5 GB", "gb": TTS_GB},
        {"id": "whisper", "gruppe": "Mikrofon", "name": "Whisper", "groesse": "ca. 1,6 GB", "gb": 1.6},
        {"id": "chatterbox", "gruppe": NICHT_MEHR, "name": "Chatterbox", "groesse": "", "gb": 0, "nur_entfernen": True},
    ]


def eintrag(mid: str) -> dict | None:
    return next((e for e in eintraege() if e["id"] == mid), None)


def _hf_da(ordner: Path, repo: str) -> bool:
    """Liegt ein Modell im Hugging-Face-Zwischenspeicher (…/hub/models--org--name) eines Sprechers/Hörers?"""
    d = ordner / "hub" / ("models--" + repo.replace("/", "--"))
    if not d.exists():
        return False
    return any(f.suffix in (".safetensors", ".npz") for f in d.rglob("*") if not f.name.endswith(".incomplete"))


def auf_dem_mac(mid: str) -> bool:
    if mid.startswith("llm:"):
        return engine.auf_dem_mac(mid[4:])
    return _da(mid) or mid in geladen_liste()


def _da(mid: str) -> bool:
    if mid in QWEN_REPO:
        from . import sprecher_qwen as q
        return q.MARKE.exists() and _hf_da(q.QWEN / "hf", qwen_repo(mid))
    if mid == "chatterbox":
        from . import umgebung
        return umgebung.chatterbox_da()
    if mid == "whisper":
        from . import hoerer as h
        return h.MARKE.exists() and _hf_da(h.HOERER / "hf", h.MODELL)
    return False


QWEN_REPO = ("qwen-klon", "qwen-entwurf", "qwen-schnell")


def qwen_repo(mid: str) -> str:
    """Hugging-Face-Name eines Qwen3-TTS-Eintrags."""
    from . import sprecher_qwen as q
    return {"qwen-klon": q.MODELL_KLON, "qwen-entwurf": q.MODELL_ENTWURF, "qwen-schnell": q.MODELL_SCHNELL}[mid]


def passt(e: dict, ram: int | None) -> bool:
    """Trägt dieser Mac das Modell überhaupt (Mac-mini-Modelle brauchen mehr Arbeitsspeicher)?"""
    return not e.get("ram") or (ram or 0) >= e["ram"]


def parallel_passt(kai_key: str, chat_key: str, ram: int | None) -> bool:
    """Darf der Chat ein EIGENES Antwort-Modell neben dem des KAI-Dienstes laufen lassen? Beide Modelle + 14 GB für Fragen,
    Sprecher und System — auf dem MacBook Air (16 GB) nie, auf dem Mac mini (64 GB) meist."""
    if not ram:
        return False
    gb = lambda k: (MODELLE.get(k, {}).get("bytes") or 0) / 1e9  # noqa: E731
    ram_chat = MODELLE.get(chat_key, {}).get("ram") or 0
    return ram >= gb(kai_key) + gb(chat_key) + 14 and ram >= ram_chat


def gb_text(b: float) -> str:
    """1.234.567.890 Bytes → „1,2“ (nur die Zahl, deutsch)."""
    return f"{b / 1e9:.1f}".replace(".", ",")


STILL_S = 180                        # so lange ohne neue Bytes → „hängt“ melden (Peter 02.12.: „lädt, aber kein Fortschritt“)


def _snapshot(python: Path, hf_home: Path, repo: str, fortschritt, erwartet_gb: float, halt: threading.Event, log: Path) -> None:
    """Modell eines Sprechers/Hörers mit dessen eigener Python-Umgebung herunterladen (huggingface_hub — genau der Zwischenspeicher,
    den mlx-audio bzw. mlx-whisper beim Start benutzt). Ausgaben gehen in `log` (nie in eine ungelesene Leitung); steht der Download
    STILL_S Sekunden, sagt der Stand das, statt bei 0 % zu bleiben."""
    code = "import sys\nfrom huggingface_hub import snapshot_download\nprint(snapshot_download(sys.argv[1]), flush=True)\n"
    hf_home.mkdir(parents=True, exist_ok=True)
    anfang = engine.ordner_bytes(hf_home)
    env = {**os.environ, "HF_HOME": str(hf_home), "HF_HUB_DISABLE_PROGRESS_BARS": "1"}
    with open(log, "a", encoding="utf-8") as f:
        f.write(f"\n--- {time.strftime('%Y-%m-%d %H:%M:%S')} Laden {repo} nach {hf_home}\n"); f.flush()
        proc = subprocess.Popen([str(python), "-c", code, repo], env=env, stdout=f, stderr=subprocess.STDOUT)
        vorher, geaendert, beginn = anfang, time.time(), time.time()
        try:
            while proc.poll() is None:
                if halt.is_set():
                    proc.terminate(); raise RuntimeError("abgebrochen")
                jetzt = engine.ordner_bytes(hf_home)
                if jetzt != vorher:
                    vorher, geaendert = jetzt, time.time()
                neu = max(0, jetzt - anfang)
                pz = min(99, int(neu * 100 / (erwartet_gb * 1e9))) if erwartet_gb else 0
                text = (f"Download {gb_text(neu)} von ca. {gb_text(erwartet_gb * 1e9)} GB ({pz} %)"
                        + engine.tempo_text(neu, int(erwartet_gb * 1e9), time.time() - beginn))
                still = int(time.time() - geaendert)
                if still >= STILL_S:
                    text += f" — seit {still // 60} min kein Fortschritt (Netz? Protokoll: {log.name})"
                fortschritt(text, pz)
                time.sleep(1)
            if proc.returncode != 0:
                f.flush()
                raise RuntimeError(f"Download fehlgeschlagen (Code {proc.returncode}) — " + _ende(log))
        finally:
            if proc.poll() is None:
                proc.kill()


def _ende(log: Path, n: int = 300) -> str:
    try:
        return log.read_text("utf-8", errors="replace")[-n:].strip()
    except OSError:
        return f"siehe {log}"


def laden(mid: str, fortschritt=lambda text, prozent: None, halt: threading.Event | None = None) -> None:
    """Ein Modell auf den Mac holen — ohne es zu starten (nur Laden, im Hintergrund)."""
    halt = halt or threading.Event()
    melden = lambda t: fortschritt(t, None)  # noqa: E731
    if auf_dem_mac(mid):
        return
    if mid.startswith("llm:"):
        engine.herunterladen(mid[4:], fortschritt=fortschritt, halt=halt, melden=melden)
    elif mid in QWEN_REPO:
        from . import sprecher_qwen as q
        q.einrichten(melden)
        _snapshot(q.PYTHON, q.QWEN / "hf", qwen_repo(mid), fortschritt, SCHNELL_GB if mid == "qwen-schnell" else TTS_GB, halt,
                  q.QWEN / "laden.log")
        q.gewichte_pruefen(q.QWEN / "hf", qwen_repo(mid))      # 0.1.40: feste SHA-256, sonst gilt es nicht als geladen
    elif mid == "whisper":
        from . import hoerer as h
        h.einrichten(melden)
        _snapshot(h.PYTHON, h.HOERER / "hf", h.MODELL, fortschritt, 1.6, halt, h.HOERER / "laden.log")
        h.gewichte_pruefen(h.HOERER / "hf", h.MODELL)
    else:                                         # auch „chatterbox“: wird nicht mehr benutzt, nur noch entfernt (0.1.35)
        raise ValueError(f"Unbekanntes Modell: {mid}")
    geladen_merken(mid)


def entfernen(mid: str) -> int:
    """Modell vom Mac löschen → freigegebene Bytes. Ob es gerade benutzt wird, prüft der Aufrufer."""
    if mid.startswith("llm:"):
        return engine.entfernen(mid[4:])
    geladen_merken(mid, False)

    def weg(d: Path) -> int:
        n = engine.ordner_bytes(d) if d.exists() else 0
        shutil.rmtree(d, ignore_errors=True)
        return n
    if mid in QWEN_REPO:
        from . import sprecher_qwen as q
        return weg(q.QWEN / "hf" / "hub" / ("models--" + qwen_repo(mid).replace("/", "--")))
    if mid == "chatterbox":                       # ganz: Modell, eigene Umgebung, Marke, Protokoll, nur-eigene Pakete (umgebung.py)
        from . import umgebung
        return umgebung.chatterbox_entfernen()
    if mid == "whisper":
        from . import hoerer as h
        return weg(h.HOERER / "hf" / "hub" / ("models--" + h.MODELL.replace("/", "--")))
    return 0


def belegt_bytes(mid: str) -> int:
    """Platz, den ein geladenes Modell auf dem Mac belegt (für die Anzeige)."""
    if mid.startswith("llm:"):
        n = 0
        for f in engine.gguf_dateien(mid[4:]):
            try:
                n += f.stat().st_size
            except OSError:
                pass
        return n
    return 0
