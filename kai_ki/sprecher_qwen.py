"""Zweiter Sprecher: Qwen3-TTS (Alibaba, Apache 2.0, Deutsch) über mlx-audio — rechnet mit Apples MLX auf der Grafik des Mac
(Peter 2026-12-02: „können wir noch andere Sprachmodelle nutzen … wir sollten den Versuch starten, bitte bauen“). Läuft wie
Chatterbox in einer eigenen Python-Umgebung (uv, Python 3.11, mlx-audio) als Dienst: eine JSON-Zeile rein, eine raus.

Stimmen:
- **mit Stimmprobe** (aus KAI oder im Chat gewählt): Qwen3-TTS bildet sie nach. Dafür braucht es den gesprochenen Text der
  Probe — den schreibt einmal der Hörer (Whisper, auf diesem Mac) mit; gemerkt je Probe (Prüfsumme).
- **ohne Stimmprobe**: eine eingebaute Männer- oder Frauenstimme. Sie entsteht einmal aus einer Beschreibung (Qwen3-TTS
  „VoiceDesign“) als kurzer Referenzsatz und wird danach wie eine Stimmprobe nachgebildet — so klingt sie in jedem Satz gleich.
Alles bleibt auf diesem Mac.

Ab 0.1.34 (Peter 2026-12-05) die EINE feste Stimme der App: Männerstimme (eingebaut „maennlich“) für Vorlesen im Chat, im Heimnetz
und alle Sprechaufträge aus KAI — gesteuert über sprecher_wahl.SprecherWahl (ein Exemplar, Laden beim Start bzw. Freigabe nach 15 Min.)."""
import atexit
import hashlib
import json
import os
import subprocess
import tempfile
import threading
import time
from pathlib import Path

from .einstellungen import ORDNER
from .umgebung import UV_ENV, SprecherFehler, antwort_lesen, ordner_bytes, saetze, uv_holen
from .sprechtext import sprechtext

PAKET = "mlx-audio==0.6.6"                     # Qwen3-TTS seit mlx-audio 0.6; gepinnt (älter als zwei Wochen, geprüft)
MODELL_KLON = "mlx-community/Qwen3-TTS-12Hz-1.7B-Base-bf16"
MODELL_ENTWURF = "mlx-community/Qwen3-TTS-12Hz-1.7B-VoiceDesign-bf16"
# 0.1.36 (Peter 2026-12-07): schnellere Variante NUR fürs Vorlesen — kleineres Qwen3-TTS (0.6B, 8 bit, Apache 2.0, gleiches Basismodell
# mit Stimmnachbildung). Sie bildet denselben Referenzsatz der Männerstimme nach wie das große Modell → möglichst gleicher Klang.
# Vertonen bleibt beim großen Modell (MODELL_KLON), unverändert.
MODELL_SCHNELL = "mlx-community/Qwen3-TTS-12Hz-0.6B-Base-8bit"
STAND = "1"
QWEN = ORDNER / "sprecher-qwen"
UMGEBUNG = QWEN / "umgebung"
PYTHON = UMGEBUNG / "bin" / "python"
MARKE = QWEN / f"eingerichtet-{PAKET.split('==')[1]}-{STAND}"
LOG = QWEN / "sprecher-qwen.log"
STIMMEN = QWEN / "stimmen"                     # Mitschrift je Stimmprobe und eingebaute Stimmen (Referenzsatz + Text)

SPRACHE = {"de": "german", "en": "english", "fr": "french", "it": "italian", "es": "spanish"}

# Eingebaute Stimmen: Beschreibung für VoiceDesign + Referenzsatz (deutsch, neutral, ohne Fachwörter)
EINGEBAUT = {
    "maennlich": ("Ruhige, freundliche Männerstimme, etwa 45 Jahre alt, klare hochdeutsche Aussprache, sachlicher und "
                  "verständlicher Erklärton, mittleres Tempo."),
    "weiblich": ("Freundliche, warme Frauenstimme, etwa 35 Jahre alt, klare hochdeutsche Aussprache, ruhiger und "
                 "verständlicher Erklärton, mittleres Tempo."),
}
# 0.1.37: nach dem Laden einmal stumm vorab sprechen (Aufwärmen) — der erste echte Satz zahlt sonst die Einlaufzeit (Rechenkerne
# der Grafik werden beim ersten Satz übersetzt). Der Ton wird verworfen.
AUFWAERM_SATZ = "Guten Tag, hier spricht KAI."
REFERENZSATZ = ("Guten Tag. In diesem kurzen Film zeige ich Ihnen Schritt für Schritt, wie Sie Ihre Arbeit erledigen. "
                "Nehmen Sie sich ruhig Zeit, wir gehen alles gemeinsam durch.")

# Der Dienst (läuft in der mlx-audio-Umgebung)
DIENST = r'''
import json, os, sys, wave
_aus = os.fdopen(os.dup(1), "w", buffering=1)
os.dup2(2, 1); sys.stdout = sys.stderr
def melde(d):
    _aus.write(json.dumps(d) + "\n"); _aus.flush()
import numpy as np
import mlx.core as mx
from mlx_audio.tts.utils import load_model
KLON, ENTWURF = sys.argv[1], sys.argv[2]
try:
    model = load_model(KLON)
except Exception as e:
    melde({"bereit": False, "fehler": f"Modell lässt sich nicht laden: {e.__class__.__name__}: {e}"}); sys.exit(1)
sr = int(getattr(model, "sample_rate", 24000) or 24000)
melde({"bereit": True, "sr": sr})
def ton(m, **kw):
    teile = []; rate = sr
    try:
        ergebnisse = list(m.generate(**kw))
    except (KeyError, ValueError) as e:      # Sprache unbekannt (anderer Name im Modell) → das Modell erkennt sie selbst
        if kw.get("lang_code", "auto") == "auto":
            raise
        print(f"Sprache {kw['lang_code']!r} abgelehnt ({e}) — nehme 'auto'", file=sys.stderr)
        kw["lang_code"] = "auto"; ergebnisse = list(m.generate(**kw))
    for r in ergebnisse:
        teile.append(np.array(r.audio, dtype=np.float32).reshape(-1)); rate = int(getattr(r, "sample_rate", rate) or rate)
    return (np.concatenate(teile) if teile else np.zeros(0, dtype=np.float32)), rate
def schreiben(pfad, w, rate):
    pcm = (np.clip(w, -1, 1) * 32767).astype(np.int16).tobytes()
    with wave.open(pfad, "wb") as f:
        f.setnchannels(1); f.setsampwidth(2); f.setframerate(rate); f.writeframes(pcm)
for zeile in sys.stdin:
    try:
        a = json.loads(zeile)
        if a.get("art") == "entwurf":            # eingebaute Stimme einmal aus der Beschreibung erzeugen
            entwurf = load_model(ENTWURF)
            w, rate = ton(entwurf, text=a["text"], lang_code=a.get("sprache", "german"), instruct=a["beschreibung"])
            del entwurf; mx.clear_cache()
            schreiben(a["ziel"], w, rate)
            melde({"ok": True, "sekunden": round(len(w) / rate, 2)}); continue
        teile = []; rate = sr
        for satz in a["saetze"]:
            kw = {"text": satz, "lang_code": a.get("sprache", "german"), "ref_audio": a["stimme"], "ref_text": a["ref_text"]}
            if a.get("temperatur") is not None:
                kw["temperature"] = float(a["temperatur"])
            w, rate = ton(model, **kw)
            teile.append(w); teile.append(np.zeros(int(rate * float(a.get("pause", 0.3))), dtype=np.float32))
        ges = np.concatenate(teile) if teile else np.zeros(0, dtype=np.float32)
        schreiben(a["ziel"], ges, rate)
        melde({"ok": True, "sekunden": round(len(ges) / rate, 2)})
    except Exception as e:
        melde({"ok": False, "fehler": f"{e.__class__.__name__}: {e}"[:500]})
'''


def _log_ende(n: int = 1500) -> str:
    try:
        return LOG.read_text("utf-8", errors="replace")[-n:]
    except OSError:
        return ""


def einrichten(melden=print) -> None:
    """Python-Umgebung mit mlx-audio anlegen (einmalig, einige Minuten)."""
    if PYTHON.exists() and MARKE.exists():
        return
    uv = uv_holen(melden)
    QWEN.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, **UV_ENV}
    with open(LOG, "a", encoding="utf-8") as log:
        if not PYTHON.exists():
            melden("Sprecher Qwen3-TTS wird eingerichtet: Python 3.11 …")
            if subprocess.run([str(uv), "venv", "--python", "3.11", str(UMGEBUNG)], env=env, stdout=log, stderr=subprocess.STDOUT).returncode != 0:
                raise SprecherFehler("Python-Umgebung ließ sich nicht anlegen: " + _log_ende(400))
        melden("Sprecher Qwen3-TTS wird eingerichtet: mlx-audio wird installiert (einige Minuten) …")
        if subprocess.run([str(uv), "pip", "install", "--python", str(PYTHON), PAKET], env=env, stdout=log, stderr=subprocess.STDOUT).returncode != 0:
            raise SprecherFehler("mlx-audio ließ sich nicht installieren: " + _log_ende(600))
    MARKE.write_text(time.strftime("%Y-%m-%d %H:%M:%S"))


def pruefsumme(daten: bytes) -> str:
    return hashlib.sha256(daten).hexdigest()[:24]


def mitschrift_holen(probe_pfad: str, schluessel: str, hoeren) -> str:
    """Gesprochenen Text einer Stimmprobe — einmal mit dem Hörer (Whisper) mitschreiben, danach aus der Ablage."""
    STIMMEN.mkdir(parents=True, exist_ok=True)
    datei = STIMMEN / f"{schluessel}.txt"
    if datei.exists():
        t = datei.read_text("utf-8").strip()
        if t:
            return t
    text = (hoeren(Path(probe_pfad).read_bytes()) or "").strip()
    if not text:
        raise SprecherFehler("Die Stimmprobe ließ sich nicht mitschreiben (Hörer) — bitte eine deutlich gesprochene Probe wählen.")
    datei.write_text(text, "utf-8")
    return text


class QwenSprecher:
    def __init__(self, hoerer_holen=None, modell: str = MODELL_KLON, name: str = "Qwen3-TTS"):
        self.proc = None
        self.modell = modell                      # MODELL_KLON (Vertonen; Vorlesen ohne schnelle Variante) oder MODELL_SCHNELL (Vorlesen)
        self.name = name
        self.lock = threading.Lock()
        self.aufgewaermt = False                  # 0.1.37: schon einmal gesprochen (oder vorab aufgewärmt) seit dem Start des Dienstes
        self.ohne_netz = True                     # 0.1.37: Modell aus der Ablage laden, ohne bei Hugging Face nachzufragen (Rückfall: mit)
        self.hoerer_holen = hoerer_holen          # () → Hoerer (Whisper) — für die Mitschrift der Stimmprobe
        atexit.register(self.stoppen)             # auch bei Cmd+Q / Absturz der Oberfläche nicht weiterlaufen lassen

    def bereit(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def starten(self, fortschritt=lambda text: None) -> None:
        if self.bereit():
            return
        einrichten(fortschritt)
        gewichte_pruefen(QWEN / "hf", self.modell, nur_wenn_da=True)   # 0.1.40: feste SHA-256 (pruefung.SPRACH_QUELLEN)
        skript = QWEN / "dienst.py"
        try:                                      # zwei Sprecher (Vorlesen/Vertonen) teilen die Datei — nur schreiben, wenn sie abweicht
            alt = skript.read_text("utf-8")
        except OSError:
            alt = None
        if alt != DIENST:
            tmp = skript.with_suffix(".tmp"); tmp.write_text(DIENST, "utf-8"); tmp.replace(skript)
        # 0.1.37: das Modell liegt schon auf dem Mac (geladen nur unter Einstellungen → Modelle) — ohne HF_HUB_OFFLINE fragt mlx-audio bei
        # jedem Start erst bei Hugging Face nach (bei schwachem Netz Sekunden bis Minuten). Klappt der Start so nicht, einmal mit Netz.
        env = {**os.environ, "HF_HOME": str(QWEN / "hf"), "TOKENIZERS_PARALLELISM": "false"}
        if self.ohne_netz:
            env["HF_HUB_OFFLINE"] = "1"
        log = open(LOG, "a", encoding="utf-8")
        self.aufgewaermt = False
        self.proc = subprocess.Popen([str(PYTHON), str(skript), self.modell, MODELL_ENTWURF], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=log, text=True, env=env, bufsize=1)
        beginn, stopp = time.time(), threading.Event()

        def zeigen():
            while not stopp.wait(10):
                fortschritt(f"Sprechmodell {self.name} wird geladen … {ordner_bytes(QWEN / 'hf') / 1e9:.1f} GB, {int(time.time() - beginn)} s")
        threading.Thread(target=zeigen, daemon=True).start()
        try:
            erste = antwort_lesen(self.proc.stdout)
        finally:
            stopp.set()
        if not erste or not erste.get("bereit"):
            self.stoppen()
            if self.ohne_netz:                    # Ablage unvollständig? einmal mit Netz versuchen, danach immer mit Netz
                self.ohne_netz = False
                return self.starten(fortschritt)
            raise SprecherFehler(f"Sprecher {self.name} startet nicht: " + ((erste or {}).get("fehler") or _log_ende(600)))
        try:                                      # auch was der Dienst eben selbst geladen hat, muss stimmen
            gewichte_pruefen(QWEN / "hf", self.modell)
        except SprecherFehler:
            self.stoppen()
            raise

    def _auftrag(self, auftrag: dict) -> dict:
        self.proc.stdin.write(json.dumps(auftrag) + "\n"); self.proc.stdin.flush()
        r = antwort_lesen(self.proc.stdout)
        if r is None:
            self.stoppen(); raise SprecherFehler("Sprecher Qwen3-TTS wurde beendet: " + _log_ende(600))
        if not r.get("ok"):
            raise SprecherFehler(r.get("fehler") or "Sprecher Qwen3-TTS meldet einen Fehler")
        return r

    def eingebaute_stimme(self, art: str, sprache: str, fortschritt=lambda t: None) -> tuple[str, str]:
        """Referenzsatz der eingebauten Stimme (einmal entworfen, danach aus der Ablage) → (Pfad, Text)."""
        art = art if art in EINGEBAUT else "maennlich"
        STIMMEN.mkdir(parents=True, exist_ok=True)
        ziel = STIMMEN / f"eingebaut-{art}-{STAND}.wav"
        if not ziel.exists():
            fortschritt(f"Eingebaute Stimme ({'Frau' if art == 'weiblich' else 'Mann'}) wird einmal erzeugt …")
            tmp = Path(tempfile.mkstemp(suffix=".wav", dir=STIMMEN)[1])
            try:
                self._auftrag({"art": "entwurf", "text": REFERENZSATZ, "beschreibung": EINGEBAUT[art], "sprache": SPRACHE.get(sprache, "german"), "ziel": str(tmp)})
                tmp.replace(ziel)
            finally:
                tmp.unlink(missing_ok=True)
        return str(ziel), REFERENZSATZ

    def aufwaermen(self, sprache: str = "de", eingebaut: str = "maennlich", fortschritt=lambda t: None) -> float:
        """Einmal stumm vorab sprechen (Aufrufer hält `lock`, Dienst läuft) → Sekunden. Gleiche Stimme, gleiche Einstellungen wie jeder
        Satz — nur der Ton wird verworfen. Danach kommt der erste echte Satz ohne Einlaufzeit."""
        if self.aufgewaermt:
            return 0.0
        beginn = time.monotonic()
        ref, ref_text = self.eingebaute_stimme(eingebaut, sprache, fortschritt)
        ziel = Path(tempfile.mkstemp(suffix=".wav", dir=QWEN)[1])
        try:
            self._auftrag({"saetze": [AUFWAERM_SATZ], "sprache": SPRACHE.get(sprache, "german"), "stimme": ref, "ref_text": ref_text,
                           "temperatur": None, "ziel": str(ziel)})
        finally:
            ziel.unlink(missing_ok=True)
        self.aufgewaermt = True
        return time.monotonic() - beginn

    def sprechen(self, text: str, sprache: str = "de", stimme_pfad: str | None = None, stimme_schluessel: str | None = None,
                 eingebaut: str = "maennlich", temperatur=None, fortschritt=lambda t: None) -> tuple[bytes, float]:
        with self.lock:
            self.starten(fortschritt)
            if stimme_pfad:
                if not self.hoerer_holen:
                    raise SprecherFehler("Für eine Stimmprobe braucht Qwen3-TTS den Hörer (Mitschrift der Probe).")
                ref_text = mitschrift_holen(stimme_pfad, stimme_schluessel or pruefsumme(Path(stimme_pfad).read_bytes()),
                                            lambda wav: self.hoerer_holen().hoeren(wav, sprache, fortschritt=fortschritt))
                ref = stimme_pfad
            else:
                ref, ref_text = self.eingebaute_stimme(eingebaut, sprache, fortschritt)
            ziel = Path(tempfile.mkstemp(suffix=".wav", dir=QWEN)[1])
            try:
                stuecke = saetze(sprechtext(text) if sprache == "de" else text)
                r = self._auftrag({"saetze": stuecke, "sprache": SPRACHE.get(sprache, "german"), "stimme": ref, "ref_text": ref_text,
                                   "temperatur": temperatur, "ziel": str(ziel)})
                self.aufgewaermt = True
                return ziel.read_bytes(), float(r.get("sekunden") or 0)
            finally:
                ziel.unlink(missing_ok=True)

    def stoppen(self) -> None:
        if self.proc and self.proc.poll() is None:
            try:
                self.proc.terminate(); self.proc.wait(timeout=10)
            except Exception:  # noqa: BLE001
                self.proc.kill()
        self.proc = None
        self.aufgewaermt = False


def gewichte_pruefen(hf_home, repo: str, nur_wenn_da: bool = False) -> None:
    """Gewichte im Zwischenspeicher gegen die hinterlegte SHA-256 (0.1.40) — weicht eine ab: SprecherFehler, der Dienst läuft nicht."""
    from . import pruefung
    if nur_wenn_da and pruefung.hub_snapshot(hf_home, repo) is None:
        return                                   # noch nicht geladen: der Dienst lädt, geprüft wird gleich nach dem Start
    try:
        pruefung.hub_pruefen(hf_home, repo)
    except pruefung.PruefFehler as e:
        raise SprecherFehler(f"{e} — wird nicht benutzt. Unter Einstellungen → Modelle entfernen und neu laden.") from e
