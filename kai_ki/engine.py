"""Das Rechenprogramm für das Modell: llama.cpp (llama-server) läuft als Teil der App, nur auf diesem Mac (127.0.0.1).
Beim ersten Start lädt die App das Programm (offizielle Ausgabe von github.com/ggml-org/llama.cpp, macOS arm64) und
llama.cpp das gewählte Modell von Hugging Face. Danach läuft alles ohne Netz außer der Verbindung zu KAI."""
import io
import json
import atexit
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

from .einstellungen import MODELLE, ORDNER, eigenes_modell, geladen_liste, geladen_merken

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


def server_pfad() -> Path | None:
    for p in PROGRAMM.rglob("llama-server"):
        if p.is_file():
            return p
    return None


# Rückfall, falls GitHub nicht antwortet (Abruf-Grenze o. ä.): eine geprüfte Ausgabe (2026-11-17)
RUECKFALL = ("b12473", "https://github.com/ggml-org/llama.cpp/releases/download/b12473/llama-b12473-bin-macos-arm64.tar.gz")
ENDUNGEN = ("-bin-macos-arm64.tar.gz", "-bin-macos-arm64.zip")


def ausgabe_waehlen(releases: list) -> tuple[str, str] | None:
    """Neueste Ausgabe mit macOS-arm64-Datei → (Tag, Adresse). llama.cpp veröffentlicht seine Builds als „Vorabversion“
    (die „neueste“ Version hat keine Dateien), früher als .zip, seit Herbst 2026 als .tar.gz — beides wird genommen."""
    for rel in releases or []:
        for a in rel.get("assets", []) or []:
            if a.get("name", "").endswith(ENDUNGEN):
                return rel.get("tag_name", "?"), a["browser_download_url"]
    return None


def entpacken(daten: bytes, name: str, ziel: Path) -> None:
    ziel.mkdir(parents=True, exist_ok=True)
    if name.endswith(".zip"):
        with zipfile.ZipFile(io.BytesIO(daten)) as z:
            z.extractall(ziel)
    else:
        with tarfile.open(fileobj=io.BytesIO(daten), mode="r:gz") as t:
            t.extractall(ziel, filter="data")       # nur innerhalb des Ziels, Verweise (libggml.dylib → …) bleiben


def programm_laden(melden=print) -> Path:
    """Neueste llama.cpp-Ausgabe für macOS (arm64) holen, falls noch nicht da."""
    p = server_pfad()
    if p:
        return p
    melden("Rechenprogramm (llama.cpp) wird geladen …")
    try:
        r = requests.get("https://api.github.com/repos/ggml-org/llama.cpp/releases?per_page=30", timeout=30,
                         headers={"Accept": "application/vnd.github+json", "User-Agent": "KAI-KI"})
        r.raise_for_status()
        wahl = ausgabe_waehlen(r.json()) or RUECKFALL
    except Exception:  # noqa: BLE001 — dann die geprüfte Ausgabe
        wahl = RUECKFALL
    tag, url = wahl
    melden(f"Lade llama.cpp {tag} …")
    d = requests.get(url, timeout=600, headers={"User-Agent": "KAI-KI"})
    d.raise_for_status()
    entpacken(d.content, url, PROGRAMM)
    for f in PROGRAMM.rglob("*"):
        if f.is_file() and not f.is_symlink() and (f.name.startswith("llama-") or f.suffix == ".dylib"):
            f.chmod(f.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP)
    (PROGRAMM / "version.txt").write_text(tag)
    p = server_pfad()
    if not p:
        raise EngineFehler(f"llama-server fehlt in der geladenen Ausgabe {tag}")
    return p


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


def modell_quelle(key: str, melden=print) -> list:
    """Schalter für llama-server, woher das Modell kommt: Download von Hugging Face (-hf) oder eigene Datei (-m)."""
    datei = eigenes_modell(key)
    if datei is None:
        return ["-hf", MODELLE[key]["hf"]]
    if not datei.is_file():
        raise EngineFehler(f"Eigenes Modell fehlt: {datei} — erst im Reiter „Training“ erzeugen")
    quelle = ["-m", str(datei)]
    bild = bildteil_suchen(MODELLE[key].get("basis", ""))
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
    """Liegt das Antwort-Modell auf dem Mac? Dateisuche, sonst die Merkliste (einmal fertig geladen bzw. gestartet)."""
    if eigenes_modell(key) is not None:
        return bool(gguf_dateien(key))
    return bool(gguf_dateien(key)) or f"llm:{key}" in geladen_liste()


def herunterladen(key: str, fortschritt=lambda text, prozent: None, halt: threading.Event | None = None, melden=print) -> None:
    """Antwort-Modell nur HERUNTERLADEN (im Hintergrund, KAI und Chat rechnen weiter): llama-server lädt mit -hf zuerst das
    Modell und öffnet erst danach seinen Anschluss — sobald er antwortet, liegt alles da und er wird beendet. So landet die Datei
    genau dort und so, wie llama.cpp sie beim Start erwartet."""
    if auf_dem_mac(key):
        return
    quelle = modell_quelle(key, melden)
    if quelle[0] != "-hf":
        return
    server = programm_laden(melden)
    MODELL_ORDNER.mkdir(parents=True, exist_ok=True)
    halt = halt or threading.Event()
    log = open(ORDNER / "laden.log", "ab")
    proc = subprocess.Popen([str(server), *quelle, "--host", "127.0.0.1", "--port", str(PORT_LADEN), "-c", "512", "-np", "1", "-ngl", "0"],
                            stdout=log, stderr=subprocess.STDOUT, env={**os.environ, "LLAMA_CACHE": str(MODELL_ORDNER)}, cwd=str(server.parent))
    erwartet = MODELLE[key].get("bytes", 0)
    vorher, geaendert, beginn = modell_bytes(key), time.time(), time.time()   # 0.1.38: nur dieses Modell
    try:
        while True:
            if halt.is_set():
                raise EngineFehler("abgebrochen")
            if proc.poll() is not None:
                if gguf_dateien(key):
                    geladen_merken(f"llm:{key}")
                    return
                raise EngineFehler(f"Laden abgebrochen (Code {proc.returncode}) — siehe {ORDNER / 'laden.log'}")
            try:
                requests.get(f"http://127.0.0.1:{PORT_LADEN}/health", timeout=2)
                geladen_merken(f"llm:{key}")
                return                                  # Anschluss offen = Download fertig
            except requests.RequestException:
                pass
            jetzt_b = modell_bytes(key)
            if jetzt_b != vorher:
                vorher, geaendert = jetzt_b, time.time()
            text, pz = ladestand(jetzt_b, erwartet, time.time() - geaendert < 10, time.time() - beginn)
            fortschritt(text, pz)
            time.sleep(1)
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(10)
            except subprocess.TimeoutExpired:
                proc.kill()
        log.close()


def entfernen(key: str) -> int:
    """Modelldatei(en) eines Antwort-Modells löschen (der Bildteil bleibt — andere Stufen desselben Modells nutzen ihn).
    Hugging-Face-Ablage: Verweis und die Datei dahinter. → freigegebene Bytes."""
    frei = 0
    for f in gguf_dateien(key):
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
        self.plaetze = plaetze or parallel_plaetze(ram_gb())
        self.port, self.pid_datei = port, pid_datei
        self._start_sperre = threading.Lock()
        self.melden = melden
        self.proc: subprocess.Popen | None = None
        self.log = ORDNER / ("llama-server.log" if port == PORT else f"llama-server-{port}.log")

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
        for versuch in range(1, versuche + 1):
            if self.angehalten:           # während der Pause angehalten
                raise EngineFehler("angehalten")
            try:
                return self._starten(warten_s, fortschritt)
            except EngineFehler as e:
                if versuch == versuche or "nicht rechtzeitig" in str(e) or self.angehalten:
                    raise
                self.stoppen(); self.angehalten = False     # eigenes Aufräumen, kein Anhalten durch den Nutzer
                fortschritt(f"Download unterbrochen – neuer Versuch {versuch + 1} von {versuche} (setzt fort) …", None)
                time.sleep(min(60, 10 * versuch))

    def _starten(self, warten_s: int, fortschritt) -> None:
        if self.proc and self.proc.poll() is None and self.bereit():
            return                                  # läuft schon — und zwar unseres, mit unserem Modell
        uebrig_gebliebene_beenden(self.melden, self.port, self.pid_datei)
        server = programm_laden(self.melden)
        MODELL_ORDNER.mkdir(parents=True, exist_ok=True)
        umgebung = {**os.environ, "LLAMA_CACHE": str(MODELL_ORDNER)}
        quelle = modell_quelle(self.modell_key, self.melden)
        if quelle[0] == "-hf":
            self.melden(f"{self.modell_name} wird geladen (beim ersten Mal {MODELLE[self.modell_key]['groesse']} Download) …")
        else:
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
        schon_da = bool(gguf_dateien(self.modell_key)) or eigenes_modell(self.modell_key) is not None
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
