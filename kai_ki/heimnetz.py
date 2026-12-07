"""Chat im Heimnetz (ab 0.1.34, Peter 2026-12-05, Klick-Dummy „KAI KI · Aufräumen, Chat und Vorlesen“, Reiter „Chat im Heimnetz“):
für einen Mac OHNE KAI-Verbindung (z. B. zu Hause). Die App bietet im eigenen Netz EINE Chat-Seite für den Browser an — an jedem
Rechner, Tablet oder Handy im WLAN. Antworten kommen vom Antwortmodell des Chats der App; Vorlesen mit der festen Stimme (abschaltbar);
mit HTTPS (eigenes Zertifikat) auch das Mikrofon (erkannt auf dem Mac mit Whisper). Ab 0.1.35 (Klick-Dummy Version 8): Jan.ai ist
entfallen, Anmeldung nur noch „Benutzer mit Kennwort“ (EIN fester Benutzer) oder „Ohne Kennwort“, Gespräche lassen sich löschen.

Aufbau: reiner Teil ohne Qt — Webserver aus der Standardbibliothek (ThreadingHTTPServer), keine neuen Abhängigkeiten. Die Seite
selbst steht in heimnetz_seite.py, der QR-Code in heimnetz_qr.py, die Einstellungen der App in heimnetzfenster.py.

Sicherheit:
- Nur das Heimnetz: Anfragen von außerhalb privater Adressen werden abgewiesen (eine Portfreigabe im Router ist nicht nötig und
  nicht gedacht). Feste Wege, keine Dateiauslieferung (keine Pfad-Tricks möglich), Größe jeder Anfrage begrenzt.
- Anmeldung wählbar: Benutzer mit Kennwort (Vorgabe; ein Name und ein Kennwort, in der App festgelegt) · ohne Kennwort (jeder im
  WLAN). Kennwörter nur als scrypt-Hash mit Salz; Sitzung als Cookie (HttpOnly, SameSite=Strict, bei HTTPS
  Secure), „angemeldet bleiben“ 30 Tage; nach 5 Fehlversuchen 15 Minuten Sperre. Jede Änderung (POST) braucht den Kopf
  „X-KAI-KI: 1“, den eine fremde Seite nicht setzen darf.
- HTTPS: eigene kleine Zertifizierungsstelle (nur für .local-Namen und private Adressen gültig — Name Constraints), damit ein
  vertrauendes Gerät über sie keine fremden Seiten mitlesen ließe. Über einfaches HTTP gibt es dann nur noch die Einrichtung
  (/einrichten, Zertifikat, Profil für iPhone/iPad), alles andere wird auf HTTPS umgeleitet.
"""
import hashlib
import hmac
import http.server
import ipaddress
import json
import os
import plistlib
import re
import secrets
import socket
import socketserver
import ssl
import subprocess
import sys
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse


from . import einstellungen
from .gespraech import system_text, vorlese_text

VORGABE = {"an": False, "port": 8080, "anmeldung": "benutzer", "https": False, "vorlesen": True}
ANMELDUNGEN = ("benutzer", "ohne")
ANMELDUNG_NAME = {"benutzer": "Benutzer mit Kennwort", "ohne": "Ohne Kennwort"}
ALTE_ANMELDUNGEN = ("person", "alle")       # bis 0.1.34 — werden zu „benutzer“ (Zugaenge.uebernehmen)
COOKIE = "kaiki_sitzung"
SITZUNG_LANG_S = 30 * 24 * 3600              # „angemeldet bleiben“
SITZUNG_KURZ_S = 12 * 3600                   # ohne „angemeldet bleiben“ (Cookie nur bis der Browser schließt)
FEHLVERSUCHE = 5
SPERRE_S = 15 * 60
MAX_JSON = 64 * 1024                         # Fragen, Anmeldung, Vorlesen
MAX_TON = 8 * 1024 * 1024                    # Mikrofon: 2 Minuten WAV 16 kHz mono sind knapp 4 MB
MAX_FRAGE = 8000                             # Zeichen je Frage
KENNWORT_MIN = 6
GID = re.compile(r"[0-9A-Za-z-]{6,40}")
SCHLUESSELBUND_DIENST = "de.bsb.kai-ki.heimnetz"      # bis 0.1.34 lag hier der API-Schlüssel von Jan.ai — wird einmal entfernt
JAN_SCHLUESSEL = "jan/api-schluessel"
VORLESEN_AUS = "Vorlesen ist im Heimnetz ausgeschaltet."


class HeimnetzFehler(Exception):
    pass


def ordner() -> Path:
    p = einstellungen.ORDNER / "heimnetz"
    p.mkdir(parents=True, exist_ok=True)
    return p


def einstellung(cfg: dict) -> dict:
    """Einstellung „Chat im Heimnetz“ aus den App-Einstellungen, geprüft und mit Vorgaben. Ältere Anmeldearten (je Person, ein Kennwort
    für alle) gelten als „benutzer“; Angaben zu Jan.ai (bis 0.1.34) werden nicht mehr gelesen."""
    roh = cfg.get("heimnetz") or {}
    e = {**VORGABE, **{k: v for k, v in roh.items() if k in VORGABE}}
    e["an"] = bool(e["an"]); e["https"] = bool(e["https"]); e["vorlesen"] = bool(e["vorlesen"])
    try:
        e["port"] = int(e["port"])
    except (TypeError, ValueError):
        e["port"] = VORGABE["port"]
    if not 1024 <= e["port"] <= 65535:
        e["port"] = VORGABE["port"]
    e["anmeldung"] = e["anmeldung"] if e["anmeldung"] in ANMELDUNGEN else "benutzer"
    return e


def jetzt_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def zeit_text(iso: str | None) -> str:
    """„heute 12:58“, „gestern 09:10“, „03.12.“ — für „zuletzt“ in der Zugangsliste."""
    if not iso:
        return "noch nie angemeldet"
    try:
        d = datetime.fromisoformat(iso)
    except ValueError:
        return ""
    h = datetime.now()
    if d.date() == h.date():
        return f"heute {d:%H:%M}"
    if (h.date() - d.date()).days == 1:
        return f"gestern {d:%H:%M}"
    return f"{d:%d.%m.}" if d.year == h.year else f"{d:%d.%m.%Y}"


# ---------- Kennwörter ----------
def kennwort_hash(kennwort: str) -> dict:
    """Kennwort → {art, salz, hash}; scrypt (Arbeitsspeicher-hart), Rückfall PBKDF2. Nie im Klartext gespeichert."""
    salz = secrets.token_bytes(16)
    try:
        h = hashlib.scrypt(kennwort.encode("utf-8"), salt=salz, n=2 ** 14, r=8, p=1, dklen=32)
        return {"art": "scrypt", "salz": salz.hex(), "hash": h.hex()}
    except (AttributeError, ValueError):            # ohne scrypt in OpenSSL
        h = hashlib.pbkdf2_hmac("sha256", kennwort.encode("utf-8"), salz, 300_000)
        return {"art": "pbkdf2", "salz": salz.hex(), "hash": h.hex()}


def kennwort_pruefen(kennwort: str, e: dict | None) -> bool:
    if not e or not kennwort:
        return False
    try:
        salz = bytes.fromhex(e["salz"])
        if e.get("art") == "scrypt":
            h = hashlib.scrypt(kennwort.encode("utf-8"), salt=salz, n=2 ** 14, r=8, p=1, dklen=32)
        else:
            h = hashlib.pbkdf2_hmac("sha256", kennwort.encode("utf-8"), salz, 300_000)
        return hmac.compare_digest(h.hex(), e["hash"])
    except (KeyError, ValueError):
        return False


def _json_lesen(p: Path, leer):
    try:
        return json.loads(p.read_text("utf-8"))
    except (OSError, ValueError):
        return leer


def _json_schreiben(p: Path, daten) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(daten, ensure_ascii=False, indent=1), "utf-8")
    os.chmod(tmp, 0o600)
    tmp.replace(p)


class Zugaenge:
    """Der EINE Benutzer der Anmeldeart „Benutzer mit Kennwort“ (0.1.35) — Name und Kennwort-Hash, Datei nur für den Benutzer lesbar.
    Bis 0.1.34 gab es mehrere Zugänge („je Person“) bzw. ein gemeinsames Kennwort („ein Kennwort für alle“) — `uebernehmen` macht
    daraus einmal den Benutzer (s. dort)."""

    def __init__(self, datei: Path | None = None):
        self.datei = datei or (ordner() / "zugaenge.json")
        self._sperre = threading.Lock()

    def _laden(self) -> dict:
        d = _json_lesen(self.datei, {})
        return d if isinstance(d, dict) else {}

    def benutzer(self) -> dict | None:
        """{id, name, zuletzt, angelegt} oder None (noch nicht festgelegt)."""
        b = self._laden().get("benutzer")
        if not isinstance(b, dict) or not b.get("kennwort"):
            return None
        return {"id": b["id"], "name": b.get("name", ""), "zuletzt": b.get("zuletzt"), "angelegt": b.get("angelegt")}

    def name(self, zid: str) -> str:
        b = self.benutzer()
        return b["name"] if b and b["id"] == zid else ""

    @staticmethod
    def _name_pruefen(name: str) -> str:
        n = re.sub(r"\s+", " ", name or "").strip()
        if not 1 <= len(n) <= 40 or any(c in n for c in "<>\"'&/\\"):
            raise HeimnetzFehler("Name: 1 bis 40 Zeichen, ohne < > \" ' & / \\.")
        return n

    @staticmethod
    def _kennwort_pruefen(kennwort: str) -> None:
        if len(kennwort or "") < KENNWORT_MIN:
            raise HeimnetzFehler(f"Kennwort: mindestens {KENNWORT_MIN} Zeichen.")

    def benutzer_setzen(self, name: str, kennwort: str) -> str:
        """Benutzer festlegen bzw. Name/Kennwort ändern → ID. Die ID (= Ordner der Gespräche) bleibt beim Ändern dieselbe."""
        n = self._name_pruefen(name); self._kennwort_pruefen(kennwort)
        with self._sperre:
            d = self._laden()
            alt = d.get("benutzer") if isinstance(d.get("benutzer"), dict) else {}
            zid = alt.get("id") or secrets.token_hex(6)
            d["benutzer"] = {"id": zid, "name": n, "kennwort": kennwort_hash(kennwort), "angelegt": alt.get("angelegt") or jetzt_iso(),
                             "zuletzt": alt.get("zuletzt")}
            _json_schreiben(self.datei, d)
        return zid

    def pruefen(self, name: str, kennwort: str) -> str | None:
        """Anmeldung → ID des Benutzers oder None. Name ohne Groß-/Kleinschreibung."""
        d = self._laden().get("benutzer")
        n = re.sub(r"\s+", " ", name or "").strip().lower()
        if isinstance(d, dict) and d.get("name", "").lower() == n and kennwort_pruefen(kennwort, d.get("kennwort")):
            return d["id"]
        if not (isinstance(d, dict) and d.get("name", "").lower() == n):
            kennwort_pruefen(kennwort, {"art": "scrypt", "salz": "00" * 16, "hash": "00"})   # gleiche Rechenzeit, verrät nichts
        return None

    def zuletzt_merken(self, zid: str) -> None:
        with self._sperre:
            d = self._laden()
            if isinstance(d.get("benutzer"), dict) and d["benutzer"].get("id") == zid:
                d["benutzer"]["zuletzt"] = jetzt_iso(); _json_schreiben(self.datei, d)

    def uebernehmen(self, alte_art: str | None = None) -> bool:
        """Einmal beim Start (0.1.35): aus den Zugängen bis 0.1.34 den EINEN Benutzer machen. „je Person“ → der zuletzt benutzte Zugang
        (sonst der zuerst angelegte), „ein Kennwort für alle“ → Benutzer „Benutzer“ mit demselben Kennwort-Hash. Die ID bleibt — damit
        bleiben dessen Gespräche. Weitere alte Zugänge entfallen (ihre Gespräche bleiben unberührt auf dem Mac). → True = übernommen."""
        with self._sperre:
            d = self._laden()
            if "benutzer" in d or not (d.get("personen") or d.get("alle")):
                return False
            personen = d.get("personen") or {}
            alle = d.get("alle") if isinstance(d.get("alle"), dict) else None
            b = None
            if personen and (alte_art != "alle" or not alle):
                if any(v.get("zuletzt") for v in personen.values()):
                    zid, p = max(personen.items(), key=lambda kv: kv[1].get("zuletzt") or "")
                else:
                    zid, p = min(personen.items(), key=lambda kv: kv[1].get("angelegt") or "")
                b = {"id": zid, "name": p.get("name", "Benutzer"), "kennwort": p.get("kennwort"), "angelegt": p.get("angelegt"),
                     "zuletzt": p.get("zuletzt")}
            elif alle and alle.get("kennwort"):
                b = {"id": "alle", "name": "Benutzer", "kennwort": alle["kennwort"], "angelegt": alle.get("geaendert"), "zuletzt": None}
            if not b or not b.get("kennwort"):
                return False
            _json_schreiben(self.datei, {"benutzer": b, "uebernommen": jetzt_iso()})
        return True


class Sitzungen:
    """Angemeldete Geräte. Gespeichert wird nur die Prüfsumme des Sitzungsschlüssels (wer die Datei liest, kann sich damit nicht
    anmelden). Je Sitzung: Zugang, Anmeldeart, Ablauf, zuletzt gesehen."""

    def __init__(self, datei: Path | None = None, uhr=time.time):
        self.datei = datei or (ordner() / "sitzungen.json")
        self.uhr = uhr
        self._sperre = threading.Lock()

    @staticmethod
    def _schluessel(token: str) -> str:
        return hashlib.sha256(token.encode("utf-8")).hexdigest()

    def _laden(self) -> dict:
        jetzt = self.uhr()
        return {k: v for k, v in _json_lesen(self.datei, {}).items() if v.get("ablauf", 0) > jetzt}

    def neu(self, zugang: str, art: str, bleiben: bool, geraet: str = "") -> str:
        """Neue Sitzung. `geraet` (Adresse + Browser): meldet sich dasselbe Gerät mit demselben Zugang neu an, ersetzt die neue Sitzung
        die alte — sonst zählte „n Geräte angemeldet“ jede Anmeldung mit."""
        token = secrets.token_urlsafe(32)
        g = hashlib.sha256(geraet.encode("utf-8")).hexdigest()[:16] if geraet else ""
        with self._sperre:
            d = self._laden()
            if g:
                d = {k: v for k, v in d.items() if not (v.get("zugang") == zugang and v.get("geraet") == g)}
            d[self._schluessel(token)] = {"zugang": zugang, "art": art, "ablauf": self.uhr() + (SITZUNG_LANG_S if bleiben else SITZUNG_KURZ_S),
                                          "bleiben": bool(bleiben), "zuletzt": self.uhr(), "geraet": g}
            _json_schreiben(self.datei, d)
        return token

    def pruefen(self, token: str | None, art: str) -> str | None:
        """Gültige Sitzung der aktuellen Anmeldeart → Zugang, sonst None."""
        if not token:
            return None
        d = self._laden()
        s = d.get(self._schluessel(token))
        if not s or s.get("art") != art:
            return None
        if self.uhr() - s.get("zuletzt", 0) > 300:               # „zuletzt gesehen“ höchstens alle 5 Minuten schreiben
            with self._sperre:
                d = self._laden(); e = d.get(self._schluessel(token))
                if e:
                    e["zuletzt"] = self.uhr(); _json_schreiben(self.datei, d)
        return s["zugang"]

    def beenden(self, token: str | None) -> None:
        if not token:
            return
        with self._sperre:
            d = self._laden(); d.pop(self._schluessel(token), None); _json_schreiben(self.datei, d)

    def beenden_fuer(self, zugang: str | None = None) -> None:
        """Alle Sitzungen eines Zugangs (Kennwort geändert, Zugang entfernt) bzw. alle (zugang=None: Anmeldeart geändert)."""
        with self._sperre:
            d = {k: v for k, v in self._laden().items() if zugang is not None and v.get("zugang") != zugang}
            _json_schreiben(self.datei, d)

    def anzahl(self, art: str | None = None) -> int:
        return sum(1 for v in self._laden().values() if art is None or v.get("art") == art)


class Sperre:
    """Nach FEHLVERSUCHE falschen Kennwörtern (je Gerät) für SPERRE_S gesperrt."""

    def __init__(self, uhr=time.monotonic):
        self.uhr = uhr
        self._fehler: dict[str, list[float]] = {}
        self._sperre = threading.Lock()

    def rest(self, *schluessel: str) -> int:
        """Sekunden, die noch gesperrt ist (0 = frei)."""
        jetzt = self.uhr()
        with self._sperre:
            rest = 0
            for s in schluessel:
                zeiten = [t for t in self._fehler.get(s, []) if jetzt - t < SPERRE_S]
                self._fehler[s] = zeiten
                if len(zeiten) >= FEHLVERSUCHE:
                    rest = max(rest, int(SPERRE_S - (jetzt - zeiten[-FEHLVERSUCHE])) + 1)
            return rest

    def fehler(self, *schluessel: str) -> None:
        with self._sperre:
            for s in schluessel:
                self._fehler.setdefault(s, []).append(self.uhr())

    def gut(self, *schluessel: str) -> None:
        with self._sperre:
            for s in schluessel:
                self._fehler.pop(s, None)


class Ablage:
    """Gespräche im Heimnetz, je Zugang ein eigener Ordner (`heimnetz/gespraeche/<zugang>/<id>.json`)."""

    def __init__(self, wurzel: Path | None = None):
        self.wurzel = wurzel or (ordner() / "gespraeche")

    def _ordner(self, zugang: str) -> Path:
        if not re.fullmatch(r"[0-9a-z]{3,40}", zugang or ""):
            raise HeimnetzFehler("ungültiger Zugang")
        p = self.wurzel / zugang
        p.mkdir(parents=True, exist_ok=True)
        return p

    def _datei(self, zugang: str, gid: str) -> Path:
        if not GID.fullmatch(gid or ""):
            raise HeimnetzFehler("ungültige Gesprächs-ID")
        return self._ordner(zugang) / f"{gid}.json"

    def liste(self, zugang: str, q: str = "") -> list[dict]:
        """Chats dieses Zugangs, zuletzt geänderter oben. `q` (0.1.37, „Chats suchen“): wie in der App — jedes Wort muss im Titel oder
        im Text vorkommen (Groß-/Kleinschreibung egal)."""
        woerter = [w for w in (q or "").lower().split() if w]
        aus = []
        for f in self._ordner(zugang).glob("*.json"):
            g = _json_lesen(f, None)
            if isinstance(g, dict):
                if woerter:
                    text = ((g.get("titel") or "") + " " + " ".join(str(m.get("content", "")) for m in g.get("nachrichten", []))).lower()
                    if not all(w in text for w in woerter):
                        continue
                aus.append({"id": g.get("id") or f.stem, "titel": g.get("titel") or "Gespräch", "geaendert": g.get("geaendert") or ""})
        return sorted(aus, key=lambda x: x["geaendert"], reverse=True)

    def laden(self, zugang: str, gid: str) -> dict | None:
        g = _json_lesen(self._datei(zugang, gid), None)
        return g if isinstance(g, dict) else None

    def loeschen(self, zugang: str, gid: str) -> bool:
        """Gespräch dieses Zugangs löschen → True, wenn es eines gab."""
        f = self._datei(zugang, gid)
        if not f.is_file():
            return False
        f.unlink()
        return True

    def umbenennen(self, zugang: str, gid: str, titel: str) -> bool:
        """Titel eines Chats dieses Zugangs ändern → True, wenn es ihn gab (Änderungszeit bleibt, die Liste springt nicht)."""
        f = self._datei(zugang, gid)
        g = _json_lesen(f, None) if f.is_file() else None
        if not isinstance(g, dict):
            return False
        g["titel"] = titel
        _json_schreiben(f, g)
        return True

    def speichern(self, zugang: str, g: dict) -> dict:
        from .verlauf import neue_id, titel_vorlaeufig
        g = dict(g)
        g.setdefault("id", neue_id()); g.setdefault("angelegt", jetzt_iso()); g["geaendert"] = jetzt_iso()
        g["titel"] = (g.get("titel") or "").strip() or titel_vorlaeufig(next((m["content"] for m in g.get("nachrichten", []) if m.get("role") == "user"), ""))
        g["nachrichten"] = [{k: v for k, v in m.items() if k in ("role", "content", "dauer_s", "modell")}
                            for m in g.get("nachrichten", []) if m.get("role") in ("user", "assistant")]
        _json_schreiben(self._datei(zugang, g["id"]), g)
        return g


# ---------- Adressen ----------
def rechnername() -> str:
    """Bonjour-Name dieses Macs („Peters-MacBook-Air.local“) — macOS: scutil --get LocalHostName."""
    name = ""
    if sys.platform == "darwin":
        try:
            name = subprocess.run(["scutil", "--get", "LocalHostName"], capture_output=True, text=True, timeout=5).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            name = ""
    if not name:
        name = socket.gethostname().split(".")[0]
    name = re.sub(r"[^A-Za-z0-9-]", "-", name).strip("-") or "mac"
    return f"{name}.local"


def privat(ip: str) -> bool:
    """Darf diese Gegenstelle fragen? Nur eigenes Netz: private, Loopback- und Link-Local-Adressen (IPv4/IPv6)."""
    try:
        a = ipaddress.ip_address(ip.split("%")[0])
    except ValueError:
        return False
    if isinstance(a, ipaddress.IPv6Address) and a.ipv4_mapped:
        a = a.ipv4_mapped
    return a.is_private or a.is_loopback or a.is_link_local


def lan_ips() -> list[str]:
    """IPv4-Adressen dieses Macs im Heimnetz (privat, kein Loopback)."""
    ips: list[str] = []
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))                     # schickt nichts — fragt nur, über welche Adresse es hinausginge
            ips.append(s.getsockname()[0])
    except OSError:
        pass
    if sys.platform == "darwin":
        for schnitt in ("en0", "en1"):
            try:
                ip = subprocess.run(["ipconfig", "getifaddr", schnitt], capture_output=True, text=True, timeout=3).stdout.strip()
            except (OSError, subprocess.SubprocessError):
                ip = ""
            if ip:
                ips.append(ip)
    raus = []
    for ip in ips:
        try:
            a = ipaddress.ip_address(ip)
        except ValueError:
            continue
        if a.version == 4 and a.is_private and not a.is_loopback and ip not in raus:
            raus.append(ip)
    return raus


# ---------- HTTPS ----------
OPENSSL_KONFIG = """[req]
distinguished_name = dn
prompt = no
[dn]
CN = KAI KI
[ca]
basicConstraints = critical,CA:TRUE,pathlen:0
keyUsage = critical,keyCertSign,cRLSign
subjectKeyIdentifier = hash
nameConstraints = critical,permitted;DNS:local,permitted;DNS:localhost,permitted;IP:10.0.0.0/255.0.0.0,permitted;IP:172.16.0.0/255.240.0.0,permitted;IP:192.168.0.0/255.255.0.0,permitted;IP:169.254.0.0/255.255.0.0,permitted;IP:127.0.0.0/255.0.0.0
[srv]
basicConstraints = critical,CA:FALSE
keyUsage = critical,digitalSignature,keyEncipherment
extendedKeyUsage = serverAuth
subjectKeyIdentifier = hash
authorityKeyIdentifier = keyid
subjectAltName = {san}
"""


def _openssl(*argumente: str, cwd: Path) -> None:
    r = subprocess.run(["openssl", *argumente], cwd=str(cwd), capture_output=True, text=True, timeout=120)
    if r.returncode != 0:
        raise HeimnetzFehler("Zertifikat ließ sich nicht erzeugen (openssl): " + (r.stderr or r.stdout).strip()[-300:])


def _cn(text: str) -> str:
    """Common Name höchstens 64 Zeichen (X.509) — macOS-Rechnernamen können länger sein (GitHub-Mac: 67 Zeichen → openssl bricht ab).
    Maßgeblich für Browser sind ohnehin die Namen im subjectAltName, nicht der CN."""
    return text if len(text) <= 64 else text[:61] + "..."


def zertifikate(namen: list[str], ips: list[str], tage_server: int = 397) -> dict:
    """Eigene Zertifizierungsstelle (einmal, 10 Jahre) und ein Server-Zertifikat für diesen Mac (Name + Adressen; neu, wenn sich die
    Adressen ändern oder es bald abläuft). → {ca, cert, key, ca_der} (Pfade). Erzeugt mit openssl, das macOS mitbringt."""
    d = ordner() / "https"
    d.mkdir(parents=True, exist_ok=True)
    ca_key, ca_pem, key, cert, merk = d / "ca.key", d / "ca.pem", d / "server.key", d / "server.pem", d / "server.json"
    san_teile = sorted({f"DNS:{n}" for n in [*namen, "localhost"] if n} | {f"IP:{i}" for i in [*ips, "127.0.0.1"] if i})
    san = ",".join(san_teile)
    (d / "openssl.cnf").write_text(OPENSSL_KONFIG.format(san=san), "utf-8")
    if not (ca_key.exists() and ca_pem.exists()):
        ca_name = _cn("KAI KI Heimnetz (" + (namen[0] if namen else "Mac") + ")")
        _openssl("req", "-x509", "-new", "-nodes", "-newkey", "rsa:2048", "-sha256", "-days", "3650", "-keyout", "ca.key", "-out", "ca.pem",
                 "-subj", f"/CN={ca_name}/O=KAI KI", "-config", "openssl.cnf", "-extensions", "ca",
                 cwd=d)
        os.chmod(ca_key, 0o600)
        cert.unlink(missing_ok=True)
    alt = _json_lesen(merk, {})
    if not (cert.exists() and key.exists()) or alt.get("san") != san or time.time() > alt.get("ablauf", 0) - 30 * 86400:
        _openssl("req", "-new", "-nodes", "-newkey", "rsa:2048", "-sha256", "-keyout", "server.key", "-out", "server.csr",
                 "-subj", f"/CN={_cn(namen[0] if namen else 'localhost')}", "-config", "openssl.cnf", cwd=d)
        _openssl("x509", "-req", "-in", "server.csr", "-CA", "ca.pem", "-CAkey", "ca.key", "-set_serial", str(secrets.randbits(63)),
                 "-days", str(tage_server), "-sha256", "-out", "server.pem", "-extfile", "openssl.cnf", "-extensions", "srv", cwd=d)
        os.chmod(key, 0o600)
        (d / "server.csr").unlink(missing_ok=True)
        _json_schreiben(merk, {"san": san, "ablauf": time.time() + tage_server * 86400})
    ca_der = d / "ca.cer"
    if not ca_der.exists() or ca_der.stat().st_mtime < ca_pem.stat().st_mtime:
        _openssl("x509", "-in", "ca.pem", "-outform", "DER", "-out", "ca.cer", cwd=d)
    return {"ca": ca_pem, "cert": cert, "key": key, "ca_der": ca_der}


def mobileconfig(ca_der: bytes, rechner: str) -> bytes:
    """Profil für iPhone/iPad: installiert die Zertifizierungsstelle des Heimnetz-Chats (danach in Einstellungen → Allgemein → Info →
    Zertifikatsvertrauenseinstellungen einschalten)."""
    fp = hashlib.sha256(ca_der).hexdigest()
    u1, u2 = (str(uuid.uuid5(uuid.NAMESPACE_URL, f"kai-ki-heimnetz:{fp}:{i}")).upper() for i in (1, 2))
    profil = {
        "PayloadContent": [{
            "PayloadCertificateFileName": "kai-ki-heimnetz.cer", "PayloadContent": ca_der,
            "PayloadDescription": "Vertrauen für den Chat im Heimnetz auf diesem Mac (nur .local-Namen und Adressen im eigenen Netz).",
            "PayloadDisplayName": f"KAI KI Heimnetz ({rechner})", "PayloadIdentifier": f"de.bsb.kai-ki.heimnetz.ca.{fp[:12]}",
            "PayloadType": "com.apple.security.root", "PayloadUUID": u1, "PayloadVersion": 1}],
        "PayloadDescription": "Chat im Heimnetz der App KAI KI: damit das iPhone/iPad die verschlüsselte Seite (HTTPS) und das Mikrofon nutzen kann.",
        "PayloadDisplayName": "KAI KI – Chat im Heimnetz", "PayloadIdentifier": f"de.bsb.kai-ki.heimnetz.{fp[:12]}",
        "PayloadRemovalDisallowed": False, "PayloadType": "Configuration", "PayloadUUID": u2, "PayloadVersion": 1,
    }
    return plistlib.dumps(profil)


# ---------- Antworten ----------
def jan_schluessel_entfernen(lauf=subprocess.run) -> None:
    """Jan.ai ist entfallen (0.1.35): den bis 0.1.34 im Schlüsselbund abgelegten API-Schlüssel einmal entfernen (nur auf dem Mac;
    nicht vorhanden oder kein Mac = nichts zu tun)."""
    if sys.platform != "darwin" or not os.path.exists("/usr/bin/security"):
        return
    try:
        lauf(["/usr/bin/security", "delete-generic-password", "-a", JAN_SCHLUESSEL, "-s", SCHLUESSELBUND_DIENST], capture_output=True,
             timeout=30)
    except (OSError, subprocess.SubprocessError):
        pass


# ---------- Webserver ----------
class _Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    request_queue_size = 32

    def __init__(self, adresse, handler, dienst):
        self.dienst = dienst
        super().__init__(adresse, handler)

    def finish_request(self, request, client_address):
        """Ist HTTPS an, entscheidet das erste Byte: TLS (0x16) → verschlüsselt, sonst einfaches HTTP (nur Einrichtung). So reicht EIN
        Anschluss für beides — der QR-Code für iPhone/iPad zeigt auf die einfache Einrichtungsseite."""
        ctx = self.dienst._tls
        sicher_sock = None
        if ctx is not None:
            try:
                request.settimeout(10)
                erstes = request.recv(1, socket.MSG_PEEK)
            except OSError:
                return
            if erstes == b"\x16":
                try:
                    sicher_sock = ctx.wrap_socket(request, server_side=True)
                except (ssl.SSLError, OSError):
                    return
                request = sicher_sock
        try:
            self.RequestHandlerClass(request, client_address, self)
        finally:
            if sicher_sock is not None:
                try:
                    sicher_sock.close()
                except OSError:
                    pass

    def handle_error(self, request, client_address):     # abgebrochene Verbindungen nicht als Fehler ausgeben
        pass


class _Anfrage(http.server.BaseHTTPRequestHandler):
    server_version = "KAI-KI"
    sys_version = ""
    protocol_version = "HTTP/1.0"                 # Ende der Antwort = Ende der Verbindung (einfaches Streaming)
    timeout = 60

    def setup(self):
        super().setup()
        self.sicher = isinstance(self.connection, ssl.SSLSocket)

    def log_message(self, *_a):                   # nichts auf die Konsole (keine Fragen/Kennwörter in Protokollen)
        pass

    def do_GET(self):
        self.server.dienst._bearbeiten(self, "GET")

    def do_POST(self):
        self.server.dienst._bearbeiten(self, "POST")

    def do_HEAD(self):
        self._kurz(405, "Nicht erlaubt")

    def _kurz(self, code: int, text: str):
        self.send_response(code); self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(text.encode()))); self.end_headers(); self.wfile.write(text.encode())


class HeimnetzDienst:
    """Der Chat im Heimnetz: Einstellung, Zugänge, Sitzungen, Webserver. Die App gibt hinein, woher Antworten, Stimme und Hören kommen:
    engine_holen() → Engine (eigenes Modell), sprecher_holen() → SprecherWahl, hoerer_holen() → Hoerer."""

    def __init__(self, cfg: dict, engine_holen=None, sprecher_holen=None, hoerer_holen=None, ram_gb: int | None = None,
                 protokoll=None, melden=lambda t: None, plaetze: int | None = None):
        from .engine import parallel_plaetze
        self.cfg = cfg
        self.engine_holen, self.sprecher_holen, self.hoerer_holen = engine_holen, sprecher_holen, hoerer_holen
        self.ram = ram_gb
        self.plaetze = plaetze or parallel_plaetze(ram_gb)
        self.protokoll = protokoll
        self.melden = melden
        self.zugaenge, self.sitzungen, self.ablage, self.sperre = Zugaenge(), Sitzungen(), Ablage(), Sperre()
        self._uebernehmen()
        self._server: _Server | None = None
        self._faden: threading.Thread | None = None
        self._tls: ssl.SSLContext | None = None
        self.fehler = ""
        self._platz = threading.BoundedSemaphore(self.plaetze)
        self._wartend = 0
        self._zaehler_sperre = threading.Lock()
        self._nr = 0
        self._vorlese_laeufe: dict = {}                # 0.1.37: je Zugang das laufende Vorlesen (für die Aktivität)
        self.rechner = rechnername()

    # ---------- Einstellung ----------
    @property
    def e(self) -> dict:
        return einstellung(self.cfg)

    def _uebernehmen(self) -> None:
        """Einstellungen bis 0.1.34 übernehmen (einmal): alte Anmeldeart → „benutzer“ (Zugaenge.uebernehmen), Angaben zu Jan.ai weg
        (samt API-Schlüssel im Schlüsselbund). Die geänderten Einstellungen schreibt die App beim nächsten Speichern."""
        h = self.cfg.get("heimnetz")
        alt = h.get("anmeldung") if isinstance(h, dict) else None
        self.zugaenge.uebernehmen(alt)                 # nur wenn es noch Zugänge von früher gibt
        if not isinstance(h, dict):
            return
        if alt in ALTE_ANMELDUNGEN:
            h["anmeldung"] = "benutzer"
        if any(k in h for k in ("quelle", "jan_url", "jan_modell")):
            for k in ("quelle", "jan_url", "jan_modell"):
                h.pop(k, None)
            jan_schluessel_entfernen()

    def adressen(self) -> list[str]:
        """Adressen für Einstellungen: Bonjour-Name und IP(s), mit http/https je nach Einstellung."""
        e = self.e
        art = "https" if e["https"] else "http"
        return [f"{art}://{h}:{e['port']}" for h in [self.rechner, *lan_ips()]]

    def einrichten_adresse(self) -> str:
        """Einrichtungsseite (immer über einfaches HTTP, mit IP — der QR-Code für iPhone/iPad)."""
        ips = lan_ips()
        return f"http://{ips[0] if ips else self.rechner}:{self.e['port']}/einrichten"

    def quelle_text(self) -> str:
        """Name des Antwortmodells (das des Chats der App)."""
        try:
            eng = self.engine_holen() if self.engine_holen else None
            return eng.modell_name.replace(" (empfohlen)", "") if eng else "eigenes Modell"
        except Exception:  # noqa: BLE001
            return "eigenes Modell"

    # ---------- Starten / Anhalten ----------
    def laeuft(self) -> bool:
        return self._server is not None

    def starten(self) -> bool:
        """Webserver starten (bzw. mit neuer Einstellung neu starten). → True, wenn er läuft; sonst steht der Grund in self.fehler."""
        self.stoppen()
        e = self.e
        self.fehler = ""
        self._tls = None
        if e["https"]:
            try:
                z = zertifikate([self.rechner], lan_ips())
                ctx = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
                ctx.minimum_version = ssl.TLSVersion.TLSv1_2
                ctx.load_cert_chain(str(z["cert"]), str(z["key"]))
                self._tls = ctx
            except (HeimnetzFehler, ssl.SSLError, OSError) as ex:
                self.fehler = f"HTTPS: {ex}"
                return False
        try:
            self._server = _Server(("0.0.0.0", e["port"]), _Anfrage, self)
        except OSError as ex:
            self._server = None
            self.fehler = (f"Anschluss {e['port']} ist schon belegt — anderen Anschluss wählen." if getattr(ex, "errno", None) in (48, 98)
                           else f"Chat-Seite startet nicht: {ex}")
            return False
        self._faden = threading.Thread(target=self._server.serve_forever, kwargs={"poll_interval": 0.5}, name="heimnetz", daemon=True)
        self._faden.start()
        self.melden(f"Chat im Heimnetz läuft: {', '.join(self.adressen())}")
        return True

    def stoppen(self) -> None:
        s, self._server = self._server, None
        if s is not None:
            s.shutdown(); s.server_close()
            self.melden("Chat im Heimnetz angehalten.")

    def anwenden(self) -> bool:
        """Einstellung übernehmen: an → (neu) starten, aus → anhalten."""
        if self.e["an"]:
            return self.starten()
        self.stoppen(); self.fehler = ""
        return False

    def stand(self) -> dict:
        """Für Einstellungen: {laeuft, geraete, fehler}."""
        e = self.e
        return {"laeuft": self.laeuft(), "geraete": self.sitzungen.anzahl("benutzer") if e["anmeldung"] != "ohne" else None,
                "fehler": self.fehler}

    # ---------- Anfragen ----------
    def _bearbeiten(self, h: _Anfrage, methode: str) -> None:
        try:
            self._route(h, methode)
        except (BrokenPipeError, ConnectionResetError, ssl.SSLError, socket.timeout):
            pass
        except Exception as ex:  # noqa: BLE001 — nie den Server mitreißen
            try:
                self._json(h, 500, {"fehler": f"Interner Fehler: {ex.__class__.__name__}"})
            except OSError:
                pass

    def _kopf_sicher(self, h, typ: str, laenge: int | None = None, extra: dict | None = None, code: int = 200,
                     nonce: str | None = None) -> None:
        h.send_response(code)
        h.send_header("Content-Type", typ)
        if laenge is not None:
            h.send_header("Content-Length", str(laenge))
        h.send_header("X-Content-Type-Options", "nosniff")
        h.send_header("Referrer-Policy", "no-referrer")
        h.send_header("X-Frame-Options", "DENY")
        h.send_header("Cache-Control", "no-store")
        csp = ("default-src 'none'; connect-src 'self'; img-src 'self' data:; media-src 'self' blob:; style-src 'unsafe-inline'; "
               "base-uri 'none'; form-action 'self'; frame-ancestors 'none'" + (f"; script-src 'nonce-{nonce}'" if nonce else ""))
        h.send_header("Content-Security-Policy", csp)
        for k, v in (extra or {}).items():
            h.send_header(k, v)
        h.end_headers()

    def _json(self, h, code: int, daten: dict, extra: dict | None = None) -> None:
        roh = json.dumps(daten, ensure_ascii=False).encode("utf-8")
        self._kopf_sicher(h, "application/json; charset=utf-8", len(roh), extra, code)
        h.wfile.write(roh)

    def _text(self, h, code: int, typ: str, roh: bytes, extra: dict | None = None, nonce: str | None = None) -> None:
        self._kopf_sicher(h, typ, len(roh), extra, code, nonce)
        h.wfile.write(roh)

    def _cookie(self, h) -> str | None:
        for teil in (h.headers.get("Cookie") or "").split(";"):
            k, _, v = teil.strip().partition("=")
            if k == COOKIE and v:
                return v
        return None

    def _host(self, h) -> str:
        """Host aus der Anfrage (nur Name/Adresse ohne Anschluss), sonst der Bonjour-Name."""
        roh = (h.headers.get("Host") or "").strip()
        m = re.fullmatch(r"(\[[0-9a-fA-F:]+\]|[A-Za-z0-9.-]+)(:\d+)?", roh)
        return m.group(1) if m else self.rechner

    def _zugang(self, h) -> str | None:
        """Angemeldeter Zugang dieser Anfrage (Ordnername der Gespräche) oder None."""
        if self.e["anmeldung"] == "ohne":
            return "ohne"
        zugang = self.sitzungen.pruefen(self._cookie(h), "benutzer")
        b = self.zugaenge.benutzer()
        return zugang if zugang and b and b["id"] == zugang else None      # Benutzer neu festgelegt → alte Sitzung gilt nicht

    def _name(self, zugang: str) -> str:
        return "Gast" if zugang == "ohne" else (self.zugaenge.name(zugang) or "?")

    def _body(self, h, grenze: int) -> bytes | None:
        """Rumpf lesen (mit Größenbegrenzung) — None, wenn schon eine Fehlerantwort geschickt wurde."""
        try:
            n = int(h.headers.get("Content-Length") or "-1")
        except ValueError:
            n = -1
        if n < 0:
            self._json(h, 411, {"fehler": "Länge der Anfrage fehlt."}); return None
        if n > grenze:
            h.close_connection = True
            self._json(h, 413, {"fehler": "Anfrage zu groß."}); return None
        return h.rfile.read(n) if n else b""

    def _json_body(self, h) -> dict | None:
        roh = self._body(h, MAX_JSON)
        if roh is None:
            return None
        try:
            d = json.loads(roh.decode("utf-8") or "{}")
        except (ValueError, UnicodeDecodeError):
            self._json(h, 400, {"fehler": "Ungültige Anfrage."}); return None
        if not isinstance(d, dict):
            self._json(h, 400, {"fehler": "Ungültige Anfrage."}); return None
        return d

    def _route(self, h: _Anfrage, methode: str) -> None:
        gegen = h.client_address[0] if h.client_address else ""
        if not privat(gegen):
            h._kurz(403, "Nur im eigenen Netz erreichbar."); return
        pfad = urlparse(h.path).path
        e = self.e
        # HTTPS an, aber einfache Verbindung: nur Einrichtung, sonst umleiten
        if self._tls is not None and not h.sicher:
            if methode == "GET" and pfad in ("/einrichten", "/zertifikat.cer", "/profil.mobileconfig"):
                return self._einrichtung(h, pfad)
            ziel = f"https://{self._host(h)}:{e['port']}{pfad if methode == 'GET' and pfad == '/' else '/'}"
            h.send_response(301); h.send_header("Location", ziel); h.send_header("Content-Length", "0"); h.end_headers()
            return
        if methode == "GET":
            if pfad in ("/einrichten", "/zertifikat.cer", "/profil.mobileconfig"):
                return self._einrichtung(h, pfad)
            if pfad == "/":
                return self._seite(h)
            if pfad == "/api/stand":
                return self._stand(h)
            if pfad == "/api/gespraeche" or pfad.startswith("/api/gespraeche/"):
                return self._gespraeche(h, pfad)
            return self._json(h, 404, {"fehler": "Nicht gefunden."})
        if methode != "POST":
            return self._json(h, 405, {"fehler": "Nicht erlaubt."})
        # Schutz gegen fremde Seiten (CSRF): eigener Kopf + gleiche Herkunft
        if h.headers.get("X-KAI-KI") != "1":
            return self._json(h, 403, {"fehler": "Anfrage abgelehnt."})
        herkunft = h.headers.get("Origin")
        if herkunft and urlparse(herkunft).hostname not in (self._host(h).strip("[]"), None):
            return self._json(h, 403, {"fehler": "Anfrage abgelehnt."})
        if pfad == "/api/anmelden":
            return self._anmelden(h, gegen)
        if pfad == "/api/abmelden":
            self.sitzungen.beenden(self._cookie(h))
            return self._json(h, 200, {"ok": True}, {"Set-Cookie": self._cookie_text("", 0, h.sicher)})
        zugang = self._zugang(h)
        if not zugang:
            return self._json(h, 401, {"fehler": "Bitte anmelden."})
        if pfad == "/api/fragen":
            return self._fragen(h, zugang)
        if pfad == "/api/vorlesen":
            return self._vorlesen(h, zugang)
        m = re.fullmatch(r"/api/gespraeche/([^/]+)/loeschen", pfad)
        if m:
            return self._loeschen(h, zugang, m.group(1))
        m = re.fullmatch(r"/api/gespraeche/([^/]+)/umbenennen", pfad)
        if m:
            return self._umbenennen(h, zugang, m.group(1))
        if pfad == "/api/hoeren":
            return self._hoeren(h)
        return self._json(h, 404, {"fehler": "Nicht gefunden."})

    # ---------- Seiten ----------
    def _seite(self, h) -> None:
        from .heimnetz_seite import seite
        nonce = secrets.token_urlsafe(16)
        self._text(h, 200, "text/html; charset=utf-8", seite(nonce).encode("utf-8"), nonce=nonce)

    def _einrichtung(self, h, pfad: str) -> None:
        if self._tls is None:
            return self._json(h, 404, {"fehler": "HTTPS ist nicht eingeschaltet."})
        z = zertifikate([self.rechner], lan_ips())
        ca_der = z["ca_der"].read_bytes()
        if pfad == "/zertifikat.cer":
            return self._text(h, 200, "application/x-x509-ca-cert", ca_der, {"Content-Disposition": 'attachment; filename="kai-ki-heimnetz.cer"'})
        if pfad == "/profil.mobileconfig":
            return self._text(h, 200, "application/x-apple-aspen-config", mobileconfig(ca_der, self.rechner),
                              {"Content-Disposition": 'attachment; filename="kai-ki-heimnetz.mobileconfig"'})
        from .heimnetz_seite import einrichten_seite
        ziel = f"https://{self._host(h)}:{self.e['port']}/"
        self._text(h, 200, "text/html; charset=utf-8", einrichten_seite(ziel, self.rechner).encode("utf-8"))

    def _stand(self, h) -> None:
        e = self.e
        zugang = self._zugang(h)
        self._json(h, 200, {"anmeldung": e["anmeldung"], "angemeldet": bool(zugang), "name": self._name(zugang) if zugang else "",
                            "rechner": self.rechner.removesuffix(".local"), "quelle": self.quelle_text(),
                            "mikro": bool(self._tls is not None and h.sicher), "plaetze": self.plaetze, "vorlesen": e["vorlesen"]})

    def _cookie_text(self, token: str, alter: int | None, sicher: bool) -> str:
        teile = [f"{COOKIE}={token}", "Path=/", "HttpOnly", "SameSite=Strict"]
        if alter is not None:
            teile.append(f"Max-Age={alter}")
        if sicher:
            teile.append("Secure")
        return "; ".join(teile)

    def _anmelden(self, h, gegen: str) -> None:
        d = self._json_body(h)
        if d is None:
            return
        if self.e["anmeldung"] == "ohne":
            return self._json(h, 200, {"ok": True, "name": "Gast"})
        name = str(d.get("zugang") or d.get("benutzer") or "")[:60]
        kennwort = str(d.get("kennwort") or "")[:200]
        bleiben = bool(d.get("bleiben", True))
        schluessel = (f"ip:{gegen}",)              # je Gerät — ein Gast im WLAN soll den Benutzer nicht sperren können
        rest = self.sperre.rest(*schluessel)
        if rest:
            return self._json(h, 429, {"fehler": f"Zu viele Fehlversuche. Bitte in {max(1, rest // 60)} Minuten noch einmal."})
        zugang = self.zugaenge.pruefen(name, kennwort)
        if not zugang:
            self.sperre.fehler(*schluessel)
            rest = self.sperre.rest(*schluessel)
            return self._json(h, 401 if not rest else 429, {"fehler": "Benutzer oder Kennwort falsch." if not rest else
                                                            f"Zu viele Fehlversuche. Bitte in {max(1, rest // 60)} Minuten noch einmal."})
        self.sperre.gut(*schluessel)
        self.zugaenge.zuletzt_merken(zugang)
        token = self.sitzungen.neu(zugang, "benutzer", bleiben, geraet=f"{gegen}|{h.headers.get('User-Agent', '')[:200]}")
        self._json(h, 200, {"ok": True, "name": self._name(zugang)},
                   {"Set-Cookie": self._cookie_text(token, SITZUNG_LANG_S if bleiben else None, h.sicher)})

    def _gespraeche(self, h, pfad: str) -> None:
        zugang = self._zugang(h)
        if not zugang:
            return self._json(h, 401, {"fehler": "Bitte anmelden."})
        if pfad == "/api/gespraeche":
            from urllib.parse import parse_qs
            q = (parse_qs(urlparse(h.path).query).get("q") or [""])[0][:200]
            return self._json(h, 200, {"gespraeche": self.ablage.liste(zugang, q)})
        gid = pfad.rsplit("/", 1)[-1]
        if not GID.fullmatch(gid):
            return self._json(h, 404, {"fehler": "Nicht gefunden."})
        g = self.ablage.laden(zugang, gid)
        if not g:
            return self._json(h, 404, {"fehler": "Nicht gefunden."})
        self._json(h, 200, {"id": g["id"], "titel": g.get("titel"), "nachrichten": g.get("nachrichten") or []})

    # ---------- Fragen (gestreamt) ----------
    def _fragen(self, h, zugang: str) -> None:
        d = self._json_body(h)
        if d is None:
            return
        text = str(d.get("text") or "").strip()
        if not text:
            return self._json(h, 400, {"fehler": "Frage fehlt."})
        if len(text) > MAX_FRAGE:
            return self._json(h, 413, {"fehler": f"Frage zu lang (höchstens {MAX_FRAGE} Zeichen)."})
        gid = d.get("gid")
        g = self.ablage.laden(zugang, gid) if isinstance(gid, str) and GID.fullmatch(gid) else None
        if g is None:
            g = {"nachrichten": []}
        g["nachrichten"] = list(g.get("nachrichten") or []) + [{"role": "user", "content": text}]
        g = self.ablage.speichern(zugang, g)

        h.send_response(200)
        for k, v in (("Content-Type", "text/event-stream; charset=utf-8"), ("Cache-Control", "no-store"), ("X-Accel-Buffering", "no"),
                     ("X-Content-Type-Options", "nosniff"), ("Connection", "close")):
            h.send_header(k, v)
        h.end_headers()
        offen = [True]

        def senden(daten: dict) -> bool:
            if not offen[0]:
                return False
            try:
                h.wfile.write(f"data: {json.dumps(daten, ensure_ascii=False)}\n\n".encode("utf-8")); h.wfile.flush()
                return True
            except (OSError, ssl.SSLError):
                offen[0] = False
                return False

        senden({"art": "start", "gid": g["id"], "titel": g["titel"]})
        # höchstens so viele Fragen gleichzeitig, wie das Modell Plätze hat — der Rest wartet mit Hinweis
        with self._zaehler_sperre:
            self._wartend += 1; vor_dir = self._wartend - 1
        hat_platz = self._platz.acquire(blocking=False)
        if not hat_platz:
            senden({"art": "wartet", "text": f"wartet … ({vor_dir} {'Frage' if vor_dir == 1 else 'Fragen'} vor dir)" if vor_dir else "wartet …"})
            while not self._platz.acquire(timeout=10):
                if not senden({"art": "wartet", "text": "wartet …"}):          # Seite geschlossen → nicht mehr warten
                    with self._zaehler_sperre:
                        self._wartend -= 1
                    return
        with self._zaehler_sperre:
            self._wartend -= 1
        beginn = time.time()
        with self._zaehler_sperre:
            self._nr += 1; schluessel = f"heim:{self._nr}"
        modell = self.quelle_text()
        if self.protokoll:
            self.protokoll.begonnen(schluessel, f"Heimnetz · {self._name(zugang)}", "chat_mac", text[:80], modell)
        antwort, ein, aus, fehler = "", 0, 0, ""
        try:
            verlauf = [{"role": "system", "content": system_text()}] + [{"role": m["role"], "content": m["content"]} for m in g["nachrichten"][-12:]]

            def stueck(t: str) -> bool:
                return senden({"art": "stueck", "t": t})
            antwort, ein, aus = self._eigenes_modell(verlauf, senden, stueck, schluessel)
        except Exception as ex:  # noqa: BLE001
            fehler = str(ex) or ex.__class__.__name__
        finally:
            self._platz.release()
        dauer = round(time.time() - beginn, 1)
        if self.protokoll:
            self.protokoll.beendet(schluessel, {"von": f"Heimnetz · {self._name(zugang)}", "art": "chat_mac", "ok": not fehler, "dauer_s": dauer,
                                                "tokens_ein": ein, "tokens_aus": aus, "fehler": fehler, "gestoppt": not offen[0],
                                                "modell": modell})
        if antwort.strip():
            g = self.ablage.laden(zugang, g["id"]) or g
            g["nachrichten"] = list(g.get("nachrichten") or []) + [{"role": "assistant", "content": antwort.strip() + ("" if offen[0] else " …"),
                                                                     "dauer_s": dauer, "modell": modell}]
            g = self.ablage.speichern(zugang, g)
        if fehler:
            senden({"art": "fehler", "text": fehler})
        senden({"art": "fertig", "dauer_s": dauer, "modell": modell, "nr": len(g["nachrichten"]) - 1, "titel": g.get("titel")})

    def _eigenes_modell(self, verlauf: list, senden, stueck, schluessel: str) -> tuple[str, int, int]:
        from .engine import chat_nachrichten
        if not self.engine_holen:
            raise HeimnetzFehler("Kein Modell in der App.")
        engine = self.engine_holen()
        if not engine.bereit():
            from . import modelle                       # geladen wird nur unter Einstellungen → Modelle (kein stiller Download)
            if not modelle.auf_dem_mac(f"llm:{engine.modell_key}"):
                raise HeimnetzFehler(f"{engine.modell_name} liegt noch nicht auf dem Mac — in KAI KI unter Einstellungen → „Modelle auf "
                                     "diesem Mac“ laden.")
            senden({"art": "hinweis", "text": f"{engine.modell_name.replace(' (empfohlen)', '')} wird gestartet …"})
            engine.starten(fortschritt=lambda t, _p: senden({"art": "hinweis", "text": t}))
            senden({"art": "hinweis", "text": ""})
        bisher = [""]

        def beim_schreiben(gesamt: str) -> bool:                # Engine liefert den ganzen bisherigen Text → nur Neues schicken
            neu, bisher[0] = gesamt[len(bisher[0]):], gesamt
            return stueck(neu) if neu else True

        zaehler = (lambda live: self.protokoll.zaehlen(schluessel, live)) if self.protokoll else None
        return engine.chat(chat_nachrichten(verlauf), 1500, 0.4, beim_schreiben, zaehler=zaehler)

    # ---------- Vorlesen / Hören ----------
    def _vorlesen(self, h, zugang: str) -> None:
        d = self._json_body(h)
        if d is None:
            return
        gid, nr = d.get("gid"), d.get("nr")
        g = self.ablage.laden(zugang, gid) if isinstance(gid, str) and GID.fullmatch(gid) else None
        nachrichten = (g or {}).get("nachrichten") or []
        if not isinstance(nr, int) or not 0 <= nr < len(nachrichten) or nachrichten[nr].get("role") != "assistant":
            return self._json(h, 404, {"fehler": "Antwort nicht gefunden."})
        if not self.e["vorlesen"]:
            return self._json(h, 403, {"fehler": VORLESEN_AUS})
        if not self.sprecher_holen:
            return self._json(h, 503, {"fehler": "Vorlesen ist auf diesem Mac nicht eingerichtet."})
        from .umgebung import SprecherFehler
        from .vorlesen import vorlese_stuecke
        # 0.1.37 Satz für Satz: die Seite holt Stück `teil` (0, 1, …) — das nächste schon, während das vorige spielt; die Antwort sagt
        # in `X-Teile`, wie viele es gibt. Ohne `teil` (ältere Seite im Zwischenspeicher des Browsers) die ganze Antwort am Stück.
        teil = d.get("teil")
        text = vorlese_text(nachrichten[nr]["content"])
        stuecke = vorlese_stuecke(text) if isinstance(teil, int) else [text]
        i = teil if isinstance(teil, int) else 0
        if not 0 <= i < len(stuecke):
            return self._json(h, 404, {"fehler": "Diesen Teil gibt es nicht."})
        lauf = self._vorlese_lauf(zugang, gid, nr, i, len(stuecke))
        messung: dict = {}
        beginn = time.monotonic()
        try:
            wav, _sek = self.sprecher_holen().sprechen(stuecke[i], "de", zweck="vorlesen", messung=messung)
        except SprecherFehler as ex:                    # Stimme ausgeschaltet / liegt nicht auf dem Mac: die Meldung, wie sie ist
            self._vorlese_ende(zugang, lauf, fehler=str(ex))
            return self._json(h, 503, {"fehler": str(ex)})
        except Exception as ex:  # noqa: BLE001
            self._vorlese_ende(zugang, lauf, fehler=str(ex))
            return self._json(h, 503, {"fehler": f"Vorlesen ging nicht: {ex}"})
        if lauf is not None:
            lauf["laden_s"] += float(messung.get("laden_s") or 0)
            if i == 0:
                lauf["erster_ton_s"] = round(time.monotonic() - beginn, 1)
            if i == len(stuecke) - 1:
                self._vorlese_ende(zugang, lauf)
        self._text(h, 200, "audio/wav", wav, {"X-Teile": str(len(stuecke)), "X-Teil": str(i)})

    def _vorlese_lauf(self, zugang: str, gid: str, nr: int, i: int, n: int) -> dict | None:
        """Aktivität je Vorlesen im Heimnetz: beginnt mit Teil 0 (ein noch offenes Vorlesen desselben Zugangs gilt dann als gestoppt)."""
        with self._zaehler_sperre:
            alt = self._vorlese_laeufe.get(zugang)
            if i == 0:
                self._vorlese_laeufe[zugang] = {"gid": gid, "nr": nr, "beginn": time.monotonic(), "laden_s": 0.0, "erster_ton_s": None,
                                                "stuecke": n}
            lauf = self._vorlese_laeufe.get(zugang)
        if i == 0 and alt:
            self._vorlese_ende(zugang, alt, gestoppt=True)
        return lauf if lauf and lauf["gid"] == gid and lauf["nr"] == nr else None

    def _vorlese_ende(self, zugang: str, lauf: dict | None, fehler: str = "", gestoppt: bool = False) -> None:
        if not lauf:
            return
        with self._zaehler_sperre:
            if lauf.get("fertig"):
                return
            lauf["fertig"] = True
            if self._vorlese_laeufe.get(zugang) is lauf:
                del self._vorlese_laeufe[zugang]
        if self.protokoll:
            self.protokoll.beendet(None, {"von": f"Heimnetz · {self._name(zugang)}", "art": "vorlesen_mac", "ok": not fehler, "fehler": fehler,
                                          "gestoppt": gestoppt, "dauer_s": time.monotonic() - lauf["beginn"], "laden_s": round(lauf["laden_s"], 1),
                                          "erster_ton_s": lauf["erster_ton_s"], "stuecke": lauf["stuecke"]})

    def _umbenennen(self, h, zugang: str, gid: str) -> None:
        """Chat umbenennen (0.1.37, ⋯ in der Liste) — nur ein eigener; Titel höchstens 120 Zeichen."""
        d = self._json_body(h)
        if d is None:
            return
        titel = re.sub(r"\s+", " ", str(d.get("titel") or "")).strip()[:120]
        if not titel:
            return self._json(h, 400, {"fehler": "Bitte einen Namen eingeben."})
        if not GID.fullmatch(gid or "") or not self.ablage.umbenennen(zugang, gid, titel):
            return self._json(h, 404, {"fehler": "Nicht gefunden."})
        self._json(h, 200, {"ok": True, "titel": titel})

    def _loeschen(self, h, zugang: str, gid: str) -> None:
        """Gespräch löschen (0.1.35) — nur ein eigenes; die Rückfrage stellt die Seite."""
        if not GID.fullmatch(gid or "") or not self.ablage.loeschen(zugang, gid):
            return self._json(h, 404, {"fehler": "Nicht gefunden."})
        self._json(h, 200, {"ok": True})

    def _hoeren(self, h) -> None:
        if self._tls is None or not h.sicher:
            return self._json(h, 403, {"fehler": "Mikrofon nur über HTTPS."})
        roh = self._body(h, MAX_TON)
        if roh is None:
            return
        if roh[:4] != b"RIFF" or roh[8:12] != b"WAVE":
            return self._json(h, 400, {"fehler": "Erwartet wird eine WAV-Aufnahme."})
        if not self.hoerer_holen:
            return self._json(h, 503, {"fehler": "Spracherkennung ist auf diesem Mac nicht eingerichtet."})
        try:
            text = self.hoerer_holen().hoeren(roh, "de")
        except Exception as ex:  # noqa: BLE001
            return self._json(h, 503, {"fehler": f"Spracherkennung ging nicht: {ex}"})
        self._json(h, 200, {"text": text})
