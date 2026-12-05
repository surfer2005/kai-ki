"""Chat im Heimnetz (ab 0.1.34, Peter 2026-12-05, Klick-Dummy „KAI KI · Aufräumen, Chat und Vorlesen“, Reiter „Chat im Heimnetz“):
für einen Mac OHNE KAI-Verbindung (z. B. beim Chef zu Hause). Die App bietet im eigenen Netz EINE Chat-Seite für den Browser an —
an jedem Rechner, Tablet oder Handy im WLAN. Antworten kommen vom eigenen Modell der App oder von Jan.ai; Vorlesen mit der festen
Stimme; mit HTTPS (eigenes Zertifikat) auch das Mikrofon (erkannt auf dem Mac mit Whisper).

Aufbau: reiner Teil ohne Qt — Webserver aus der Standardbibliothek (ThreadingHTTPServer), keine neuen Abhängigkeiten. Die Seite
selbst steht in heimnetz_seite.py, der QR-Code in heimnetz_qr.py, die Einstellungen der App in heimnetzfenster.py.

Sicherheit:
- Nur das Heimnetz: Anfragen von außerhalb privater Adressen werden abgewiesen (eine Portfreigabe im Router ist nicht nötig und
  nicht gedacht). Feste Wege, keine Dateiauslieferung (keine Pfad-Tricks möglich), Größe jeder Anfrage begrenzt.
- Anmeldung wählbar: je Person (Vorgabe; Gespräche je Zugang getrennt) · ein Kennwort für alle (alle sehen dieselben Gespräche) ·
  ohne Kennwort (jeder im WLAN). Kennwörter nur als scrypt-Hash mit Salz; Sitzung als Cookie (HttpOnly, SameSite=Strict, bei HTTPS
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

import requests

from . import einstellungen
from .gespraech import system_text, vorlese_text

VORGABE = {"an": False, "port": 8080, "quelle": "eigen", "jan_url": "http://127.0.0.1:1337/v1", "jan_modell": "",
           "anmeldung": "person", "https": False}
ANMELDUNGEN = ("person", "alle", "ohne")
ANMELDUNG_NAME = {"person": "Je Person", "alle": "Ein Kennwort für alle", "ohne": "Ohne Kennwort"}
QUELLEN = ("eigen", "jan")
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
SCHLUESSELBUND_DIENST = "de.bsb.kai-ki.heimnetz"
JAN_SCHLUESSEL = "jan/api-schluessel"


class HeimnetzFehler(Exception):
    pass


def ordner() -> Path:
    p = einstellungen.ORDNER / "heimnetz"
    p.mkdir(parents=True, exist_ok=True)
    return p


def einstellung(cfg: dict) -> dict:
    """Einstellung „Chat im Heimnetz“ aus den App-Einstellungen, geprüft und mit Vorgaben."""
    e = {**VORGABE, **(cfg.get("heimnetz") or {})}
    e["an"] = bool(e["an"]); e["https"] = bool(e["https"])
    try:
        e["port"] = int(e["port"])
    except (TypeError, ValueError):
        e["port"] = VORGABE["port"]
    if not 1024 <= e["port"] <= 65535:
        e["port"] = VORGABE["port"]
    e["anmeldung"] = e["anmeldung"] if e["anmeldung"] in ANMELDUNGEN else "person"
    e["quelle"] = e["quelle"] if e["quelle"] in QUELLEN else "eigen"
    e["jan_url"] = jan_adresse(e["jan_url"]) or VORGABE["jan_url"]
    return e


def jan_adresse(text: str) -> str:
    """Adresse von Jan.ai ordnen: „127.0.0.1:1337“ → „http://127.0.0.1:1337/v1“. Nur http(s) mit Rechner."""
    a = (text or "").strip().rstrip("/")
    if not a:
        return ""
    if "://" not in a:
        a = "http://" + a
    u = urlparse(a)
    if u.scheme not in ("http", "https") or not u.hostname:
        return ""
    if not u.path or u.path == "/":
        a += "/v1"
    return a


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
    """Zugänge (je Person) und das gemeinsame Kennwort (Art „ein Kennwort für alle“) — nur Hashes, Datei nur für den Benutzer lesbar."""

    def __init__(self, datei: Path | None = None):
        self.datei = datei or (ordner() / "zugaenge.json")
        self._sperre = threading.Lock()

    def _laden(self) -> dict:
        d = _json_lesen(self.datei, {})
        d.setdefault("personen", {}); d.setdefault("alle", None)
        return d

    def liste(self) -> list[dict]:
        """[{id, name, zuletzt}] nach Name."""
        d = self._laden()
        return sorted(({"id": k, "name": v.get("name", ""), "zuletzt": v.get("zuletzt"), "angelegt": v.get("angelegt")}
                       for k, v in d["personen"].items()), key=lambda x: x["name"].lower())

    def name(self, zid: str) -> str:
        return (self._laden()["personen"].get(zid) or {}).get("name", "")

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

    def anlegen(self, name: str, kennwort: str) -> str:
        n = self._name_pruefen(name); self._kennwort_pruefen(kennwort)
        with self._sperre:
            d = self._laden()
            if any(v.get("name", "").lower() == n.lower() for v in d["personen"].values()):
                raise HeimnetzFehler(f"Den Zugang „{n}“ gibt es schon.")
            zid = secrets.token_hex(6)
            d["personen"][zid] = {"name": n, "kennwort": kennwort_hash(kennwort), "angelegt": jetzt_iso(), "zuletzt": None}
            _json_schreiben(self.datei, d)
        return zid

    def kennwort_setzen(self, zid: str, kennwort: str) -> None:
        self._kennwort_pruefen(kennwort)
        with self._sperre:
            d = self._laden()
            if zid not in d["personen"]:
                raise HeimnetzFehler("Zugang nicht gefunden.")
            d["personen"][zid]["kennwort"] = kennwort_hash(kennwort)
            _json_schreiben(self.datei, d)

    def entfernen(self, zid: str) -> None:
        with self._sperre:
            d = self._laden()
            d["personen"].pop(zid, None)
            _json_schreiben(self.datei, d)

    def pruefen(self, name: str, kennwort: str) -> str | None:
        """Anmeldung je Person → Zugangs-ID oder None."""
        d = self._laden()
        n = re.sub(r"\s+", " ", name or "").strip().lower()
        zid = next((k for k, v in d["personen"].items() if v.get("name", "").lower() == n), None)
        if zid and kennwort_pruefen(kennwort, d["personen"][zid].get("kennwort")):
            return zid
        if not zid:
            kennwort_pruefen(kennwort, {"art": "scrypt", "salz": "00" * 16, "hash": "00"})   # gleiche Rechenzeit, verrät nichts
        return None

    def zuletzt_merken(self, zid: str) -> None:
        with self._sperre:
            d = self._laden()
            if zid in d["personen"]:
                d["personen"][zid]["zuletzt"] = jetzt_iso(); _json_schreiben(self.datei, d)

    def alle_setzen(self, kennwort: str) -> None:
        self._kennwort_pruefen(kennwort)
        with self._sperre:
            d = self._laden()
            d["alle"] = {"kennwort": kennwort_hash(kennwort), "geaendert": jetzt_iso()}
            _json_schreiben(self.datei, d)

    def alle_gesetzt(self) -> bool:
        return bool(self._laden().get("alle"))

    def alle_pruefen(self, kennwort: str) -> bool:
        return kennwort_pruefen(kennwort, (self._laden().get("alle") or {}).get("kennwort"))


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

    def liste(self, zugang: str) -> list[dict]:
        aus = []
        for f in self._ordner(zugang).glob("*.json"):
            g = _json_lesen(f, None)
            if isinstance(g, dict):
                aus.append({"id": g.get("id") or f.stem, "titel": g.get("titel") or "Gespräch", "geaendert": g.get("geaendert") or ""})
        return sorted(aus, key=lambda x: x["geaendert"], reverse=True)

    def laden(self, zugang: str, gid: str) -> dict | None:
        g = _json_lesen(self._datei(zugang, gid), None)
        return g if isinstance(g, dict) else None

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
def jan_modelle(url: str, schluessel: str = "", timeout: float = 8) -> list[str]:
    """„Prüfen“: GET <Jan>/models → Modellnamen. Wirft HeimnetzFehler mit verständlichem Text."""
    a = jan_adresse(url)
    if not a:
        raise HeimnetzFehler("Adresse von Jan.ai fehlt oder ist ungültig (z. B. http://127.0.0.1:1337/v1).")
    kopf = {"Authorization": f"Bearer {schluessel}"} if schluessel else {}
    try:
        r = requests.get(f"{a}/models", headers=kopf, timeout=timeout)
    except requests.RequestException as e:
        raise HeimnetzFehler(f"Jan.ai nicht erreichbar unter {a} ({e.__class__.__name__}) — läuft Jan, ist der lokale API-Server an?") from e
    if r.status_code in (401, 403):
        raise HeimnetzFehler("Jan.ai lehnt ab: API-Schlüssel falsch oder fehlt.")
    if r.status_code >= 400:
        raise HeimnetzFehler(f"Jan.ai antwortet mit Fehler {r.status_code}.")
    try:
        daten = r.json().get("data") or []
    except ValueError:
        raise HeimnetzFehler("Jan.ai antwortet nicht wie erwartet (kein JSON).") from None
    return [m.get("id") for m in daten if isinstance(m, dict) and m.get("id")]


def jan_chat(url: str, schluessel: str, modell: str, nachrichten: list, beim_schreiben, timeout=(10, 900)) -> tuple[str, int, int]:
    """Frage an Jan.ai (OpenAI-kompatibel, gestreamt). beim_schreiben(stück) → False = abbrechen. → Text, Tokens ein/aus."""
    if not modell:
        raise HeimnetzFehler("Für Jan.ai ist kein Modell gewählt — in KAI KI unter Einstellungen → Chat im Heimnetz „Prüfen“.")
    kopf = {"Authorization": f"Bearer {schluessel}"} if schluessel else {}
    anfrage = {"model": modell, "messages": nachrichten, "stream": True, "max_tokens": 1500, "temperature": 0.4}
    text, ein, aus = "", 0, 0
    try:
        with requests.post(f"{jan_adresse(url)}/chat/completions", json=anfrage, headers=kopf, stream=True, timeout=timeout) as r:
            if r.status_code >= 400:
                raise HeimnetzFehler(f"Jan.ai: Fehler {r.status_code} — {r.text[:200]}")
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
                for c in j.get("choices") or []:
                    stueck = (c.get("delta") or {}).get("content")
                    if stueck:
                        text += stueck
                        if not beim_schreiben(stueck):
                            return text, ein, aus
                u = j.get("usage") or {}
                ein, aus = int(u.get("prompt_tokens") or ein), int(u.get("completion_tokens") or aus)
    except requests.RequestException as e:
        raise HeimnetzFehler(f"Jan.ai nicht erreichbar ({e.__class__.__name__}).") from e
    return text, ein, aus


# ---------- Schlüsselbund (API-Schlüssel von Jan) ----------
def schluesselbund_standard():
    """Auf dem Mac der Schlüsselbund (Dienst de.bsb.kai-ki.heimnetz), sonst nur Arbeitsspeicher (Entwicklung/Prüfung)."""
    from . import schluesselbund as sb
    if sys.platform == "darwin" and os.path.exists(sb.PROGRAMM):
        return _MacSchluessel()
    return sb.Arbeitsspeicher()


class _MacSchluessel:
    """Wie schluesselbund.MacSchluesselbund (über /usr/bin/security, s. dort warum), nur mit eigenem Dienst für den Heimnetz-Chat."""
    bleibend = True

    def _lauf(self, argumente: list, geheim: str = ""):
        from . import schluesselbund as sb
        try:
            return subprocess.run([sb.PROGRAMM, *argumente], capture_output=True, text=True, timeout=30)
        except (OSError, subprocess.SubprocessError) as ex:
            raise sb.SchluesselbundFehler(f"Schlüsselbund nicht erreichbar: {sb.bereinigen(ex, geheim)}") from None

    def speichern(self, konto: str, wert: str) -> None:
        from . import schluesselbund as sb
        r = self._lauf(["add-generic-password", "-U", "-a", konto, "-s", SCHLUESSELBUND_DIENST, "-l", "KAI KI – Chat im Heimnetz",
                        "-w", sb._verpacken(wert)], wert)
        if r.returncode != 0:
            raise sb.SchluesselbundFehler(f"Schlüsselbund: Speichern ging nicht ({sb.bereinigen(r.stderr, wert).strip()[:200]})")

    def lesen(self, konto: str) -> str | None:
        from . import schluesselbund as sb
        r = self._lauf(["find-generic-password", "-a", konto, "-s", SCHLUESSELBUND_DIENST, "-w"])
        if r.returncode == sb.NICHT_GEFUNDEN:
            return None
        if r.returncode != 0:
            raise sb.SchluesselbundFehler(f"Schlüsselbund: Lesen ging nicht ({(r.stderr or '').strip()[:200]})")
        return sb._auspacken(r.stdout)

    def loeschen(self, konto: str) -> None:
        from . import schluesselbund as sb
        r = self._lauf(["delete-generic-password", "-a", konto, "-s", SCHLUESSELBUND_DIENST])
        if r.returncode not in (0, sb.NICHT_GEFUNDEN):
            raise sb.SchluesselbundFehler(f"Schlüsselbund: Entfernen ging nicht ({(r.stderr or '').strip()[:200]})")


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
                 protokoll=None, schluesselbund=None, melden=lambda t: None, plaetze: int | None = None):
        from .engine import parallel_plaetze
        self.cfg = cfg
        self.engine_holen, self.sprecher_holen, self.hoerer_holen = engine_holen, sprecher_holen, hoerer_holen
        self.ram = ram_gb
        self.plaetze = plaetze or parallel_plaetze(ram_gb)
        self.protokoll = protokoll
        self.melden = melden
        self.sb = schluesselbund or schluesselbund_standard()
        self.zugaenge, self.sitzungen, self.ablage, self.sperre = Zugaenge(), Sitzungen(), Ablage(), Sperre()
        self._server: _Server | None = None
        self._faden: threading.Thread | None = None
        self._tls: ssl.SSLContext | None = None
        self.fehler = ""
        self._platz = threading.BoundedSemaphore(self.plaetze)
        self._wartend = 0
        self._zaehler_sperre = threading.Lock()
        self._nr = 0
        self.rechner = rechnername()

    # ---------- Einstellung ----------
    @property
    def e(self) -> dict:
        return einstellung(self.cfg)

    def jan_schluessel(self) -> str:
        try:
            return self.sb.lesen(JAN_SCHLUESSEL) or ""
        except Exception:  # noqa: BLE001
            return ""

    def jan_schluessel_setzen(self, wert: str) -> None:
        if wert:
            self.sb.speichern(JAN_SCHLUESSEL, wert)
        else:
            self.sb.loeschen(JAN_SCHLUESSEL)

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
        e = self.e
        if e["quelle"] == "jan":
            return f"Jan.ai · {e['jan_modell'] or 'kein Modell gewählt'}"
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
        return {"laeuft": self.laeuft(), "geraete": self.sitzungen.anzahl(e["anmeldung"]) if e["anmeldung"] != "ohne" else None,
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
        art = self.e["anmeldung"]
        if art == "ohne":
            return "ohne"
        return self.sitzungen.pruefen(self._cookie(h), art)

    def _name(self, zugang: str) -> str:
        return {"alle": "alle", "ohne": "Gast"}.get(zugang) or self.zugaenge.name(zugang) or "?"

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
                            "mikro": bool(self._tls is not None and h.sicher), "plaetze": self.plaetze})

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
        art = self.e["anmeldung"]
        if art == "ohne":
            return self._json(h, 200, {"ok": True, "name": "Gast"})
        name = str(d.get("zugang") or "")[:60] if art == "person" else "alle"
        kennwort = str(d.get("kennwort") or "")[:200]
        bleiben = bool(d.get("bleiben", True))
        schluessel = (f"ip:{gegen}",)              # je Gerät — ein Gast im WLAN soll den Zugang „Chef“ nicht sperren können
        rest = self.sperre.rest(*schluessel)
        if rest:
            return self._json(h, 429, {"fehler": f"Zu viele Fehlversuche. Bitte in {max(1, rest // 60)} Minuten noch einmal."})
        if art == "person":
            zugang = self.zugaenge.pruefen(name, kennwort)
        else:
            zugang = "alle" if self.zugaenge.alle_pruefen(kennwort) else None
        if not zugang:
            self.sperre.fehler(*schluessel)
            rest = self.sperre.rest(*schluessel)
            return self._json(h, 401 if not rest else 429, {"fehler": "Zugang oder Kennwort falsch." if not rest else
                                                            f"Zu viele Fehlversuche. Bitte in {max(1, rest // 60)} Minuten noch einmal."})
        self.sperre.gut(*schluessel)
        if art == "person":
            self.zugaenge.zuletzt_merken(zugang)
        token = self.sitzungen.neu(zugang, art, bleiben, geraet=f"{gegen}|{h.headers.get('User-Agent', '')[:200]}")
        self._json(h, 200, {"ok": True, "name": self._name(zugang)},
                   {"Set-Cookie": self._cookie_text(token, SITZUNG_LANG_S if bleiben else None, h.sicher)})

    def _gespraeche(self, h, pfad: str) -> None:
        zugang = self._zugang(h)
        if not zugang:
            return self._json(h, 401, {"fehler": "Bitte anmelden."})
        if pfad == "/api/gespraeche":
            return self._json(h, 200, {"gespraeche": self.ablage.liste(zugang)})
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
        e = self.e
        modell = self.quelle_text()
        if self.protokoll:
            self.protokoll.begonnen(schluessel, f"Heimnetz · {self._name(zugang)}", "chat_mac", text[:80], modell)
        antwort, ein, aus, fehler = "", 0, 0, ""
        try:
            verlauf = [{"role": "system", "content": system_text()}] + [{"role": m["role"], "content": m["content"]} for m in g["nachrichten"][-12:]]

            def stueck(t: str) -> bool:
                return senden({"art": "stueck", "t": t})
            if e["quelle"] == "jan":
                antwort, ein, aus = jan_chat(e["jan_url"], self.jan_schluessel(), e["jan_modell"], verlauf, stueck)
            else:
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
        if not self.sprecher_holen:
            return self._json(h, 503, {"fehler": "Vorlesen ist auf diesem Mac nicht eingerichtet."})
        try:
            wav, _sek = self.sprecher_holen().sprechen(vorlese_text(nachrichten[nr]["content"]), "de")
        except Exception as ex:  # noqa: BLE001
            return self._json(h, 503, {"fehler": f"Vorlesen ging nicht: {ex}"})
        self._text(h, 200, "audio/wav", wav)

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
