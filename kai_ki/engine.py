"""Das Rechenprogramm für das Modell: llama.cpp (llama-server) läuft als Teil der App, nur auf diesem Mac (127.0.0.1).
Beim ersten Start lädt die App das Programm (offizielle Ausgabe von github.com/ggml-org/llama.cpp, macOS arm64) und das gewählte
Modell von Hugging Face. Danach läuft alles ohne Netz außer der Verbindung zu KAI.
Ab 0.1.40 (Peter 2026-12-09: „nur aus sicheren Quellen“): llama.cpp ist eine FESTE Ausgabe mit SHA-256, die Modelldateien lädt die App
selbst aus einer festen Revision, prüft ihre SHA-256 (pruefung.py) und startet llama-server mit -m/--mmproj auf genau diese Dateien —
weicht eine ab, startet das Modell nicht."""
import hashlib
import io
import json
import atexit
import contextlib
import os
import signal
import stat
import subprocess
import tarfile
import threading
import time
import zipfile
from pathlib import Path

import requests

from . import pruefung
from .einstellungen import MODELLE, ORDNER, eigenes_modell, geladen_liste, geladen_merken
from .pruefung import PruefFehler

PORT = 18737
PID_DATEI = ORDNER / "llama-server.pid"   # Rechenprogramm dieser App — ein übrig gebliebenes wird beim Start beendet
# Ab 0.1.27 (Peter 2026-12-02): eigenes Antwort-Modell im Chat (zweites Rechenprogramm, nur mit genug Arbeitsspeicher) und
# Laden im Hintergrund (ein drittes, das nur herunterlädt und sich dann beendet) — je eigener Anschluss
PORT_CHAT = 18738
PID_CHAT = ORDNER / "llama-chat.pid"
PORT_LADEN = 18739
PROGRAMM = ORDNER / "llama"
MODELL_ORDNER = ORDNER / "modelle"


class EngineFehler(Exception):
    pass


def installierte_fassung() -> str:
    """Tag der installierten llama.cpp-Ausgabe (version.txt), leer = keine/unbekannt."""
    try:
        return (PROGRAMM / "version.txt").read_text().strip()
    except OSError:
        return ""


def server_pfad() -> Path | None:
    """llama-server der installierten Ausgabe (Ordner „llama-<tag>“ aus dem Archiv), sonst irgendeiner im Programm-Ordner."""
    tag = installierte_fassung()
    if tag:
        p = PROGRAMM / f"llama-{tag}" / "llama-server"
        if p.is_file():
            return p
    for p in PROGRAMM.rglob("llama-server"):
        if p.is_file():
            return p
    return None


ENDUNGEN = ("-bin-macos-arm64.tar.gz", "-bin-macos-arm64.zip")
_programm_sperre = threading.Lock()


def entpacken(daten: bytes, name: str, ziel: Path) -> None:
    ziel.mkdir(parents=True, exist_ok=True)
    if name.endswith(".zip"):
        with zipfile.ZipFile(io.BytesIO(daten)) as z:
            z.extractall(ziel)
    else:
        with tarfile.open(fileobj=io.BytesIO(daten), mode="r:gz") as t:
            t.extractall(ziel, filter="data")       # nur innerhalb des Ziels, Verweise (libggml.dylib → …) bleiben


def programm_pruefen(daten: bytes, soll: dict | None = None) -> None:
    """Heruntergeladenes llama.cpp-Archiv gegen die hinterlegte SHA-256 (und Größe) prüfen — sonst PruefFehler, nichts entpacken."""
    soll = soll or pruefung.LLAMA
    ist = hashlib.sha256(daten).hexdigest()
    if ist != soll["sha256"] or (soll.get("bytes") and len(daten) != soll["bytes"]):
        raise PruefFehler(f"llama.cpp {soll['tag']}: Prüfsumme stimmt nicht (SHA-256 {ist[:12]}… statt {soll['sha256'][:12]}…) "
                          "— wird nicht installiert")


def braucht_neues_programm(installiert: str, soll: str | None = None) -> bool:
    """Ist die installierte Ausgabe älter als die hinterlegte (oder unbekannt)?"""
    return pruefung.llama_nummer(installiert) < pruefung.llama_nummer(soll or pruefung.LLAMA["tag"])


def programm_laden(melden=print, mindest: str | None = None) -> Path:
    """llama.cpp in der FESTEN Ausgabe (pruefung.LLAMA) bereitstellen. Ist die installierte älter (version.txt), wird die feste geladen,
    geprüft und in einen eigenen Ordner entpackt — aufgerufen nur beim Start eines Modells bzw. Modellwechsel, nie während eines Auftrags.
    Ein laufendes älteres Rechenprogramm stört das nicht (eigener Ordner, alte Dateien werden nur entfernt, nie überschrieben).
    Klappt das Laden nicht (kein Netz), bleibt die installierte Ausgabe — sofern sie die Mindestfassung des Modells (`mindest`) hat."""
    with _programm_sperre:
        p, ist = server_pfad(), installierte_fassung()
        if p and not braucht_neues_programm(ist):
            return p
        soll = pruefung.LLAMA
        try:
            melden(f"Rechenprogramm llama.cpp {soll['tag']} wird geladen{f' (installiert: {ist})' if p and ist else ''} …")
            d = requests.get(soll["url"], timeout=600, headers={"User-Agent": "KAI-KI"})
            d.raise_for_status()
            programm_pruefen(d.content, soll)
        except Exception as e:  # noqa: BLE001 — offline o. ä.: ältere Ausgabe weiter benutzen, wenn sie reicht
            if p and not braucht_neues_programm(ist, mindest or ist):
                melden(f"Hinweis: llama.cpp {soll['tag']} nicht geladen ({e}) — weiter mit {ist or 'installierter Ausgabe'}.")
                return p
            if isinstance(e, PruefFehler):
                raise
            raise EngineFehler(f"llama.cpp {soll['tag']} konnte nicht geladen werden: {e}") from e
        entpacken(d.content, soll["url"], PROGRAMM)
        for f in PROGRAMM.rglob("*"):
            if f.is_file() and not f.is_symlink() and (f.name.startswith("llama-") or f.suffix == ".dylib"):
                f.chmod(f.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP)
        neu = PROGRAMM / f"llama-{soll['tag']}" / "llama-server"
        if not neu.is_file():
            raise EngineFehler(f"llama-server fehlt in der geladenen Ausgabe {soll['tag']}")
        (PROGRAMM / "version.txt").write_text(soll["tag"])
        import shutil
        for alt in PROGRAMM.glob("llama-b*"):        # ältere Ausgaben weg (laufende Prozesse behalten ihre geöffneten Dateien)
            if alt.is_dir() and alt.name != f"llama-{soll['tag']}":
                shutil.rmtree(alt, ignore_errors=True)
        melden(f"llama.cpp {soll['tag']} installiert (SHA-256 geprüft).")
        return neu


def bildteil_suchen(basis_key: str) -> Path | None:
    """Bildteil (mmproj) des Grundmodells im Modell-Ordner — llama.cpp legt ihn beim Download dort ab (je nach Version
    flach „unsloth_Qwen3.5-9B-GGUF_mmproj-F16.gguf“ oder als Hugging-Face-Ablage „models--unsloth--Qwen3.5-9B-GGUF/…“)."""
    hf = (MODELLE.get(basis_key) or {}).get("hf", "")
    stueck = hf.split(":")[0].split("/")[-1].removesuffix("-GGUF").lower()      # „qwen3.5-9b“
    if not stueck:
        return None
    treffer = sorted((p for p in MODELL_ORDNER.rglob("*mmproj*.gguf")
                      if stueck in str(p).lower() and not p.name.endswith(".downloadInProgress") and p.stat().st_size > 0),
                     key=lambda p: ("f16" not in p.name.lower(), len(str(p))))
    return treffer[0] if treffer else None


def modell_quelle(key: str, melden=print, dateien: dict | None = None) -> list:
    """Schalter für llama-server, woher das Modell kommt — immer eine Datei auf dem Mac (-m), nie mehr ein Download durch llama.cpp
    (0.1.40). Modelle aus pruefung.QUELLEN: die GEPRÜFTEN Dateien (`dateien` = Ergebnis von pruefung.modell_pruefen; fehlt es, wird hier
    geprüft) — erste Modelldatei (bei geteilten Dateien Teil 1, llama.cpp findet die übrigen daneben) + Bildteil."""
    datei = eigenes_modell(key)
    if datei is None:
        if key not in pruefung.QUELLEN:
            raise EngineFehler(f"Für {MODELLE[key]['name']} ist keine geprüfte Quelle hinterlegt")
        dateien = dateien or pruefung.modell_pruefen(key, MODELL_ORDNER)
        teile = [d for d in dateien if not pruefung.ist_bildteil(d)]       # geprüfte Dateien, Bildteil ggf. die Alternative
        quelle = ["-m", str(dateien[teile[0]])]
        bild = [d for d in dateien if pruefung.ist_bildteil(d)]
        if bild:
            quelle += ["--mmproj", str(dateien[bild[0]])]
        return quelle
    if not datei.is_file():
        raise EngineFehler(f"Eigenes Modell fehlt: {datei} — erst im Reiter „Training“ erzeugen")
    quelle = ["-m", str(datei)]
    bild = bildteil_suchen(MODELLE[key].get("basis", ""))
    basis = MODELLE[key].get("basis", "")
    if bild and basis in pruefung.QUELLEN:      # Bildteil des Grundmodells ebenfalls gegen die hinterlegte Prüfsumme
        q = pruefung.QUELLEN[basis]
        moeglich = {**{d: w for d, w in q["dateien"].items() if pruefung.ist_bildteil(d)}, **(q.get("bild_alt") or {})}
        passt = [(d, w) for d, w in moeglich.items() if bild.name.endswith(d)] or list(moeglich.items())[:1]
        for d, (sha, groesse) in passt:
            pruefung.datei_pruefen(bild, sha, groesse, f"Bildteil {d}")
    if bild:
        quelle += ["--mmproj", str(bild)]
    else:
        melden("Hinweis: Bildteil des Grundmodells nicht gefunden — das eigene Modell liest nur Text (keine Lieferschein-Bilder). "
               "Einmal das Grundmodell starten, dann ist er da.")
    return quelle


def teil_bytes(p: Path) -> int:
    """Größe angefangener Downloads (llama.cpp: *.downloadInProgress)."""
    try:
        return sum(f.stat().st_size for f in p.rglob("*.downloadInProgress") if f.is_file())
    except OSError:
        return 0


def ordner_bytes(p: Path) -> int:
    """Was im Modell-Ordner liegt (auch halb geladene Dateien) — Verweise nicht doppelt zählen."""
    try:
        return sum(f.stat().st_size for f in p.rglob("*") if f.is_file() and not f.is_symlink())
    except OSError:
        return 0


def modell_bytes(key: str, ordner: Path | None = None) -> int:
    """0.1.38 (Peter 2026-12-09): nur die Dateien DIESES Modells im Modell-Ordner (fertige, halb geladene *.downloadInProgress und
    sein Bildteil) — nicht den ganzen Ordner. Vorher maß die Anzeige den ganzen Ordner: lud unter „Modelle auf diesem Mac“ gleichzeitig
    ein anderes Modell (Qwen3.5 27B Q8, 29,5 GB), stand die Verbindung auf „Download 27,5 von ca. 6,6 GB“, obwohl Qwen3.5 9B längst
    vollständig da war. Eigenes Modell (-m): seine Datei."""
    ordner = ordner or MODELL_ORDNER
    eigen = eigenes_modell(key)
    if eigen is not None:
        try:
            return eigen.stat().st_size if eigen.is_file() else 0
        except OSError:
            return 0
    hf = (MODELLE.get(key) or {}).get("hf", "")
    if not hf or not ordner.exists():
        return 0
    stueck = hf.split(":")[0].split("/")[-1].removesuffix("-GGUF").lower()
    quant = (hf.split(":")[1] if ":" in hf else "Q4_K_M").lower()
    summe = 0
    try:
        for f in ordner.rglob("*"):
            if not f.is_file() or f.is_symlink():
                continue
            name, pfad = f.name.lower(), str(f).lower()
            if stueck not in pfad or not (quant in name or "mmproj" in name):
                continue
            try:
                summe += f.stat().st_size
            except OSError:
                pass
    except OSError:
        return summe
    return summe


def tempo_text(neu: int, erwartet: int, sekunden: float) -> str:
    """„ · 0,3 MB/s · noch ca. 4 h“ — erst nach 15 s und 10 MB, damit die Schätzung nicht springt (Peter 02.12.: die Leitung lieferte
    0,27 MB/s, die Anzeige stand bei „0,0 GB“ und niemand wusste, ob es lädt)."""
    if sekunden < 15 or neu < 10_000_000:
        return ""
    rate = neu / sekunden
    t = f" · {rate / 1e6:.1f} MB/s".replace(".", ",")
    if erwartet > neu:
        rest = (erwartet - neu) / rate
        t += " · noch ca. " + (f"{max(1, round(rest / 60))} min" if rest < 5400 else f"{round(rest / 3600)} h")
    return t


def ladestand(neu: int, erwartet: int, laedt: bool, sekunden: float) -> tuple[str, int]:
    """Text + Prozent für die Anzeige. `neu` = seit dem Start hinzugekommene Bytes im Modell-Ordner (dort liegen auch
    andere, schon geladene Modelle — die zählen nicht), `laedt` = die Größe ändert sich noch, `sekunden` seit dem Start."""
    gb = lambda b: f"{b / 1e9:.1f}".replace(".", ",")
    if erwartet:
        neu = min(neu, erwartet)              # 0.1.38: nie über die Größe des eigenen Modells („27,5 von ca. 6,6 GB“)
    pz = max(0, min(99, int(neu * 100 / erwartet))) if erwartet else 0
    if laedt:
        return f"Download {gb(neu)} von ca. {gb(erwartet)} GB ({pz} %){tempo_text(neu, erwartet, sekunden)}", pz
    if neu == 0 and sekunden < 20:
        return "Modell wird vorbereitet …", 0
    return "Modell wird in den Arbeitsspeicher geladen …", 99


def start_stand(eigene_bytes: int, erwartet: int, schon_da: bool, laedt: bool, sekunden: float) -> tuple[str, int]:
    """Anzeige beim Start eines Modells (0.1.38). `eigene_bytes` = was von DIESEM Modell im Ordner liegt (`modell_bytes`), `laedt` =
    das ändert sich noch. Lag das Modell beim Start schon vollständig da, kein Download — nur vorbereiten/Arbeitsspeicher."""
    if schon_da:
        return ladestand(0, erwartet, False, sekunden)
    return ladestand(eigene_bytes, erwartet, laedt, sekunden)


def _laeuft(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except (OSError, ValueError):
        return False


def _ist_llama(pid: int) -> bool:
    try:
        name = subprocess.run(["ps", "-p", str(pid), "-o", "comm="], capture_output=True, text=True, timeout=5).stdout
        return "llama-server" in name
    except (OSError, subprocess.SubprocessError):
        return False


def uebrig_gebliebene_beenden(melden=print, port: int = PORT, pid_datei: Path = PID_DATEI) -> None:
    """Ein Rechenprogramm, das nicht zu dieser Engine gehört (z. B. von der vorigen App-Version oder nach Cmd+Q übrig),
    beenden — sonst meldete die App „bereit“ mit dem neuen Modellnamen und rechnete mit dem alten Modell weiter
    (17.11.2026: Vergleich lief so versehentlich mit Qwen2.5 statt Qwen3-VL). Nur Prozesse namens llama-server."""
    pids = set()
    try:
        pids.add(int(pid_datei.read_text().strip()))
    except (OSError, ValueError):
        pass
    try:   # wer belegt unseren Anschluss?
        out = subprocess.run(["lsof", "-ti", f"tcp:{port}", "-sTCP:LISTEN"], capture_output=True, text=True, timeout=5).stdout
        pids.update(int(x) for x in out.split() if x.strip().isdigit())
    except (OSError, subprocess.SubprocessError):
        pass
    for pid in pids:
        if pid != os.getpid() and _laeuft(pid) and _ist_llama(pid):
            melden("Altes Rechenprogramm wird beendet …")
            os.kill(pid, signal.SIGTERM)
            for _ in range(50):
                if not _laeuft(pid):
                    break
                time.sleep(0.2)
            if _laeuft(pid):
                os.kill(pid, signal.SIGKILL)
    pid_datei.unlink(missing_ok=True)


KONTEXT_JE_PLATZ = 12288   # so viel Text je Frage wie bisher (Systemtext + KAI-Daten + Gespräch, s. KAI ki-chat platzSchaffen)


def ram_gb() -> int | None:
    """Arbeitsspeicher des Macs in GB (None, wenn unbekannt)."""
    try:
        return round(int(subprocess.run(["sysctl", "-n", "hw.memsize"], capture_output=True, text=True, timeout=5).stdout.strip()) / 1024 ** 3)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def parallel_plaetze(ram: int | None) -> int:
    """Wie viele Fragen das Modell gleichzeitig rechnet (Peter 2026-11-28: „wenn 5 Leute gleichzeitig fragen“). Jede Frage braucht
    ihren eigenen Zwischenspeicher (bei 12.288 Zeichenstücken je Frage bis gut 1,5 GB) — deshalb nach Arbeitsspeicher: 16 GB (MacBook Air)
    wie bisher eine, ab 24 GB zwei, ab 40 GB (Mac mini 48/64 GB) vier. Mehr Fragen warten bei llama-server in der Schlange."""
    if not ram:
        return 1
    if ram >= 40:
        return 4
    if ram >= 24:
        return 2
    return 1


def startschalter(quelle: list, plaetze: int, zusatz: list | None = None, port: int = PORT) -> list:
    """Schalter für llama-server: Kontext für ALLE Plätze zusammen (llama.cpp teilt -c durch -np), damit jede Frage wie bisher
    12.288 hat."""
    p = max(1, int(plaetze or 1))
    return [*quelle, "--host", "127.0.0.1", "--port", str(port), "-c", str(KONTEXT_JE_PLATZ * p), "-np", str(p), "-ngl", "99", *(zusatz or [])]


def gguf_dateien(key: str) -> list[Path]:
    """Schon geladene Modelldatei(en) eines Antwort-Modells im Modell-Ordner (ohne Bildteil, ohne halbe Downloads) — je nach
    llama.cpp-Version flach („unsloth_Qwen3.5-9B-GGUF_Qwen3.5-9B-Q4_K_M.gguf“) oder als Hugging-Face-Ablage."""
    eigen = eigenes_modell(key)
    if eigen is not None:
        return [eigen] if eigen.is_file() else []
    hf = (MODELLE.get(key) or {}).get("hf", "")
    if not hf or not MODELL_ORDNER.exists():
        return []
    if key in pruefung.QUELLEN:                 # 0.1.40: genau die hinterlegten Dateien (Name + Ablage), nicht ähnlich benannte
        raus = []
        for d in pruefung.QUELLEN[key]["dateien"]:
            if not pruefung.ist_bildteil(d):
                f = pruefung.finden(key, d, MODELL_ORDNER)
                if f is not None and f.stat().st_size > 0:
                    raus.append(f)
        return raus
    stueck = hf.split(":")[0].split("/")[-1].removesuffix("-GGUF").lower()
    quant = (hf.split(":")[1] if ":" in hf else "Q4_K_M").lower()
    raus = []
    for f in MODELL_ORDNER.rglob("*.gguf"):
        pfad = str(f).lower()
        if stueck in pfad and quant in f.name.lower() and "mmproj" not in f.name.lower():
            try:
                if f.stat().st_size > 0:
                    raus.append(f)
            except OSError:
                pass
    return raus


def auf_dem_mac(key: str) -> bool:
    """Liegt das Antwort-Modell auf dem Mac? Ab 0.1.40: ALLE hinterlegten Dateien in voller Größe (bei geteilten Dateien jeder Teil;
    die Prüfsumme prüft erst der Start). Eigenes Modell: seine Datei."""
    if eigenes_modell(key) is not None:
        return bool(gguf_dateien(key))
    if key in pruefung.QUELLEN:
        return MODELL_ORDNER.exists() and pruefung.vollstaendig(key, MODELL_ORDNER)
    return bool(gguf_dateien(key)) or f"llm:{key}" in geladen_liste()


def datei_laden(adresse: str, ziel: Path, soll_sha: str, soll_bytes: int, fortschritt=lambda bytes_da: None,
                halt: threading.Event | None = None) -> None:
    """Eine Datei herunterladen und dabei ihre SHA-256 rechnen. Halb Geladenes liegt als „<ziel>.downloadInProgress“ und wird beim
    nächsten Mal fortgesetzt (Range). Stimmen Größe oder Prüfsumme am Ende nicht, wird die Datei verworfen → PruefFehler."""
    teil = ziel.with_name(ziel.name + ".downloadInProgress")
    ziel.parent.mkdir(parents=True, exist_ok=True)
    h, schon = hashlib.sha256(), 0
    if teil.exists():
        if teil.stat().st_size > soll_bytes:
            teil.unlink()
        else:
            with open(teil, "rb") as f:
                for b in iter(lambda: f.read(8 << 20), b""):
                    h.update(b); schon += len(b)
    kopf = {"User-Agent": "KAI-KI"}
    if 0 < schon < soll_bytes:
        kopf["Range"] = f"bytes={schon}-"
    if schon < soll_bytes:
        try:
            with requests.get(adresse, headers=kopf, stream=True, timeout=(30, 120)) as r:
                if schon and r.status_code == 200:      # Server setzt nicht fort → von vorn
                    h, schon = hashlib.sha256(), 0
                elif r.status_code not in (200, 206):
                    raise EngineFehler(f"Download {ziel.name}: HTTP {r.status_code}")
                with open(teil, "ab" if schon else "wb") as f:
                    for b in r.iter_content(1 << 20):
                        if halt is not None and halt.is_set():
                            raise EngineFehler("abgebrochen")
                        f.write(b); h.update(b); schon += len(b)
                        fortschritt(schon)
        except requests.RequestException as e:       # Netz weg: Stück bleibt liegen, der nächste Versuch setzt fort
            raise EngineFehler(f"Download {ziel.name} unterbrochen: {e}") from e
    ist = h.hexdigest()
    if schon != soll_bytes or ist != soll_sha:
        teil.unlink(missing_ok=True)
        raise PruefFehler(f"{ziel.name}: Prüfsumme stimmt nicht (SHA-256 {ist[:12]}…, {schon} Bytes) — verworfen, Modell wird nicht gestartet")
    teil.replace(ziel)
    pruefung.merken(ziel, ist)


def herunterladen(key: str, fortschritt=lambda text, prozent: None, halt: threading.Event | None = None, melden=print) -> None:
    """Antwort-Modell HERUNTERLADEN (im Hintergrund oder vor dem Start): jede fehlende Datei aus der festen Revision von Hugging Face
    (pruefung.QUELLEN), beim Laden geprüft. Was schon in voller Größe da ist (auch aus früheren Versionen der App), wird nicht neu
    geladen — geprüft wird es vor dem Start. Eigene Modelle: nichts zu laden."""
    if eigenes_modell(key) is not None:
        return
    if key not in pruefung.QUELLEN:
        raise EngineFehler(f"Für {MODELLE[key]['name']} ist keine geprüfte Quelle hinterlegt")
    MODELL_ORDNER.mkdir(parents=True, exist_ok=True)
    halt = halt or threading.Event()
    q = pruefung.QUELLEN[key]
    gilt = pruefung.dateien(key, MODELL_ORDNER)       # liegt ein anderer Bildteil (BF16) schon da, wird F16 nicht nachgeladen
    erwartet = sum(b for _s, b in gilt.values())
    fertig, beginn, neu_gesamt = 0, time.time(), 0
    for datei, (sha, groesse) in gilt.items():
        p = pruefung.finden(key, datei, MODELL_ORDNER)
        if p is not None and p.stat().st_size == groesse:
            fertig += groesse
            continue
        if halt.is_set():
            raise EngineFehler("abgebrochen")
        ziel = MODELL_ORDNER / pruefung.flach_name(key, datei)
        letzt, anfang = [0.0], [None]

        def zeigen(da, fertig=fertig):
            if anfang[0] is None:
                anfang[0] = da
            if time.time() - letzt[0] < 1:
                return
            letzt[0] = time.time()
            text, pz = ladestand(fertig + da, erwartet, True, 0)
            ns = neu_gesamt + da - anfang[0]            # in dieser Sitzung geladen (Tempo), Rest = was noch fehlt
            fortschritt(text + tempo_text(ns, max(0, erwartet - fertig - da) + ns, time.time() - beginn), pz)
        gb = f"{groesse / 1e9:.1f}".replace(".", ",")
        melden(f"Lade {datei} ({gb} GB) aus {q['repo']} @ {q['revision'][:8]} …")
        datei_laden(pruefung.url(key, datei), ziel, sha, groesse, zeigen, halt)
        neu_gesamt += groesse
        fertig += groesse
    geladen_merken(f"llm:{key}")


_nachpruefung = threading.Lock()


def _nachpruefen(keys: list[str]) -> None:
    """Vollständig vorhandene, aber noch nie per SHA-256 bestätigte Modelle einmal prüfen (0.1.43) — vorher bestätigte nur Herunterladen
    oder Starten, ein schon daliegendes, nie gestartetes Modell (Qwen3.5 27B Q8 am Mac mini, 10.12.) fehlte deshalb in `modelle` an KAI.
    Eine Datei mit falscher Prüfsumme bleibt unbestätigt (wird nicht gemeldet); das Ergebnis merkt sich pruefung.sha256."""
    if not _nachpruefung.acquire(blocking=False):
        return
    try:
        for k in keys:
            try:
                pruefung.modell_pruefen(k, MODELL_ORDNER)
            except Exception:
                pass
    finally:
        _nachpruefung.release()


def bestaetigte_modelle() -> list[dict]:
    """Antwort-Modelle, die vollständig auf dem Mac liegen UND per Prüfsumme bestätigt sind → [{id, name}] (Lebenszeichen an KAI,
    0.1.40). Eigene Modelle (Training) haben keine hinterlegte Prüfsumme und stehen nicht darin. Vollständige, noch unbestätigte
    Modelle prüft ein Hintergrund-Faden einmal nach (0.1.43) — sie erscheinen beim nächsten Lebenszeichen danach."""
    if not MODELL_ORDNER.exists():
        return []
    da = [k for k in MODELLE if k in pruefung.QUELLEN and pruefung.vollstaendig(k, MODELL_ORDNER)]
    ok = [k for k in da if pruefung.bestaetigt(k, MODELL_ORDNER)]
    offen = [k for k in da if k not in ok]
    if offen and not _nachpruefung.locked():
        threading.Thread(target=_nachpruefen, args=(offen,), name="modelle-nachpruefen", daemon=True).start()
    return [{"id": k, "name": MODELLE[k]["name"]} for k in ok]


def entfernen(key: str) -> int:
    """Modelldatei(en) eines Antwort-Modells löschen (der Bildteil bleibt — andere Stufen desselben Modells nutzen ihn).
    Hugging-Face-Ablage: Verweis und die Datei dahinter. → freigegebene Bytes."""
    frei = 0
    weg = list(gguf_dateien(key))
    if key in pruefung.QUELLEN:                # auch halb Geladenes der App
        weg += [MODELL_ORDNER / (pruefung.flach_name(key, d) + ".downloadInProgress") for d in pruefung.QUELLEN[key]["dateien"]
                if not pruefung.ist_bildteil(d)]
        weg = [f for f in weg if f.exists() or f.is_symlink()]
    pruefung.merk_entfernen(weg)
    for f in weg:
        ziel = f.resolve() if f.is_symlink() else f
        try:
            frei += ziel.stat().st_size
        except OSError:
            pass
        f.unlink(missing_ok=True)
        if ziel != f:
            ziel.unlink(missing_ok=True)
    geladen_merken(f"llm:{key}", False)
    return frei


class Engine:
    def __init__(self, modell_key: str, melden=print, plaetze: int | None = None, port: int = PORT, pid_datei: Path = PID_DATEI):
        self.modell_key = modell_key if modell_key in MODELLE else next(iter(MODELLE))
        self.standard_key = self.modell_key        # Grundeinstellung der App (0.1.40: Aufträge ohne „modell“ rechnen immer damit)
        self._nutzung = threading.Condition()      # Modellwechsel aus KAI: laufende Aufträge zu Ende, neue warten
        self._nutzer, self._wechselt = 0, False
        self.plaetze = plaetze or parallel_plaetze(ram_gb())
        self.port, self.pid_datei = port, pid_datei
        self._start_sperre = threading.Lock()
        self.melden = melden
        self.proc: subprocess.Popen | None = None
        self._halt = threading.Event()             # „Anhalten“ während des Downloads vor dem Start (0.1.40)
        self.log = ORDNER / ("llama-server.log" if port == PORT else f"llama-server-{port}.log")

    @contextlib.contextmanager
    def benutzen(self, key: str | None = None, fortschritt=lambda text, prozent: None):
        """Ein Auftrag rechnet mit Modell `key` (None = das laufende). Weicht es ab, wird gewechselt — erst wenn kein anderer Auftrag
        mehr rechnet (auch keine parallelen Chat-Plätze mit dem alten Modell), neue warten so lange. → yield (wechsel_s).
        Scheitert der Wechsel, startet wieder das vorige Modell und der Fehler geht an den Auftrag (0.1.40)."""
        wechsel_s = 0.0
        with self._nutzung:
            while self._wechselt or (key and key != self.modell_key and self._nutzer > 0):
                self._nutzung.wait()
            wechseln = bool(key) and key != self.modell_key
            if wechseln:
                self._wechselt = True
            else:
                self._nutzer += 1
        if wechseln:
            beginn = time.time()
            try:
                self.wechseln(key, fortschritt)
            except BaseException:
                with self._nutzung:
                    self._wechselt = False; self._nutzung.notify_all()
                raise
            wechsel_s = time.time() - beginn
            with self._nutzung:
                self._wechselt = False; self._nutzer += 1; self._nutzung.notify_all()
        try:
            yield wechsel_s
        finally:
            with self._nutzung:
                self._nutzer -= 1; self._nutzung.notify_all()

    def wechseln(self, key: str, fortschritt=lambda text, prozent: None) -> None:
        """Rechenprogramm mit anderem Modell neu starten (nur über `benutzen`). Klappt der Start nicht, wieder das vorige."""
        if key not in MODELLE:
            raise EngineFehler(f"Modell {key} ist dieser App unbekannt")
        alt = self.modell_key
        self.melden(f"Modellwechsel: {MODELLE[alt]['name']} → {MODELLE[key]['name']} …")
        self.stoppen()
        self.modell_key = key
        try:
            self.starten(fortschritt=fortschritt, versuche=1)
        except BaseException as e:
            self.melden(f"Modellwechsel gescheitert ({e}) — zurück zu {MODELLE[alt]['name']}.")
            self.stoppen()
            self.modell_key = alt
            try:
                self.starten(fortschritt=fortschritt)
            except Exception:  # noqa: BLE001 — der eigentliche Fehler geht an den Auftrag
                pass
            raise

    @property
    def modell_name(self) -> str:
        return MODELLE[self.modell_key]["name"]

    def bereit(self) -> bool:
        try:
            return requests.get(f"http://127.0.0.1:{self.port}/health", timeout=3).status_code == 200
        except requests.RequestException:
            return False

    def starten(self, warten_s: int = 3600, fortschritt=lambda text, prozent: None, versuche: int = 6) -> None:
        """Modell starten. Bricht der Download ab (Netz), startet die App llama-server bis zu `versuche`-mal neu — llama.cpp
        setzt dabei am angefangenen Stück (*.downloadInProgress) fort, statt neu zu beginnen."""
        with self._start_sperre:          # mehrere Verbindungen (Test + Produktion) teilen ein Modell
            return self._starten_versuche(warten_s, fortschritt, versuche)

    def _starten_versuche(self, warten_s: int, fortschritt, versuche: int) -> None:
        self.angehalten = False
        self._halt = threading.Event()
        for versuch in range(1, versuche + 1):
            if self.angehalten:           # während der Pause angehalten
                raise EngineFehler("angehalten")
            try:
                return self._starten(warten_s, fortschritt)
            except (EngineFehler, PruefFehler) as e:
                if versuch == versuche or "nicht rechtzeitig" in str(e) or self.angehalten or isinstance(e, PruefFehler):
                    raise
                self.stoppen(); self.angehalten = False; self._halt = threading.Event()   # eigenes Aufräumen, kein Anhalten
                fortschritt(f"Download unterbrochen – neuer Versuch {versuch + 1} von {versuche} (setzt fort) …", None)
                time.sleep(min(60, 10 * versuch))

    def _starten(self, warten_s: int, fortschritt) -> None:
        if self.proc and self.proc.poll() is None and self.bereit():
            return                                  # läuft schon — und zwar unseres, mit unserem Modell
        uebrig_gebliebene_beenden(self.melden, self.port, self.pid_datei)
        server = programm_laden(self.melden, MODELLE[self.modell_key].get("llama_min"))
        MODELL_ORDNER.mkdir(parents=True, exist_ok=True)
        umgebung = {**os.environ, "LLAMA_CACHE": str(MODELL_ORDNER)}
        geprueft = None
        if eigenes_modell(self.modell_key) is None:
            # 0.1.40: fehlende Dateien selbst laden (feste Revision), dann ALLE Dateien gegen die SHA-256 prüfen — weicht eine ab,
            # startet das Modell nicht (PruefFehler, kein neuer Versuch). Gestartet wird mit -m auf genau die geprüften Dateien.
            if not auf_dem_mac(self.modell_key):
                self.melden(f"{self.modell_name} wird geladen (beim ersten Mal {MODELLE[self.modell_key]['groesse']} Download) …")
                herunterladen(self.modell_key, fortschritt, getattr(self, "_halt", None), self.melden)
            fortschritt("Prüfe Modelldateien (SHA-256) …", None)
            geprueft = pruefung.modell_pruefen(self.modell_key, MODELL_ORDNER, fortschritt)
            self.melden(f"{self.modell_name}: Prüfsummen stimmen ({pruefung.QUELLEN[self.modell_key]['repo']} @ "
                        f"{pruefung.QUELLEN[self.modell_key]['revision'][:8]}).")
        quelle = modell_quelle(self.modell_key, self.melden, geprueft)
        self.melden(f"{self.modell_name} wird geladen …")
        log = open(self.log, "ab")
        if self.plaetze > 1:
            self.melden(f"{self.plaetze} Fragen gleichzeitig (Arbeitsspeicher {ram_gb() or '?'} GB)")
        self.proc = subprocess.Popen(
            [str(server), *startschalter(quelle, self.plaetze, MODELLE[self.modell_key].get("args", []), self.port)],
            stdout=log, stderr=subprocess.STDOUT, env=umgebung, cwd=str(server.parent))
        try:
            self.pid_datei.write_text(str(self.proc.pid))
        except OSError:
            pass
        atexit.register(self.stoppen)               # auch bei Cmd+Q / Absturz der Oberfläche nicht weiterlaufen lassen
        ende = time.time() + warten_s
        erwartet = MODELLE[self.modell_key].get("bytes", 0)
        # 0.1.38: gezählt werden nur die Dateien DIESES Modells (`modell_bytes`) — ein gleichzeitiger Download unter „Modelle auf diesem
        # Mac“ in denselben Ordner zählt nicht mit. Schon angefangene Stücke zählen als geladen (setzt fort, beginnt nicht bei 0 %);
        # liegt das Modell schon vollständig da, gibt es gar keine Download-Anzeige, nur „wird in den Arbeitsspeicher geladen“.
        vorher, geaendert, beginn = modell_bytes(self.modell_key), 0.0, time.time()
        schon_da = True                             # 0.1.40: Download ist vorher erledigt — hier nur noch in den Arbeitsspeicher
        while time.time() < ende:
            if self.proc.poll() is not None:
                raise EngineFehler(f"Rechenprogramm beendet (Code {self.proc.returncode}) — siehe {self.log}")
            if self.bereit():
                self.melden(f"{self.modell_name} ist bereit.")
                if eigenes_modell(self.modell_key) is None:
                    geladen_merken(f"llm:{self.modell_key}")
                return
            jetzt_b = modell_bytes(self.modell_key)
            if jetzt_b != vorher:
                vorher, geaendert = jetzt_b, time.time()
            fortschritt(*start_stand(jetzt_b, erwartet, schon_da, time.time() - geaendert < 10, time.time() - beginn))
            time.sleep(2)
        raise EngineFehler("Modell wurde nicht rechtzeitig bereit")

    angehalten = False             # gewollt angehalten (Anhalten/Modellwechsel) → kein neuer Versuch
    _start_sperre = None

    def stoppen(self) -> None:
        self.angehalten = True
        if getattr(self, "_halt", None) is not None:
            self._halt.set()
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(10)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        if self.proc:
            self.pid_datei.unlink(missing_ok=True)
        self.proc = None

    def fragen(self, png: bytes, aufgabe: str, max_tokens: int, zaehler=None) -> tuple[str, int, int]:
        """Bild + Aufgabe → Antworttext (JSON erzwungen), Tokens ein/aus. Gestreamt (0.1.30), damit die Aktivität live mitzählt."""
        import base64
        nachricht = [{"role": "user", "content": [
            {"type": "image_url", "image_url": {"url": "data:image/png;base64," + base64.b64encode(png).decode()}},
            {"type": "text", "text": aufgabe}]}]
        anfrage = {"messages": nachricht, "max_tokens": max_tokens, "temperature": 0.1, "response_format": {"type": "json_object"}}
        if MODELLE[self.modell_key].get("denken_aus"):      # Qwen3.5: kein „Nachdenken“ vor der Antwort (sonst minutenlang)
            anfrage["chat_template_kwargs"] = {"enable_thinking": False}
        return self._strom(anfrage, zaehler=zaehler, timeout=(10, 1800))


    def json_fragen(self, system: str, text: str, max_tokens: int = 300) -> str:
        """Nur Text, Antwort als JSON erzwungen (Reiter „Aufräumen“: Zielordner + Dateiname je Datei)."""
        anfrage = {"messages": [{"role": "system", "content": system}, {"role": "user", "content": text}],
                   "max_tokens": max_tokens, "temperature": 0.1, "response_format": {"type": "json_object"}}
        if MODELLE[self.modell_key].get("denken_aus"):
            anfrage["chat_template_kwargs"] = {"enable_thinking": False}
        r = requests.post(f"http://127.0.0.1:{self.port}/v1/chat/completions", timeout=900, json=anfrage)
        if r.status_code >= 400:
            raise EngineFehler(f"Modell: {r.text[:300]}")
        return r.json()["choices"][0]["message"]["content"]

    def chat(self, nachrichten: list, max_tokens: int = 1500, temperatur: float = 0.3, beim_schreiben=lambda text: True,
             zaehler=None) -> tuple[str, int, int]:
        """Gespräch (Text, Bilder als image_url) mit gestreamter Antwort. `beim_schreiben(text)` bekommt den bisher
        geschriebenen Text; gibt es False zurück (in KAI gestoppt), hört das Modell auf. → Text, Tokens ein/aus."""
        anfrage = {"messages": nachrichten, "max_tokens": max_tokens, "temperature": temperatur}
        if MODELLE[self.modell_key].get("denken_aus"):      # Qwen3.5: ohne „Nachdenken“ antworten
            anfrage["chat_template_kwargs"] = {"enable_thinking": False}
        return self._strom(anfrage, beim_schreiben, zaehler)

    def _strom(self, anfrage: dict, beim_schreiben=lambda text: True, zaehler=None, timeout=(10, 900)) -> tuple[str, int, int]:
        """Anfrage gestreamt an llama-server. `zaehler(live)` bekommt laufend die Tokens (0.1.30, Peter 02.12.: „wie viel Tokens
        benötigt werden, live sieht man nicht mehr — das war gut, um etwas zu lernen“): {ein, gelesen, aus, je_s} — erst liest das
        Modell die Frage (prompt_progress), dann schreibt es (timings je Token). Ältere llama.cpp ohne diese Felder: gezählt wird
        je Textstück."""
        anfrage = {**anfrage, "stream": True, "stream_options": {"include_usage": True}, "timings_per_token": True, "return_progress": True}
        text, ein, aus, stuecke = "", 0, 0, 0
        live = {"ein": 0, "gelesen": 0, "aus": 0, "je_s": 0.0}
        with requests.post(f"http://127.0.0.1:{self.port}/v1/chat/completions", json=anfrage, stream=True, timeout=timeout) as r:
            if r.status_code >= 400:
                raise EngineFehler(f"Modell: {r.text[:300]}")
            r.encoding = "utf-8"
            for zeile in r.iter_lines(decode_unicode=True):
                if not zeile or not zeile.startswith("data:"):
                    continue
                daten = zeile[5:].strip()
                if daten == "[DONE]":
                    break
                try:
                    j = json.loads(daten)
                except ValueError:
                    continue
                if "error" in j and not j.get("choices"):
                    raise EngineFehler(f"Modell: {str(j['error'])[:300]}")
                live_neu = zaehlen(j, live)
                for c in j.get("choices") or []:
                    stueck = (c.get("delta") or {}).get("content")
                    if stueck:
                        text += stueck; stuecke += 1
                        if not (j.get("timings") or {}).get("predicted_n"):
                            live["aus"] = max(live["aus"], stuecke)
                        live["gelesen"] = live["ein"] = max(live["ein"], live["gelesen"])
                        live_neu = True
                u = j.get("usage") or {}
                if u:
                    ein, aus = int(u.get("prompt_tokens") or ein), int(u.get("completion_tokens") or aus)
                    live.update(ein=ein or live["ein"], gelesen=ein or live["gelesen"], aus=aus or live["aus"]); live_neu = True
                if zaehler and live_neu:
                    zaehler(dict(live))
                if not beim_schreiben(text):
                    break
        return text, ein or live["ein"], aus or live["aus"]


def zaehlen(j: dict, live: dict) -> bool:
    """Zählerstände eines Stream-Stücks von llama-server übernehmen → True, wenn sich etwas geändert hat."""
    vorher = dict(live)
    p = j.get("prompt_progress") or {}
    if p:
        live["ein"] = max(live["ein"], int(p.get("total") or 0))
        live["gelesen"] = max(live["gelesen"], int(p.get("processed") or 0))
    t = j.get("timings") or {}
    if t:
        if t.get("predicted_n"):
            live["aus"] = int(t["predicted_n"])
        if t.get("predicted_per_second"):
            live["je_s"] = round(float(t["predicted_per_second"]), 1)
        n = int(t.get("prompt_n") or 0) + int(t.get("cache_n") or 0)
        if n > live["ein"]:
            live["ein"] = n
    return live != vorher


def chat_nachrichten(nachrichten: list, bild=lambda seite: b"", ocr=lambda png: "") -> list:
    """Nachrichten aus KAI → Format des Modells. Seiten (Bild/PDF) einer Nachricht werden Bilder, ihre Texterkennung
    kommt als Hilfe dazu. `bild(seite)` → PNG, `ocr(png)` → Text (leer, wenn keine Texterkennung gewünscht)."""
    import base64
    aus = []
    for m in nachrichten or []:
        rolle = m.get("role") if m.get("role") in ("system", "user", "assistant") else "user"
        seiten = m.get("seiten") or []
        if not seiten:
            aus.append({"role": rolle, "content": str(m.get("content") or "")})
            continue
        teile, erkannt = [], []
        for i, s in enumerate(seiten, 1):
            png = bild(s)
            teile.append({"type": "image_url", "image_url": {"url": "data:image/png;base64," + base64.b64encode(png).decode()}})
            t = ocr(png)
            if t:
                erkannt.append(f"Seite {i}:\n{t[:3000]}")
        text = str(m.get("content") or "")
        if erkannt:
            text += "\n\nTexterkennung der angehängten Seiten (auf dem Gerät, kann Lesefehler enthalten, nur als Hilfe):\n" + "\n\n".join(erkannt)
        teile.append({"type": "text", "text": text})
        aus.append({"role": rolle, "content": teile})
    return aus


def antwort_ergaenzen(text: str, ocr_text: str) -> str:
    """Volltext der Antwort aus der Texterkennung füllen (das Modell schreibt ihn auf dem Gerät nicht ab)."""
    if not ocr_text:
        return text
    try:
        start, ende = text.index("{"), text.rindex("}") + 1
        daten = json.loads(text[start:ende])
    except ValueError:
        return text
    if isinstance(daten, dict) and not daten.get("volltext"):
        daten["volltext"] = ocr_text
    return json.dumps(daten, ensure_ascii=False)
