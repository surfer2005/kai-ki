"""Chat im Heimnetz (0.1.34, Peter 2026-12-05, Klick-Dummy „Chat im Heimnetz“; ab 0.1.35 Klick-Dummy „KAI KI“ Version 8): Webserver der
App für einen Mac ohne KAI — Anmeldung „Benutzer mit Kennwort“ (EIN Benutzer) oder „Ohne Kennwort“, Übernahme der Zugänge bis 0.1.34,
falsches Kennwort und Sperre, Antwort gestreamt (gespieltes Modell), Vorlesen (abschaltbar, Stimme aus → Meldung), Gespräch löschen (nur
eigene), Größenbegrenzung, kein Zugriff ohne Sitzung, nur eigenes Netz, HTTPS mit eigenem Zertifikat. Jan.ai ist entfallen. Läuft überall
(echter Server auf 127.0.0.1)."""
import json
import plistlib
import shutil
import socket
import threading
import time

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
        self.texte = []; self.zwecke = []

    def sprechen(self, text, sprache="de", *a, zweck="vertonen", **k):
        self.texte.append(text); self.zwecke.append(zweck)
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

    def bauen(anmeldung="benutzer", plaetze=2, engine=None, **mehr):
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
def test_einstellung_ohne_jan():
    e = heimnetz.einstellung({})
    assert e == heimnetz.VORGABE and e["an"] is False and e["port"] == 8080 and e["https"] is False
    assert e["anmeldung"] == "benutzer" and e["vorlesen"] is True
    assert heimnetz.einstellung({"heimnetz": {"port": 80}})["port"] == 8080
    for alt in ("person", "alle", "quatsch"):                            # bis 0.1.34 bzw. unbekannt → „Benutzer mit Kennwort“
        assert heimnetz.einstellung({"heimnetz": {"anmeldung": alt}})["anmeldung"] == "benutzer"
    assert heimnetz.einstellung({"heimnetz": {"anmeldung": "ohne", "vorlesen": False}}) == {**heimnetz.VORGABE, "anmeldung": "ohne",
                                                                                            "vorlesen": False}
    e = heimnetz.einstellung({"heimnetz": {"quelle": "jan", "jan_url": "http://127.0.0.1:1337/v1", "jan_modell": "x"}})
    assert not any(k.startswith("jan") or k == "quelle" for k in e)
    assert not hasattr(heimnetz, "jan_modelle") and not hasattr(heimnetz, "jan_adresse")
    assert heimnetz.ANMELDUNG_NAME == {"benutzer": "Benutzer mit Kennwort", "ohne": "Ohne Kennwort"}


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


def test_ein_benutzer_und_sitzungen(ordner):
    z = heimnetz.Zugaenge()
    assert z.benutzer() is None and z.pruefen("Familie", "geheim123") is None
    with pytest.raises(heimnetz.HeimnetzFehler, match="mindestens"):
        z.benutzer_setzen("Familie", "kurz")
    with pytest.raises(heimnetz.HeimnetzFehler, match="Name"):
        z.benutzer_setzen("<b>", "geheim123")
    zid = z.benutzer_setzen("Familie", "geheim123")
    assert z.benutzer()["name"] == "Familie" and z.pruefen("Familie", "geheim123") == zid and z.pruefen(" familie ", "geheim123") == zid
    assert z.pruefen("Familie", "falsch") is None and z.pruefen("Niemand", "geheim123") is None
    # ändern: gleiche ID (= Ordner der Gespräche), neues Kennwort gilt, altes nicht
    assert z.benutzer_setzen("Küche", "anders456") == zid
    assert z.pruefen("Küche", "anders456") == zid and z.pruefen("Familie", "geheim123") is None and z.name(zid) == "Küche"
    roh = (ordner / "heimnetz" / "zugaenge.json").read_text("utf-8")
    assert "geheim123" not in roh and "anders456" not in roh and oct((ordner / "heimnetz" / "zugaenge.json").stat().st_mode)[-3:] == "600"
    uhr = [1000.0]
    s = heimnetz.Sitzungen(uhr=lambda: uhr[0])
    t = s.neu(zid, "benutzer", bleiben=True)
    assert t not in (ordner / "heimnetz" / "sitzungen.json").read_text("utf-8")      # nur die Prüfsumme liegt auf dem Mac
    assert s.pruefen(t, "benutzer") == zid and s.pruefen(t, "ohne") is None and s.anzahl("benutzer") == 1
    uhr[0] += heimnetz.SITZUNG_LANG_S + 1
    assert s.pruefen(t, "benutzer") is None and s.anzahl() == 0                    # abgelaufen


def _alte_zugaenge(ordner, alle=True):
    """Zugänge, wie 0.1.34 sie abgelegt hat: „je Person“ (mehrere) und „ein Kennwort für alle“."""
    from kai_ki.heimnetz import jetzt_iso, kennwort_hash
    d = {"personen": {"aaa111": {"name": "Chef", "kennwort": kennwort_hash("chef1234"), "angelegt": "2026-12-01T10:00:00",
                                 "zuletzt": "2026-12-03T09:00:00"},
                      "bbb222": {"name": "Familie", "kennwort": kennwort_hash("familie456"), "angelegt": "2026-12-01T09:00:00",
                                 "zuletzt": "2026-12-04T20:15:00"}},
         "alle": {"kennwort": kennwort_hash("gemeinsam1"), "geaendert": jetzt_iso()} if alle else None}
    (ordner / "heimnetz").mkdir(parents=True, exist_ok=True)
    (ordner / "heimnetz" / "zugaenge.json").write_text(json.dumps(d), "utf-8")
    ab = heimnetz.Ablage()
    for zid in ("aaa111", "bbb222", "alle"):
        ab.speichern(zid, {"titel": f"Gespräch von {zid}", "nachrichten": [{"role": "user", "content": "Hallo"}]})


def test_uebernahme_je_person_zuletzt_benutzter_zugang(dienst, ordner):
    """0.1.34 „je Person“ → der zuletzt benutzte Zugang wird der Benutzer; seine Gespräche bleiben; Jan.ai-Angaben verschwinden."""
    _alte_zugaenge(ordner)
    d = dienst("person", quelle="jan", jan_url="http://127.0.0.1:1337/v1", jan_modell="qwen2.5-7b")
    b = d.zugaenge.benutzer()
    assert b["id"] == "bbb222" and b["name"] == "Familie"
    assert d.cfg["heimnetz"]["anmeldung"] == "benutzer" and not any(k in d.cfg["heimnetz"] for k in ("quelle", "jan_url", "jan_modell"))
    s, r = anmelden(d, "Familie", "familie456")
    assert r.status_code == 200 and r.json()["name"] == "Familie"
    assert [g["titel"] for g in s.get(d.basis + "/api/gespraeche", timeout=5).json()["gespraeche"]] == ["Gespräch von bbb222"]
    assert anmelden(d, "Chef", "chef1234")[1].status_code == 401               # weitere alte Zugänge entfallen
    assert not d.zugaenge.uebernehmen("person")                                 # nur einmal


def test_uebernahme_ohne_zuletzt_der_zuerst_angelegte(ordner):
    from kai_ki.heimnetz import kennwort_hash
    (ordner / "heimnetz").mkdir(parents=True)
    (ordner / "heimnetz" / "zugaenge.json").write_text(json.dumps({"personen": {
        "ccc333": {"name": "Zweiter", "kennwort": kennwort_hash("zweiter12"), "angelegt": "2026-12-02T10:00:00", "zuletzt": None},
        "ddd444": {"name": "Erster", "kennwort": kennwort_hash("erster123"), "angelegt": "2026-12-01T10:00:00", "zuletzt": None}}}), "utf-8")
    z = heimnetz.Zugaenge()
    assert z.uebernehmen("person") and z.benutzer()["name"] == "Erster" and z.pruefen("Erster", "erster123") == "ddd444"


def test_uebernahme_ein_kennwort_fuer_alle(dienst, ordner):
    """0.1.34 „ein Kennwort für alle“ → Benutzer „Benutzer“ mit demselben Kennwort; die gemeinsamen Gespräche bleiben."""
    _alte_zugaenge(ordner)
    d = dienst("alle")
    b = d.zugaenge.benutzer()
    assert b["id"] == "alle" and b["name"] == "Benutzer"
    s, r = anmelden(d, "Benutzer", "gemeinsam1")
    assert r.status_code == 200
    assert [g["titel"] for g in s.get(d.basis + "/api/gespraeche", timeout=5).json()["gespraeche"]] == ["Gespräch von alle"]
    assert anmelden(d, "Familie", "familie456")[1].status_code == 401


# ---------- Server ----------
def test_benutzer_anmelden_und_ohne_sitzung_nichts(dienst):
    d = dienst()
    s = requests.Session()
    st = s.get(d.basis + "/api/stand", timeout=5).json()
    assert st["anmeldung"] == "benutzer" and not st["angemeldet"] and st["quelle"] == "Qwen3.5 9B" and not st["mikro"] and st["vorlesen"]
    assert anmelden(d, "Familie", "geheim123")[1].status_code == 401         # noch kein Benutzer festgelegt → niemand kommt hinein
    zid = d.zugaenge.benutzer_setzen("Familie", "geheim123")
    assert s.get(d.basis + "/api/gespraeche", timeout=5).status_code == 401
    assert s.post(d.basis + "/api/fragen", json={"text": "Hallo"}, headers=KOPF, timeout=5).status_code == 401
    assert s.post(d.basis + "/api/vorlesen", json={"gid": "x", "nr": 1}, headers=KOPF, timeout=5).status_code == 401
    assert s.post(d.basis + "/api/gespraeche/x/loeschen", headers=KOPF, timeout=5).status_code == 401
    # ohne eigenen Kopf (fremde Seite) wird nichts angenommen — auch nicht die Anmeldung
    assert s.post(d.basis + "/api/anmelden", json={"zugang": "Familie", "kennwort": "geheim123"}, timeout=5).status_code == 403
    _, r = anmelden(d, "Familie", "falsch", s=s)
    assert r.status_code == 401 and r.json()["fehler"] == "Benutzer oder Kennwort falsch." and "Set-Cookie" not in r.headers
    _, r = anmelden(d, "Familie", "geheim123", s=s)
    assert r.status_code == 200 and r.json()["name"] == "Familie"
    keks = r.headers["Set-Cookie"]
    assert "HttpOnly" in keks and "SameSite=Strict" in keks and f"Max-Age={heimnetz.SITZUNG_LANG_S}" in keks and "Secure" not in keks
    st = s.get(d.basis + "/api/stand", timeout=5).json()
    assert st["angemeldet"] and st["name"] == "Familie"
    assert d.stand()["geraete"] == 1 and d.zugaenge.benutzer()["zuletzt"]
    # ohne „angemeldet bleiben“: Cookie nur für die Sitzung des Browsers; dasselbe Gerät zählt nur einmal; „benutzer“ statt „zugang“ geht auch
    s3 = requests.Session()
    r = s3.post(d.basis + "/api/anmelden", json={"benutzer": "Familie", "kennwort": "geheim123", "bleiben": False}, headers=KOPF, timeout=10)
    assert r.status_code == 200 and "Max-Age" not in r.headers["Set-Cookie"]
    # Kennwort geändert → angemeldete Geräte müssen sich neu anmelden (die App beendet deren Sitzungen)
    d.zugaenge.benutzer_setzen("Familie", "neues-kennwort"); d.sitzungen.beenden_fuer(zid)
    assert s.get(d.basis + "/api/gespraeche", timeout=5).status_code == 401
    # Abmelden
    s2, _ = anmelden(d, "Familie", "neues-kennwort")
    assert s2.post(d.basis + "/api/abmelden", headers=KOPF, timeout=5).json()["ok"]
    assert s2.get(d.basis + "/api/gespraeche", timeout=5).status_code == 401


def test_sperre_nach_fehlversuchen(dienst):
    d = dienst()
    d.zugaenge.benutzer_setzen("Familie", "geheim123")
    for _ in range(heimnetz.FEHLVERSUCHE - 1):
        assert anmelden(d, "Familie", "falsch")[1].status_code == 401
    r = anmelden(d, "Familie", "falsch")[1]
    assert r.status_code == 429 and "Zu viele Fehlversuche" in r.json()["fehler"]
    r = anmelden(d, "Familie", "geheim123")[1]                       # auch das richtige Kennwort hilft während der Sperre nicht
    assert r.status_code == 429 and "15 Minuten" in r.json()["fehler"]


def test_gespraeche_gestreamt_vorlesen_und_loeschen(dienst):
    d = dienst()
    d.zugaenge.benutzer_setzen("Familie", "geheim123")
    fam, _ = anmelden(d, "Familie", "geheim123")
    ev, r = fragen(d, fam, "Hast du ein einfaches Rezept für Felchen aus dem Bodensee?")
    assert r.headers["Content-Type"].startswith("text/event-stream")
    arten = [e["art"] for e in ev]
    assert arten[0] == "start" and arten[-1] == "fertig" and arten.count("stueck") == 3
    assert "".join(e["t"] for e in ev if e["art"] == "stueck") == "Felchen nach Müllerin-Art."
    gid = ev[0]["gid"]; fertig = ev[-1]
    assert fertig["nr"] == 1 and fertig["modell"] == "Qwen3.5 9B" and fertig["titel"].startswith("Hast du ein einfaches Rezept")
    # das Modell bekam den allgemeinen Systemtext und die Frage
    n = dienst.engine.anfragen[-1]
    assert n[0]["role"] == "system" and "allgemeiner Assistent" in n[0]["content"] and n[-1]["content"].startswith("Hast du")
    liste = fam.get(d.basis + "/api/gespraeche", timeout=5).json()["gespraeche"]
    assert [g["id"] for g in liste] == [gid]
    g = fam.get(d.basis + f"/api/gespraeche/{gid}", timeout=5).json()
    assert [m["role"] for m in g["nachrichten"]] == ["user", "assistant"] and g["nachrichten"][1]["content"] == "Felchen nach Müllerin-Art."
    # weiterschreiben im selben Gespräch
    ev2, _ = fragen(d, fam, "Und als Beilage?", gid)
    assert ev2[0]["gid"] == gid and ev2[-1]["nr"] == 3
    assert len(dienst.engine.anfragen[-1]) == 1 + 3                       # System + Frage, Antwort, neue Frage
    # Vorlesen mit der festen Stimme: Ton vom Mac, als Zweck „vorlesen“
    r = fam.post(d.basis + "/api/vorlesen", json={"gid": gid, "nr": 1}, headers=KOPF, timeout=10)
    assert r.status_code == 200 and r.headers["Content-Type"] == "audio/wav" and r.content.startswith(b"RIFF")
    assert dienst.sprecher.texte[-1] == "Felchen nach Müllerin-Art." and dienst.sprecher.zwecke[-1] == "vorlesen"
    assert fam.post(d.basis + "/api/vorlesen", json={"gid": gid, "nr": 0}, headers=KOPF, timeout=5).status_code == 404   # Frage: nein
    # gespeichert je Zugang in eigenem Ordner
    dateien = list((einstellungen.ORDNER / "heimnetz" / "gespraeche").glob("*/*.json"))
    assert len(dateien) == 1 and dateien[0].stem == gid
    # Gespräch löschen: nur ein eigenes — ein fremdes (anderer Ordner, z. B. von früher) bleibt, auch wenn man die ID kennt
    fremd = d.ablage.speichern("ohne", {"titel": "Gast-Gespräch", "nachrichten": [{"role": "user", "content": "Hallo"}]})["id"]
    assert fam.post(d.basis + f"/api/gespraeche/{fremd}/loeschen", headers=KOPF, timeout=5).status_code == 404
    assert d.ablage.laden("ohne", fremd)
    assert fam.post(d.basis + f"/api/gespraeche/{gid}/loeschen", timeout=5).status_code == 403          # ohne eigenen Kopf nicht
    assert fam.post(d.basis + f"/api/gespraeche/{gid}/loeschen", headers=KOPF, timeout=5).json() == {"ok": True}
    assert fam.get(d.basis + "/api/gespraeche", timeout=5).json()["gespraeche"] == []
    assert fam.post(d.basis + f"/api/gespraeche/{gid}/loeschen", headers=KOPF, timeout=5).status_code == 404     # schon weg
    assert fam.post(d.basis + "/api/gespraeche/..%2f..%2fx/loeschen", headers=KOPF, timeout=5).status_code == 404


def test_vorlesen_im_heimnetz_aus_und_stimme_aus(dienst):
    d = dienst("ohne", vorlesen=False)
    s = requests.Session()
    ev, _ = fragen(d, s, "Hallo")
    assert s.get(d.basis + "/api/stand", timeout=5).json()["vorlesen"] is False
    r = s.post(d.basis + "/api/vorlesen", json={"gid": ev[0]["gid"], "nr": 1}, headers=KOPF, timeout=5)
    assert r.status_code == 403 and r.json()["fehler"] == "Vorlesen ist im Heimnetz ausgeschaltet." and not dienst.sprecher.texte
    # Vorlesen an, aber „Stimme geladen halten“ aus → die Meldung der Stimme, wie sie ist (nichts wird geladen)
    from kai_ki.sprecher_wahl import AUS_TEXT
    from kai_ki.umgebung import SprecherFehler

    class StimmeAus:
        def sprechen(self, *a, **k):
            raise SprecherFehler(AUS_TEXT)
    d.cfg["heimnetz"]["vorlesen"] = True; dienst.sprecher = StimmeAus()
    r = s.post(d.basis + "/api/vorlesen", json={"gid": ev[0]["gid"], "nr": 1}, headers=KOPF, timeout=5)
    assert r.status_code == 503 and r.json()["fehler"] == "Die Stimme ist ausgeschaltet (Einstellungen → Allgemein)."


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
    d = dienst()
    r = requests.get(d.basis + "/", timeout=5)
    assert r.status_code == 200 and r.headers["Content-Type"].startswith("text/html")
    csp = r.headers["Content-Security-Policy"]
    nonce = csp.split("'nonce-")[1].split("'")[0]
    assert f'<script nonce="{nonce}">' in r.text and "default-src 'none'" in csp and "frame-ancestors 'none'" in csp
    assert r.headers["X-Frame-Options"] == "DENY" and "Anmelden" in r.text and "Vorlesen" in r.text
    # 0.1.35: „Benutzer“ statt „Zugang“, Gespräch löschen mit Rückfrage IN der Seite (kein Browser-Dialog), Vorlesen nur wenn erlaubt
    assert ">Benutzer<" in r.text and "loeschen-frage" in r.text and "confirm(" not in r.text and "stand.vorlesen" in r.text
    assert "Jan" not in r.text and "Chef" not in r.text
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


def test_anschluss_belegt(dienst, ordner):
    with socket.socket() as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 0)
        s.bind(("0.0.0.0", 0)); s.listen(1)
        port = s.getsockname()[1]
        d = HeimnetzDienst({"heimnetz": {"an": True, "port": port}}, ram_gb=16)
        assert not d.starten() and "belegt" in d.fehler and not d.laeuft()


@pytest.mark.skipif(not shutil.which("openssl"), reason="openssl fehlt")
def test_https_mit_eigenem_zertifikat(dienst):
    d = dienst(https=True)
    d.zugaenge.benutzer_setzen("Chef", "geheim123")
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


# ---------- 0.1.37 (Peter 2026-12-07): Vorlesen Satz für Satz, Chats mit ⋯ (Umbenennen, Löschen), Chats suchen ----------
def test_vorlesen_satz_fuer_satz_und_aktivitaet(dienst):
    from kai_ki.aktivitaet import Protokoll
    from kai_ki.vorlesen import vorlese_stuecke
    d = dienst("ohne")
    d.protokoll = Protokoll()
    lang = "Felchen gibt es im Bodensee. " + "Man brät sie in Butter, mit Mandeln und etwas Zitrone, bis sie goldbraun sind. " * 6
    g = d.ablage.speichern("ohne", {"titel": "Felchen", "nachrichten": [{"role": "user", "content": "Rezept?"},
                                                                     {"role": "assistant", "content": lang}]})
    s = requests.Session()
    erwartet = vorlese_stuecke(lang)
    assert len(erwartet) >= 3 and erwartet[0] == "Felchen gibt es im Bodensee."
    teile = []
    for i in range(len(erwartet)):
        r = s.post(d.basis + "/api/vorlesen", json={"gid": g["id"], "nr": 1, "teil": i}, headers=KOPF, timeout=10)
        assert r.status_code == 200 and r.headers["X-Teile"] == str(len(erwartet)) and r.headers["X-Teil"] == str(i)
        teile.append(dienst.sprecher.texte[-1])
    assert teile == erwartet and set(dienst.sprecher.zwecke) == {"vorlesen"}             # Stück für Stück, gleiche Regel wie KAI
    assert s.post(d.basis + "/api/vorlesen", json={"gid": g["id"], "nr": 1, "teil": len(erwartet)}, headers=KOPF, timeout=5).status_code == 404
    e = d.protokoll.erledigt[0]                                                          # Aktivität: erster Ton und Gesamtdauer
    assert e["art"] == "vorlesen_mac" and e["ok"] and e["stuecke"] == len(erwartet) and e["erster_ton_s"] is not None
    # neu begonnen, bevor der vorige zu Ende war → der vorige gilt als gestoppt
    s.post(d.basis + "/api/vorlesen", json={"gid": g["id"], "nr": 1, "teil": 0}, headers=KOPF, timeout=10)
    s.post(d.basis + "/api/vorlesen", json={"gid": g["id"], "nr": 1, "teil": 0}, headers=KOPF, timeout=10)
    assert d.protokoll.erledigt[0]["gestoppt"] is True


def test_chats_umbenennen_und_suchen(dienst):
    d = dienst()
    d.zugaenge.benutzer_setzen("Familie", "geheim123")
    fam, _ = anmelden(d, "Familie", "geheim123")
    ev, _ = fragen(d, fam, "Hast du ein Rezept für Felchen?")
    gid = ev[0]["gid"]
    ev2, _ = fragen(d, fam, "Wie warm ist der See?")
    r = fam.post(d.basis + f"/api/gespraeche/{gid}/umbenennen", json={"titel": "  Felchen   am Abend "}, headers=KOPF, timeout=5)
    assert r.json() == {"ok": True, "titel": "Felchen am Abend"}
    assert d.ablage.laden(d.zugaenge.pruefen("Familie", "geheim123"), gid)["titel"] == "Felchen am Abend"
    assert fam.post(d.basis + f"/api/gespraeche/{gid}/umbenennen", json={"titel": " "}, headers=KOPF, timeout=5).status_code == 400
    assert fam.post(d.basis + f"/api/gespraeche/{gid}/umbenennen", json={"titel": "x"}, timeout=5).status_code == 403   # ohne eigenen Kopf
    fremd = d.ablage.speichern("ohne", {"titel": "Gast", "nachrichten": []})["id"]
    assert fam.post(d.basis + f"/api/gespraeche/{fremd}/umbenennen", json={"titel": "x"}, headers=KOPF, timeout=5).status_code == 404
    # Chats suchen: Titel oder Text, jedes Wort (wie in der App)
    titel = lambda q: [g["titel"] for g in fam.get(d.basis + "/api/gespraeche", params={"q": q}, timeout=5).json()["gespraeche"]]  # noqa: E731
    assert titel("abend") == ["Felchen am Abend"] and titel("ABEND felchen") == ["Felchen am Abend"]
    assert len(titel("müllerin")) == 2                                                    # im Text beider Antworten
    assert len(titel("")) == 2 and titel("gibtesnicht") == []


def test_seite_chats_mit_mehr_menue(dienst):
    r = requests.get(dienst().basis + "/", timeout=5)
    t = r.text
    assert ">+ Chat<" in t and 'placeholder="Chats suchen"' in t and ">Chats<" in t and "'⋯'" in t
    assert "'Umbenennen'" in t and "'Löschen'" in t and "/umbenennen" in t
    assert "Gespräch löschen<" not in t and 'id="loeschen"' not in t                    # das ⋯ ersetzt den Knopf oben
    assert "teil: i" in t and "X-Teile" in t                                              # Satz für Satz, nächster Teil vorab
