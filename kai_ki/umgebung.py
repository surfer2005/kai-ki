"""Gemeinsame Werkzeuge für die Python-Umgebungen der App (ab 0.1.35; bis 0.1.34 in sprecher.py, zusammen mit Chatterbox):
uv (Astral, offizielle Ausgabe von GitHub) legt für Stimme (Qwen3-TTS), Hören (Whisper) und Training je eine eigene Umgebung an.
Python-Grundinstallation und Paket-Zwischenspeicher liegen GEMEINSAM unter `sprecher/` (der Ordnername stammt aus der Zeit, als dort
Chatterbox lag — er bleibt, damit vorhandene Einrichtungen weiterlaufen).

Chatterbox (bis 0.1.33 der Sprecher der App) wird nicht mehr benutzt (Peter 2026-12-05, Klick-Dummy „KAI KI“ Version 8): hier stehen
nur noch die Wege, ihn zu erkennen und GANZ zu entfernen — Modell, eigene Python-Umgebung, Marke, Protokoll, alte Stimmproben und die
Pakete im Zwischenspeicher, die nur er brauchte. NIE gelöscht werden `sprecher/python`, `sprecher/uv` und `sprecher/cache` als
Ganzes: darauf laufen Qwen3-TTS, Whisper und das Training."""
import json
import os
import re
import shutil
import subprocess
import tarfile
import tempfile
from pathlib import Path

import requests

from .einstellungen import ORDNER

UV_VERSION = "0.5.11"
UV_URL = f"https://github.com/astral-sh/uv/releases/download/{UV_VERSION}/uv-aarch64-apple-darwin.tar.gz"
WERKZEUG = ORDNER / "sprecher"                 # uv, Python-Grundinstallation, Paket-Zwischenspeicher (gemeinsam)
# uv legt Python und Paket-Zwischenspeicher gemeinsam ab (Stimme, Hören und Training teilen sie)
UV_ENV = {"UV_PYTHON_INSTALL_DIR": str(WERKZEUG / "python"), "UV_CACHE_DIR": str(WERKZEUG / "cache")}
GEMEINSAM = ("python", "uv", "cache")          # Unterordner von WERKZEUG, die NIE mit Chatterbox gelöscht werden

# Chatterbox (nicht mehr benutzt): was nur ihm gehörte
CHATTERBOX_UMGEBUNG = WERKZEUG / "umgebung"
CHATTERBOX_HF = WERKZEUG / "hf"
CHATTERBOX_LOG = WERKZEUG / "sprecher.log"
CHATTERBOX_DIENST = WERKZEUG / "dienst.py"


class SprecherFehler(Exception):
    pass


def antwort_lesen(strom) -> dict | None:
    """Nächste JSON-Antwort eines Dienstes; andere Zeilen überspringen. None = Dienst beendet."""
    while True:
        zeile = strom.readline()
        if not zeile:
            return None
        try:
            d = json.loads(zeile)
            if isinstance(d, dict):
                return d
        except ValueError:
            continue


def saetze(text: str, laenge: int = 260) -> list[str]:
    """Text in sprechbare Stücke: an Satzenden trennen, kurze Sätze zusammenlegen, überlange an Kommas teilen."""
    roh = [s.strip() for s in re.split(r"(?<=[.!?…:])\s+", re.sub(r"\s+", " ", text or "").strip()) if s.strip()]
    stuecke = []
    for s in roh:
        while len(s) > laenge:                              # sehr lange Sätze an einem Komma vor der Grenze teilen
            k = s.rfind(", ", 0, laenge)
            k = k + 1 if k > 40 else laenge
            stuecke.append(s[:k].strip()); s = s[k:].strip()
        if s:
            stuecke.append(s)
    zusammen = []
    for s in stuecke:
        if zusammen and len(zusammen[-1]) + 1 + len(s) <= laenge and len(zusammen[-1]) < 60:
            zusammen[-1] += " " + s
        else:
            zusammen.append(s)
    return zusammen


def ordner_bytes(p: Path) -> int:
    try:
        return sum(f.stat().st_size for f in p.rglob("*") if f.is_file() and not f.is_symlink())
    except OSError:
        return 0


def uv_pfad() -> Path:
    return WERKZEUG / "uv" / "uv-aarch64-apple-darwin" / "uv"


def uv_holen(melden=print) -> Path:
    """Werkzeug uv (Astral, offizielle Ausgabe) — legt Python-Umgebungen für Stimme, Hören und Training an."""
    WERKZEUG.mkdir(parents=True, exist_ok=True)
    uv = uv_pfad()
    if not uv.exists():
        melden("Werkzeug uv wird geladen …")
        d = requests.get(UV_URL, timeout=300, headers={"User-Agent": "KAI-KI"}); d.raise_for_status()
        ziel = WERKZEUG / "uv"; ziel.mkdir(exist_ok=True)
        with tempfile.TemporaryFile() as tf:
            tf.write(d.content); tf.seek(0)
            with tarfile.open(fileobj=tf, mode="r:gz") as t:
                t.extractall(ziel, filter="data")
        uv.chmod(0o755)
    return uv


# ---------- Chatterbox ganz entfernen ----------
def chatterbox_da() -> bool:
    """Liegt noch etwas von Chatterbox auf dem Mac (Umgebung, Modell oder Marke)?"""
    hf = CHATTERBOX_HF
    return (CHATTERBOX_UMGEBUNG.exists() or (hf.exists() and any(hf.iterdir())) or any(WERKZEUG.glob("eingerichtet-*")))


def pakete(umgebung: Path) -> set[str]:
    """Paketnamen einer Python-Umgebung (aus den *.dist-info-Ordnern), vereinheitlicht wie pip: klein, „_“ und „.“ → „-“."""
    namen = set()
    for d in umgebung.glob("lib/python*/site-packages/*.dist-info"):
        m = re.match(r"(.+?)-\d", d.name[: -len(".dist-info")])
        n = (m.group(1) if m else d.name[: -len(".dist-info")])
        namen.add(re.sub(r"[-_.]+", "-", n).lower())
    return namen


def andere_umgebungen() -> list[Path]:
    """Die Umgebungen, die weiter gebraucht werden (Stimme, Hören, Training) — ihre Pakete bleiben im Zwischenspeicher."""
    raus = []
    for p in (ORDNER / "sprecher-qwen" / "umgebung", ORDNER / "hoerer" / "umgebung", ORDNER / "training" / "venv-mlx",
              ORDNER / "training" / "venv-gguf"):
        if p.exists():
            raus.append(p)
    return raus


def nur_chatterbox_pakete() -> list[str]:
    """Pakete, die NUR in der Chatterbox-Umgebung lagen (in keiner anderen Umgebung der App)."""
    if not CHATTERBOX_UMGEBUNG.exists():
        return []
    andere: set[str] = set()
    for p in andere_umgebungen():
        andere |= pakete(p)
    return sorted(pakete(CHATTERBOX_UMGEBUNG) - andere)


def chatterbox_entfernen(lauf=subprocess.run) -> int:
    """Chatterbox ganz vom Mac nehmen → frei gewordene Bytes. Gelöscht werden: Modell (`sprecher/hf`), eigene Umgebung
    (`sprecher/umgebung`), Marke(n) `eingerichtet-*`, Protokoll, Dienst-Skript, alte Stimmproben (*.wav, *.probe.wav) und aus dem
    gemeinsamen Zwischenspeicher NUR die Pakete, die allein Chatterbox brauchte (`uv cache clean <pakete>`). Die gemeinsamen Ordner
    `python`, `uv` und `cache` bleiben stehen."""
    if not WERKZEUG.exists():
        return 0
    vorher = ordner_bytes(WERKZEUG)
    nur_er = nur_chatterbox_pakete()
    for d in (CHATTERBOX_UMGEBUNG, CHATTERBOX_HF):
        if d.exists():
            shutil.rmtree(d, ignore_errors=True)
    for f in [*WERKZEUG.glob("eingerichtet-*"), CHATTERBOX_LOG, CHATTERBOX_DIENST, *WERKZEUG.glob("*.wav"), *WERKZEUG.glob("tmp*")]:
        if f.is_file():
            f.unlink(missing_ok=True)
    uv = uv_pfad()
    if nur_er and uv.exists():
        try:
            lauf([str(uv), "cache", "clean", *nur_er], env={**os.environ, **UV_ENV}, capture_output=True, timeout=600)
        except (OSError, subprocess.SubprocessError):
            pass                                            # Zwischenspeicher bleibt dann eben voller — nichts geht kaputt
    return max(0, vorher - ordner_bytes(WERKZEUG))
