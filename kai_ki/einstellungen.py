"""Einstellungen und Ablage der App (~/Library/Application Support/KAI-KI)."""
import json
import os
from pathlib import Path

ORDNER = Path(os.environ.get("KAI_KI_ORDNER", Path.home() / "Library" / "Application Support" / "KAI-KI"))
DATEI = ORDNER / "einstellungen.json"

# Modelle (Bildmodelle im GGUF-Format). Ab 0.1.40 lädt die App die Dateien selbst — feste Revision, SHA-256 geprüft (pruefung.py) —
# und startet llama.cpp mit -m/--mmproj; „hf“ bleibt als Bezeichnung (Ablage:Stufe).
# „bytes“ = ungefähre Downloadgröße (Modell + Bildteil mmproj) für die Fortschrittsanzeige; „args“ = zusätzliche
# Schalter für llama-server; „denken_aus“ = Modell denkt standardmäßig erst nach (Qwen3.5) → für Belege abschalten.
MODELLE = {
    "qwen35-9b": {"name": "Qwen3.5 9B (empfohlen)", "hf": "unsloth/Qwen3.5-9B-GGUF:Q4_K_M", "groesse": "ca. 6,6 GB",
                  "bytes": 6_600_000_000, "args": ["--reasoning", "off"], "denken_aus": True},
    "qwen3vl-8b": {"name": "Qwen3-VL 8B", "hf": "Qwen/Qwen3-VL-8B-Instruct-GGUF:Q4_K_M", "groesse": "ca. 6 GB",
                   "bytes": 5_800_000_000},   # Q4_K_M 5,03 GB + mmproj 0,75–1,16 GB
    "qwen3vl-8b-q8": {"name": "Qwen3-VL 8B genauer (Q8, langsamer)", "hf": "Qwen/Qwen3-VL-8B-Instruct-GGUF:Q8_0", "groesse": "ca. 9,5 GB",
                      "bytes": 9_500_000_000},
    "qwen25vl-7b": {"name": "Qwen2.5-VL 7B (bisher)", "hf": "ggml-org/Qwen2.5-VL-7B-Instruct-GGUF", "groesse": "ca. 6 GB",
                    "bytes": 5_800_000_000},   # Q4_K_M 4,68 GB + Bildteil (mmproj) 0,85–1,35 GB
    "qwen25vl-3b": {"name": "Qwen2.5-VL 3B (schneller)", "hf": "ggml-org/Qwen2.5-VL-3B-Instruct-GGUF", "groesse": "ca. 3 GB",
                    "bytes": 2_780_000_000},   # Q4_K_M 1,93 GB + mmproj Q8_0 0,85 GB (0.1.40: genaue Summe)
    # Für den Mac mini (Peter 2026-12-02: „die Modelle anbieten, die auf dem Mac, der die nächsten Tage kommt, benutzt werden können“).
    # Größen von Hugging Face (unsloth, Stand 02.12.2026) inkl. Bildteil mmproj-F16; „ram“ = so viel Arbeitsspeicher braucht der Mac
    # mindestens (Modell + Zwischenspeicher der Fragen + System). Qwen3.5 122B-A10B (gut 76 GB) passt auch auf 64 GB nicht — nicht angeboten.
    "qwen35-27b": {"name": "Qwen3.5 27B (genauer, langsamer)", "hf": "unsloth/Qwen3.5-27B-GGUF:Q4_K_M", "groesse": "ca. 17,6 GB",
                   "bytes": 17_670_000_000, "ram": 32, "args": ["--reasoning", "off"], "denken_aus": True},   # 16,74 + 0,93 GB
    "qwen35-27b-q8": {"name": "Qwen3.5 27B Q8 (am genauesten)", "hf": "unsloth/Qwen3.5-27B-GGUF:Q8_0", "groesse": "ca. 29,5 GB",
                      "bytes": 29_530_000_000, "ram": 48, "args": ["--reasoning", "off"], "denken_aus": True},   # 28,60 + 0,93 GB
    "qwen35-35b-a3b": {"name": "Qwen3.5 35B-A3B (groß, aber schnell)", "hf": "unsloth/Qwen3.5-35B-A3B-GGUF:Q4_K_M", "groesse": "ca. 22,9 GB",
                       "bytes": 22_920_000_000, "ram": 48, "args": ["--reasoning", "off"], "denken_aus": True},  # 22,02 + 0,90 GB
    # 0.1.40 (Peter 2026-12-09): Testmodelle, NICHT Vorgabe. Quelle jeweils ggml-org (die Macher von llama.cpp), Apache 2.0, lesen Bilder;
    # feste Revision + SHA-256 aller Dateien in pruefung.py. Alle drei denken von sich aus erst nach → für Belege abgeschaltet.
    # Qwen4: braucht llama.cpp mit qwen4_moe (PR 33626, ab b13104 hier fest); die PLE-Tabelle liest llama.cpp nach Bedarf von der Platte
    # (--lazy-mode auto, Vorgabe) — kein eigener Schalter nötig. MTP-Dateien (spekulatives Rechnen) werden nicht geladen.
    "qwen4-35b-a3b": {"name": "Qwen4 35B-A3B (Test, neu)", "hf": "ggml-org/Qwen4-35B-A3B-GGUF:Q4_K_M", "groesse": "ca. 33,5 GB",
                      "bytes": 33_512_032_704, "ram": 48, "args": ["--reasoning", "off"], "denken_aus": True,
                      "llama_min": "b13104"},     # 3 Teile 10,9 MB + 27,99 GB + 4,90 GB, Bildteil Q8_0 0,61 GB
    # Gemma 4 31B-it = Instruct-Fassung (google/gemma-4-31B-it); kleinste Q4-Fassung bei ggml-org ist Q4_0 (aus Googles QAT-Gewichten).
    "gemma4-31b": {"name": "Gemma 4 31B (Test, Dokumente)", "hf": "ggml-org/gemma-4-31B-it-GGUF:Q4_0", "groesse": "ca. 18,8 GB",
                   "bytes": 18_801_854_816, "ram": 32, "args": ["--reasoning", "off"], "denken_aus": True},  # 17,99 + Bildteil Q8_0 0,81 GB
    # Qwen3.8 27B = nachtrainierte Fassung (Instruct mit Denkmodus, Qwen/Qwen3.8-27B), Bauart wie Qwen3.5 (qwen35).
    "qwen38-27b": {"name": "Qwen3.8 27B (Test, Dokumente)", "hf": "ggml-org/Qwen3.8-27B-GGUF:Q4_K_M", "groesse": "ca. 20,0 GB",
                   "bytes": 20_032_925_984, "ram": 32, "args": ["--reasoning", "off"], "denken_aus": True},  # 19,40 + Bildteil Q8_0 0,63 GB
}
# Eigenes, auf KAI nachtrainiertes Modell („Weg 3“, Ordner training/): liegt als Datei im Modell-Ordner, kein Download.
# Erscheint in der Auswahl erst, wenn das Training (Reiter „Training“) die Datei abgelegt hat. Den Bildteil (mmproj) nimmt es vom Grundmodell.
MODELLE["kai-eigen"] = {"name": "KAI angepasst (eigenes Training)", "datei": "kai-eigen.gguf", "basis": "qwen35-9b",
                        "groesse": "liegt auf dem Mac", "bytes": 0, "args": ["--reasoning", "off"], "denken_aus": True}
VORGABE_MODELL = "qwen35-9b"   # Vergleich 17.11.: so genau wie Q8, rund 30 % schneller
EIGEN_ORDNER = ORDNER / "modelle"


def eigenes_modell(key: str) -> Path | None:
    """Datei eines eigenen Modells (nur Einträge mit „datei“), sonst None."""
    m = MODELLE.get(key) or {}
    return EIGEN_ORDNER / m["datei"] if m.get("datei") else None


def eigenes_info() -> dict:
    """Angaben des Trainings zum eigenen Modell (Datum, Beispiele, Grundmodell) — leer, wenn keine."""
    try:
        return json.loads((EIGEN_ORDNER / "kai-eigen.json").read_text("utf-8"))
    except (OSError, ValueError):
        return {}


def modelle_verfuegbar() -> dict:
    """Modelle für die Auswahl: alle zum Herunterladen + eigene, sofern die Datei schon da ist."""
    raus = {}
    for k, m in MODELLE.items():
        if m.get("datei"):
            f = eigenes_modell(k)
            if not (f and f.is_file()):
                continue
            stand = eigenes_info().get("datum", "")
            m = {**m, "name": f"{m['name']}{', Stand ' + stand if stand else ''}"}
        raus[k] = m
    return raus


def verbindungen(cfg: dict) -> list:
    """Verbindungen zu KAI (z. B. Test und Produktion) — ältere Einstellungen mit nur einer werden übernommen."""
    v = cfg.get("verbindungen")
    if v is None and cfg.get("token") and cfg.get("kai_url"):
        v = [{"kai_url": cfg["kai_url"], "token": cfg["token"], "name": cfg.get("name", "")}]
    return [x for x in (v or []) if x.get("kai_url") and x.get("token")]


def bezeichnung(url: str) -> str:
    """Kurzname einer Verbindung: „Test“ für …/test, sonst „Produktion“ bzw. die Adresse."""
    from urllib.parse import urlparse
    u = urlparse(url or "")
    if u.path.rstrip("/").lower().endswith("/test"):
        return "Test"
    return "Produktion" if u.netloc.endswith("kai-bsb.de") else (u.netloc or url)


def _geladen_datei() -> Path:
    return ORDNER / "modelle-geladen.json"


def geladen_liste() -> dict:
    """Modelle, die schon einmal vollständig geladen oder gestartet wurden (0.1.27) — Rückhalt, falls die Dateisuche ein Modell nicht
    erkennt (andere llama.cpp-Ablage): {id: Zeitpunkt}."""
    try:
        return json.loads(_geladen_datei().read_text("utf-8"))
    except (OSError, ValueError):
        return {}


def geladen_merken(mid: str, ja: bool = True) -> None:
    import time
    d = geladen_liste()
    if ja:
        d[mid] = time.strftime("%Y-%m-%d %H:%M:%S")
    else:
        d.pop(mid, None)
    try:
        ORDNER.mkdir(parents=True, exist_ok=True)
        _geladen_datei().write_text(json.dumps(d, ensure_ascii=False, indent=1), "utf-8")
    except OSError:
        pass


def laden() -> dict:
    try:
        return json.loads(DATEI.read_text("utf-8"))
    except (OSError, ValueError):
        return {}


def speichern(daten: dict) -> None:
    ORDNER.mkdir(parents=True, exist_ok=True)
    tmp = DATEI.with_suffix(".tmp")
    tmp.write_text(json.dumps(daten, ensure_ascii=False, indent=2), "utf-8")
    os.chmod(tmp, 0o600)          # enthält den Geräte-Schlüssel
    tmp.replace(DATEI)
