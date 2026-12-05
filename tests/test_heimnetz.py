"""Chat im Heimnetz (0.1.34, Peter 2026-12-05, Klick-Dummy „Chat im Heimnetz“): Webserver der App für einen Mac ohne KAI — Anmeldung je
Art, falsches Kennwort und Sperre, Gespräche je Zugang getrennt, Antwort gestreamt (gespieltes Modell bzw. gespielter Jan.ai), Vorlesen,
Größenbegrenzung, kein Zugriff ohne Sitzung, nur eigenes Netz, HTTPS mit eigenem Zertifikat. Läuft überall (echter Server auf 127.0.0.1)."""
import json
import plistlib
import shutil
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
import requests

from kai_ki import einstellungen, heimnetz
from kai_ki.heimnetz import HeimnetzDienst

KOPF = {"X-KAI-KI": "1"}


def freier_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class EngineAttrappe:
    modell_name = "Qwen3.5 9B (empfohlen)"
    modell_key = "qwen35-9b"

    def __init__(self, pause: float = 0.0):
        self.pause = pause; self.anfragen = []; self.gestartet = 0

    def bereit(self):
        return True

    def starten(self, fortschritt=lambda t, p: None):
        self.gestartet += 1

    def chat(self, n, max_tokens=1500, temperatur=0.3, beim_schreiben=lambda t: True, zaehler=None):
        self.anfragen.append(n)
        text = ""
        for stueck in ("Felchen ", "nach ", "Müllerin-Art."):
            time.sleep(self.pause)
            text += stueck
            if not beim_schreiben(text):
                break
        return text, 12, 3


class SprecherAttrappe:
    def __init__(self):
        self.texte = []

    def sprechen(self, text, sprache="de", *a, **k):
        self.texte.append(text)
        return b"RIFF\x00\x00\x00\x00WAVEfmt ", 1.0


class HoererAttrappe:
    def hoeren(self, wav, sprache="de", fortschritt=None):
        assert wav[:4] == b"RIFF"
        return "Wie warm ist der See?"


@pytest.fixture()
def ordner(tmp_path, monkeypatch):
    monkeypatch.setattr(einstellungen, "ORDNER", tmp_path)
    monkeypatch.setattr(einstellungen, "DATEI", tmp_path / "einstellungen.json")
    return tmp_path


@pytest.fixture()
def dienst(ordner):
    gestartet = []

    def bauen(anmeldung="person", plaetze=2, engine=None, **mehr):
        cfg = {"heimnetz": {"an": True, "port": freier_port(), "anmeldung": anmeldung, **mehr}}
        d = HeimnetzDienst(cfg, engine_holen=lambda: engine or bauen.engine, sprecher_holen=lambda: bauen.sprecher,
                           hoerer_holen=lambda: HoererAttrappe(), ram_gb=16, plaetze=plaetze)
        assert d.starten(), d.fehler
        gestartet.append(d)
        d.basis = f"http://127.0.0.1:{d.e['port']}"
        return d
    bauen.engine = EngineAttrappe(); bauen.sprecher = SprecherAttrappe()
    yield bauen
    for d in gestartet:
        d.stoppen()


def anmelden(d, zugang, kennwort, bleiben=True, s=None):
    s = s or requests.Session()
    r = s.post(d.basis + "/api/anmelden", json={"zugang": zugang, "kennwort": kennwort, "bleiben": bleiben}, headers=KOPF, timeout=10)
    return s, r


def fragen(d, s, text, gid=None) -> tuple[list[dict], requests.Response]:
    r = s.post(d.basis + "/api/fragen", json={"gid": gid, "text": text}, headers=KOPF, timeout=20, stream=True)
    ereignisse = []
    if r.headers.get("Content-Type", "").startswith("text/event-stream"):
        for teil in r.iter_lines(decode_unicode=True):
            if teil and teil.startswith("data: "):
                ereignisse.append(json.loads(teil[6:]))
    return ereignisse, r


# ---------- reine Teile ----------
def test_einstellung_und_jan_adresse():
    e = heimnetz.einstellung({})
    assert e == {**heimnetz.VORGABE, "jan_url": "http://127.0.0.1:1337/v1"} and e["an"] is False and e["port"] == 8080
    assert e["anmeldung"] == "person" and e["quelle"] == "eigen" and e["https"] is False
    assert heimnetz.einstellung({"heimnetz": {"port": 80, "anmeldung": "quatsch", "quelle": "x"}})["port"] == 8080
    assert heimnetz.einstellung({"heimnetz": {"anmeldung": "quatsch"}})["anmeldung"] == "person"
    assert heimnetz.jan_adresse("127.0.0.1:1337") == "http://127.0.0.1:1337/v1"
    assert heimnetz.jan_adresse("http://mac.local:1337/v1/") == "http://mac.local:1337/v1"
    assert heimnetz.jan_adresse("ftp://x") == "" and heimnetz.jan_adresse("") == ""


def test_kennwort_nur_als_hash():
    h = heimnetz.kennwort_hash("geheim123")
    assert "geheim123" not in json.dumps(h) and len(h["salz"]) == 32
    assert heimnetz.kennwort_pruefen("geheim123", h) and not heimnetz.kennwort_pruefen("geheim124", h)
    assert heimnetz.kennwort_hash("geheim123")["hash"] != h["hash"]           # eigenes Salz je Kennwort
    assert not heimnetz.kennwort_pruefen("", h) and not heimnetz.kennwort_pruefen("x", None)


def test_nur_eigenes_netz():
    for ip in ("127.0.0.1", "192.168.178.40", "10.1.2.3", "172.16.5.4", "169.254.1.1", "::1", "fe80::1%en0", "fd00::5", "::ffff:192.168.1.2"):
        assert heimnetz.privat(ip), ip
    for ip in ("8.8.8.8", "85.13.1.1", "2a01:4f9:6a:49b7::2", "quatsch", ""):
        assert not heimnetz.privat(ip), ip


def test_zugaenge_und_sitzungen(ordner):
    z = heimnetz.Zugaenge()
    zid = z.anlegen("Chef", "geheim123")
    with pytest.raises(heimnetz.HeimnetzFehler, match="gibt es schon"):
        z.anlegen("chef", "anders456")
    with pytest.raises(heimnetz.HeimnetzFehler, match="mindestens"):
        z.anlegen("Familie", "kurz")
    assert z.pruefen("Chef", "geheim123") == zid and z.pruefen(" chef ", "geheim123") == zid
    assert z.pruefen("Chef", "falsch") is None and z.pruefen("Niemand", "geheim123") is None
    roh = (ordner / "heimnetz" / "zugaenge.json").read_text("utf-8")
    assert "geheim123" not in roh and oct((ordner / "heimnetz" / "zugaenge.json").stat().st_mode)[-3:] == "600"
    uhr = [1000.0]
    s = heimnetz.Sitzungen(uhr=lambda: uhr[0])
    t = s.neu(zid, "person", bleiben=True)
    assert t not in (ordner / "heimnetz" / "sitzungen.json").read_text("utf-8")      # nur die Prüfsumme liegt auf dem Mac
    assert s.pruefen(t, "person") == zid and s.pruefen(t, "alle") is None and s.anzahl("person") == 1
    uhr[0] += heimnetz.SITZUNG_LANG_S + 1
    assert s.pruefen(t, "person") is None and s.anzahl() == 0                      # abgelaufen


# ---------- Server ----------
def test_je_person_anmelden_und_ohne_sitzung_nichts(dienst):
    d = dienst("person")
    chef = d.zugaenge.anlegen("Chef", "geheim123")
    s = requests.Session()
    st = s.get(d.basis + "/api/stand", timeout=5).json()
    assert st["anmeldung"] == "person" and not st["angemeldet"] and st["quelle"] == "Qwen3.5 9B" and not st["mikro"]
    assert s.get(d.basis + "/api/gespraeche", timeout=5).status_code == 401
    assert s.post(d.basis + "/api/fragen", json={"text": "Hallo"}, headers=KOPF, timeout=5).status_code == 401
    assert s.post(d.basis + "/api/vorlesen", json={"gid": "x", "nr": 1}, headers=KOPF, timeout=5).status_code == 401
    # ohne eigenen Kopf (fremde Seite) wird nichts angenommen — auch nicht die Anmeldung
    assert s.post(d.basis + "/api/anmelden", json={"zugang": "Chef", "kennwort": "geheim123"}, timeout=5).status_code == 403
    _, r = anmelden(d, "Chef", "falsch", s=s)
    assert r.status_code == 401 and r.json()["fehler"] == "Zugang oder Kennwort falsch." and "Set-Cookie" not in r.headers
    _, r = anmelden(d, "Chef", "geheim123", s=s)
    assert r.status_code == 200 and r.json()["name"] == "Chef"
    keks = r.headers["Set-Cookie"]
    assert "HttpOnly" in keks and "SameSite=Strict" in keks and f"Max-Age={heimnetz.SITZUNG_LANG_S}" in keks and "Secure" not in keks
    st = s.get(d.basis + "/api/stand", timeout=5).json()
    assert st["angemeldet"] and st["name"] == "Chef"
    assert d.stand()["geraete"] == 1 and d.zugaenge.liste()[0]["zuletzt"]
    # ohne „angemeldet bleiben“: Cookie nur für die Sitzung des Browsers; dasselbe Gerät zählt nur einmal
    _, r = anmelden(d, "Chef", "geheim123", bleiben=False)
    assert "Max-Age" not in r.headers["Set-Cookie"] and d.stand()["geraete"] == 1
    # Kennwort geändert → angemeldete Geräte müssen sich neu anmelden
    d.zugaenge.kennwort_setzen(chef, "neues-kennwort"); d.sitzungen.beenden_fuer(chef)
    assert s.get(d.basis + "/api/gespraeche", timeout=5).status_code == 401
    # Abmelden
    s2, _ = anmelden(d, "Chef", "neues-kennwort")
    assert s2.post(d.basis + "/api/abmelden", headers=KOPF, timeout=5).json()["ok"]
    assert s2.get(d.basis + "/api/gespraeche", timeout=5).status_code == 401


def test_sperre_nach_fehlversuchen(dienst):
    d = dienst("person")
    d.zugaenge.anlegen("Chef", "geheim123")
    for _ in range(heimnetz.FEHLVERSUCHE - 1):
        assert anmelden(d, "Chef", "falsch")[1].status_code == 401
    r = anmelden(d, "Chef", "falsch")[1]
    assert r.status_code == 429 and "Zu viele Fehlversuche" in r.json()["fehler"]
    r = anmelden(d, "Chef", "geheim123")[1]                          # auch das richtige Kennwort hilft während der Sperre nicht
    assert r.status_code == 429 and "15 Minuten" in r.json()["fehler"]


def test_gespraeche_je_zugang_getrennt_und_gestreamt(dienst):
    d = dienst("person")
    d.zugaenge.anlegen("Chef", "geheim123"); d.zugaenge.anlegen("Familie", "familie456")
    chef, _ = anmelden(d, "Chef", "geheim123")
    ev, r = fragen(d, chef, "Hast du ein einfaches Rezept für Felchen aus dem Bodensee?")
    assert r.headers["Content-Type"].startswith("text/event-stream")
    arten = [e["art"] for e in ev]
    assert arten[0] == "start" and arten[-1] == "fertig" and arten.count("stueck") == 3
    assert "".join(e["t"] for e in ev if e["art"] == "stueck") == "Felchen nach Müllerin-Art."
    gid = ev[0]["gid"]; fertig = ev[-1]
    assert fertig["nr"] == 1 and fertig["modell"] == "Qwen3.5 9B" and fertig["titel"].startswith("Hast du ein einfaches Rezept")
    # das Modell bekam den allgemeinen Systemtext und die Frage
    n = dienst.engine.anfragen[-1]
    assert n[0]["role"] == "system" and "allgemeiner Assistent" in n[0]["content"] and n[-1]["content"].startswith("Hast du")
    liste = chef.get(d.basis + "/api/gespraeche", timeout=5).json()["gespraeche"]
    assert [g["id"] for g in liste] == [gid]
    g = chef.get(d.basis + f"/api/gespraeche/{gid}", timeout=5).json()
    assert [m["role"] for m in g["nachrichten"]] == ["user", "assistant"] and g["nachrichten"][1]["content"] == "Felchen nach Müllerin-Art."
    # weiterschreiben im selben Gespräch
    ev2, _ = fragen(d, chef, "Und als Beilage?", gid)
    assert ev2[0]["gid"] == gid and ev2[-1]["nr"] == 3
    assert len(dienst.engine.anfragen[-1]) == 1 + 3                       # System + Frage, Antwort, neue Frage
    # Familie sieht davon nichts — auch nicht über die ID
    fam, _ = anmelden(d, "Familie", "familie456")
    assert fam.get(d.basis + "/api/gespraeche", timeout=5).json()["gespraeche"] == []
    assert fam.get(d.basis + f"/api/gespraeche/{gid}", timeout=5).status_code == 404
    assert fam.post(d.basis + "/api/vorlesen", json={"gid": gid, "nr": 1}, headers=KOPF, timeout=5).status_code == 404
    # Vorlesen mit der festen Stimme: Ton vom Mac
    r = chef.post(d.basis + "/api/vorlesen", json={"gid": gid, "nr": 1}, headers=KOPF, timeout=10)
    assert r.status_code == 200 and r.headers["Content-Type"] == "audio/wav" and r.content.startswith(b"RIFF")
    assert dienst.sprecher.texte[-1] == "Felchen nach Müllerin-Art."
    assert chef.post(d.basis + "/api/vorlesen", json={"gid": gid, "nr": 0}, headers=KOPF, timeout=5).status_code == 404   # Frage: nein
    # gespeichert je Zugang in eigenem Ordner
    dateien = list((einstellungen.ORDNER / "heimnetz" / "gespraeche").glob("*/*.json"))
    assert len(dateien) == 1 and dateien[0].stem == gid


def test_ein_kennwort_fuer_alle(dienst):
    d = dienst("alle")
    assert anmelden(d, "", "irgendwas")[1].status_code == 401             # noch kein Kennwort festgelegt → niemand kommt hinein
    d.zugaenge.alle_setzen("gemeinsam1")
    a, r = anmelden(d, "", "gemeinsam1"); assert r.status_code == 200
    b = requests.Session(); b.headers["User-Agent"] = "Tablet in der Küche"               # zweites Gerät
    anmelden(d, "", "gemeinsam1", s=b)
    ev, _ = fragen(d, a, "Was kochen wir heute?")
    assert [g["id"] for g in b.get(d.basis + "/api/gespraeche", timeout=5).json()["gespraeche"]] == [ev[0]["gid"]]   # alle sehen dasselbe
    assert d.stand()["geraete"] == 2


def test_ohne_kennwort(dienst):
    d = dienst("ohne")
    s = requests.Session()
    st = s.get(d.basis + "/api/stand", timeout=5).json()
    assert st["anmeldung"] == "ohne" and st["angemeldet"] and st["name"] == "Gast"
    ev, _ = fragen(d, s, "Hallo")
    assert ev[-1]["art"] == "fertig"
    assert len(s.get(d.basis + "/api/gespraeche", timeout=5).json()["gespraeche"]) == 1
    assert d.stand()["geraete"] is None


def test_grenzen_und_nur_eigenes_netz(dienst, monkeypatch):
    d = dienst("ohne")
    s = requests.Session()
    r = s.post(d.basis + "/api/fragen", data=b"{" + b" " * (heimnetz.MAX_JSON + 10) + b"}", headers={**KOPF, "Content-Type": "application/json"}, timeout=5)
    assert r.status_code == 413
    r = s.post(d.basis + "/api/fragen", json={"text": "x" * (heimnetz.MAX_FRAGE + 1)}, headers=KOPF, timeout=5)
    assert r.status_code == 413
    assert s.post(d.basis + "/api/fragen", data="kein json", headers=KOPF, timeout=5).status_code == 400
    assert s.get(d.basis + "/api/gespraeche/../../einstellungen", timeout=5).status_code == 404       # keine Pfad-Tricks
    assert s.get(d.basis + "/../einstellungen.json", timeout=5).status_code == 404
    assert s.post(d.basis + "/api/hoeren", data=b"RIFF", headers={**KOPF, "Content-Type": "audio/wav"}, timeout=5).status_code == 403   # nur HTTPS
    r = s.post(d.basis + "/api/fragen", json={"text": "Hallo"}, headers={**KOPF, "Origin": "http://fremde-seite.example"}, timeout=5)
    assert r.status_code == 403
    monkeypatch.setattr(heimnetz, "privat", lambda ip: False)          # Gegenstelle außerhalb des eigenen Netzes
    assert s.get(d.basis + "/", timeout=5).status_code == 403


def test_seite_mit_nonce(dienst):
    d = dienst("person")
    r = requests.get(d.basis + "/", timeout=5)
    assert r.status_code == 200 and r.headers["Content-Type"].startswith("text/html")
    csp = r.headers["Content-Security-Policy"]
    nonce = csp.split("'nonce-")[1].split("'")[0]
    assert f'<script nonce="{nonce}">' in r.text and "default-src 'none'" in csp and "frame-ancestors 'none'" in csp
    assert r.headers["X-Frame-Options"] == "DENY" and "Anmelden" in r.text and "Vorlesen" in r.text
    assert "#1F6E5C" in r.text and "#54BC9F" in r.text                 # KAI-Farben hell und dunkel aus aussehen.py
    assert requests.get(d.basis + "/", timeout=5).headers["Content-Security-Policy"] != csp    # neue Nonce je Abruf


def test_gleichzeitig_hoechstens_n_fragen(dienst):
    """Mehr Fragen als Plätze: die übrigen warten mit Hinweis „wartet …“ und kommen danach dran."""
    d = dienst("ohne", plaetze=1, engine=EngineAttrappe(pause=0.4))
    ergebnisse = {}

    def frage(i):
        ergebnisse[i] = fragen(d, requests.Session(), f"Frage {i}")[0]
    faeden = [threading.Thread(target=frage, args=(i,)) for i in range(2)]
    faeden[0].start(); time.sleep(0.2); faeden[1].start()
    for f in faeden:
        f.join(20)
    assert all(e[-1]["art"] == "fertig" for e in ergebnisse.values())
    assert any(e["art"] == "wartet" for e in ergebnisse[1]) and not any(e["art"] == "wartet" for e in ergebnisse[0])


class Jan(BaseHTTPRequestHandler):
    """Gespielter Jan.ai-Server (OpenAI-kompatibel)."""
    schluessel = "jan-geheim"

    def log_message(self, *a):
        pass

    def _erlaubt(self):
        if self.headers.get("Authorization") != f"Bearer {self.schluessel}":
            self.send_response(401); self.end_headers(); return False
        return True

    def do_GET(self):
        if not self._erlaubt():
            return
        roh = json.dumps({"data": [{"id": "llama3.2-3b-instruct"}, {"id": "qwen2.5-7b"}]}).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(roh)))
        self.end_headers(); self.wfile.write(roh)

    def do_POST(self):
        if not self._erlaubt():
            return
        anfrage = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        assert anfrage["model"] == "qwen2.5-7b" and anfrage["stream"] is True
        self.send_response(200); self.send_header("Content-Type", "text/event-stream"); self.end_headers()
        for t in ("Von ", "Jan."):
            self.wfile.write(f"data: {json.dumps({'choices': [{'delta': {'content': t}}]})}\n\n".encode()); self.wfile.flush()
        self.wfile.write(b'data: {"choices":[],"usage":{"prompt_tokens":9,"completion_tokens":2}}\n\ndata: [DONE]\n\n')


def test_antworten_von_jan(dienst):
    jan = ThreadingHTTPServer(("127.0.0.1", 0), Jan)
    threading.Thread(target=jan.serve_forever, daemon=True).start()
    try:
        url = f"http://127.0.0.1:{jan.server_address[1]}/v1"
        assert heimnetz.jan_modelle(url, "jan-geheim") == ["llama3.2-3b-instruct", "qwen2.5-7b"]
        with pytest.raises(heimnetz.HeimnetzFehler, match="API-Schlüssel"):
            heimnetz.jan_modelle(url, "falsch")
        with pytest.raises(heimnetz.HeimnetzFehler, match="nicht erreichbar"):
            heimnetz.jan_modelle(f"http://127.0.0.1:{freier_port()}/v1", "")
        d = dienst("ohne", quelle="jan", jan_url=url, jan_modell="qwen2.5-7b")
        d.jan_schluessel_setzen("jan-geheim")
        assert d.jan_schluessel() == "jan-geheim"
        ev, _ = fragen(d, requests.Session(), "Hallo Jan")
        assert "".join(e["t"] for e in ev if e["art"] == "stueck") == "Von Jan." and ev[-1]["modell"] == "Jan.ai · qwen2.5-7b"
        assert not dienst.engine.anfragen                                       # das eigene Modell wurde nicht gefragt
    finally:
        jan.shutdown(); jan.server_close()


def test_anschluss_belegt(dienst, ordner):
    with socket.socket() as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 0)
        s.bind(("0.0.0.0", 0)); s.listen(1)
        port = s.getsockname()[1]
        d = HeimnetzDienst({"heimnetz": {"an": True, "port": port}}, ram_gb=16)
        assert not d.starten() and "belegt" in d.fehler and not d.laeuft()


@pytest.mark.skipif(not shutil.which("openssl"), reason="openssl fehlt")
def test_https_mit_eigenem_zertifikat(dienst):
    d = dienst("person", https=True)
    d.zugaenge.anlegen("Chef", "geheim123")
    port = d.e["port"]
    ca = einstellungen.ORDNER / "heimnetz" / "https" / "ca.pem"
    assert ca.exists() and oct((ca.parent / "ca.key").stat().st_mode)[-3:] == "600"
    # einfaches HTTP: nur Einrichtung (Zertifikat, Profil), alles andere geht auf HTTPS
    r = requests.get(f"http://127.0.0.1:{port}/", allow_redirects=False, timeout=5)
    assert r.status_code == 301 and r.headers["Location"] == f"https://127.0.0.1:{port}/"
    assert requests.get(f"http://127.0.0.1:{port}/api/stand", allow_redirects=False, timeout=5).status_code == 301
    r = requests.get(f"http://127.0.0.1:{port}/einrichten", timeout=5)
    assert r.status_code == 200 and "Profil laden" in r.text and f"https://127.0.0.1:{port}/" in r.text
    profil = plistlib.loads(requests.get(f"http://127.0.0.1:{port}/profil.mobileconfig", timeout=5).content)
    nutz = profil["PayloadContent"][0]
    assert profil["PayloadType"] == "Configuration" and nutz["PayloadType"] == "com.apple.security.root"
    der = requests.get(f"http://127.0.0.1:{port}/zertifikat.cer", timeout=5).content
    assert nutz["PayloadContent"] == der and der[:1] == b"\x30"
    # HTTPS: das Gerät vertraut der eigenen Zertifizierungsstelle → Seite, Anmeldung (Secure-Cookie), Mikrofon
    s = requests.Session(); s.verify = str(ca)
    assert s.get(f"https://127.0.0.1:{port}/", timeout=5).status_code == 200
    assert s.get(f"https://127.0.0.1:{port}/api/stand", timeout=5).json()["mikro"] is True
    r = s.post(f"https://127.0.0.1:{port}/api/anmelden", json={"zugang": "Chef", "kennwort": "geheim123"}, headers=KOPF, timeout=5)
    assert r.status_code == 200 and "Secure" in r.headers["Set-Cookie"]
    wav = b"RIFF\x24\x00\x00\x00WAVEfmt " + b"\x00" * 30
    r = s.post(f"https://127.0.0.1:{port}/api/hoeren", data=wav, headers={**KOPF, "Content-Type": "audio/wav"}, timeout=5)
    assert r.status_code == 200 and r.json()["text"] == "Wie warm ist der See?"
    assert s.post(f"https://127.0.0.1:{port}/api/hoeren", data=b"x" * 10, headers={**KOPF, "Content-Type": "audio/wav"}, timeout=5).status_code == 400
    # die eigene Zertifizierungsstelle darf nur .local-Namen und Adressen im eigenen Netz bestätigen
    import subprocess
    text = subprocess.run(["openssl", "x509", "-in", str(ca), "-noout", "-text"], capture_output=True, text=True).stdout
    assert "Name Constraints" in text and "DNS:local" in text and "IP:192.168.0.0/255.255.0.0" in text


def test_qr_code():
    from kai_ki.heimnetz_qr import QrFehler, qr_matrix, svg
    m = qr_matrix("http://192.168.178.40:8080/einrichten")
    assert len(m) == 29 and all(len(z) == 29 for z in m)              # Version 3
    for x, y in ((0, 0), (22, 0), (0, 22)):                            # drei Suchmuster: dunkler Rand, heller Ring, dunkler Kern
        assert all(m[y][x + i] for i in range(7)) and not m[y + 1][x + 1] and m[y + 3][x + 3]
    assert len(qr_matrix("A")) == 21 and len(qr_matrix("q" * 106)) == 37
    with pytest.raises(QrFehler):
        qr_matrix("x" * 107)
    assert svg("A").startswith("<svg") and 'fill="#17211F"' in svg("A")
    try:                                                               # wenn ein Leser da ist (Entwicklung): wirklich lesbar?
        import zxingcpp
        from PIL import Image
    except ImportError:
        return
    text = "https://Peters-MacBook-Air.local:8080/einrichten"
    m = qr_matrix(text); n = len(m); s = 6
    bild = Image.new("L", ((n + 8) * s, (n + 8) * s), 255); px = bild.load()
    for y in range(n):
        for x in range(n):
            if m[y][x]:
                for dy in range(s):
                    for dx in range(s):
                        px[(x + 4) * s + dx, (y + 4) * s + dy] = 0
    assert zxingcpp.read_barcodes(bild)[0].text == text


def test_eigenes_modell_startet_bei_bedarf_laedt_aber_nicht(dienst, monkeypatch):
    """Eigenes Modell nicht gestartet: liegt es auf dem Mac, startet es (Hinweis im Browser); sonst klare Meldung — geladen wird nur
    unter Einstellungen → Modelle (kein stiller Download von mehreren GB)."""
    from kai_ki import modelle

    class Kalt(EngineAttrappe):
        laeuft = False

        def bereit(self):
            return self.laeuft

        def starten(self, fortschritt=lambda t, p: None):
            fortschritt("Modell wird in den Arbeitsspeicher geladen …", 99); self.laeuft = True; self.gestartet += 1
    eng = Kalt()
    d = dienst("ohne", engine=eng)
    monkeypatch.setattr(modelle, "auf_dem_mac", lambda mid: False)
    ev, _ = fragen(d, requests.Session(), "Hallo")
    assert any(e["art"] == "fehler" and "liegt noch nicht auf dem Mac" in e["text"] for e in ev) and eng.gestartet == 0
    monkeypatch.setattr(modelle, "auf_dem_mac", lambda mid: True)
    ev, _ = fragen(d, requests.Session(), "Hallo")
    assert eng.gestartet == 1 and any(e["art"] == "hinweis" and "wird gestartet" in e["text"] for e in ev)
    assert "".join(e["t"] for e in ev if e["art"] == "stueck") == "Felchen nach Müllerin-Art."


@pytest.mark.skipif(not shutil.which("openssl"), reason="openssl fehlt")
def test_zertifikat_mit_langem_rechnernamen(tmp_path, monkeypatch):
    """macOS-Rechnernamen können länger als die 64 Zeichen eines Common Name sein (GitHub-Mac: 67) — openssl brach dann ab (0.1.34)."""
    monkeypatch.setattr(heimnetz, "ordner", lambda: tmp_path)
    lang = "sjc20-cw715-805853b2-bba7-4f6e-aa35-b7264cd218c2-12C5CE9E7CF9.local"
    assert len(lang) > 64 and len(heimnetz._cn(lang)) == 64 and heimnetz._cn("kurz") == "kurz"
    z = heimnetz.zertifikate([lang], ["192.168.178.40"])
    assert all(p.exists() for p in map(__import__("pathlib").Path, (z["ca"], z["cert"], z["key"])))
