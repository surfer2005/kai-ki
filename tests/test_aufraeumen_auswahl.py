"""Reiter „Aufräumen“ ab 0.1.21 — „Was aufräumen?“ im Startordner, vorhandene Ablage, frühere Läufe, Suche/Filter und
Kopf-Häkchen. Beispiel wie bei Peter: Dokumente mit „unaufgeräumt 1–4“, zuerst 1 und 2 angehakt, 3 und 4 erst später."""
import hashlib
import json
import os
from pathlib import Path

from kai_ki import aufraeumen as af

U1, U2, U3, U4 = "unaufgeräumt 1", "unaufgeräumt 2", "unaufgeräumt 3", "unaufgeräumt 4"


def _datei(p: Path, inhalt: str = "x", zeit: float | None = None) -> Path:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(inhalt)
    if zeit is not None:
        os.utime(p, (zeit, zeit))
    return p


def _bestand(wurzel: Path) -> dict:
    return {p.relative_to(wurzel).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in wurzel.rglob("*") if p.is_file()}


def _dokumente(tmp_path: Path) -> Path:
    d = tmp_path / "Dokumente"
    _datei(d / "Rechnungen" / "2026" / "2026-09 Telekom Rechnung.pdf", "Telekom September", 1_790_000_000)
    _datei(d / "Rechnungen" / "2026" / "2026-08 Vodafone Rechnung.pdf", "Vodafone August", 1_780_000_000)
    _datei(d / "Versicherungen" / "Allianz Boot Police.pdf", "Versicherungsschein Allianz Boot")
    _datei(d / "Boot" / "Liegeplatz Vertrag.pdf", "Liegeplatz")
    _datei(d / "lose Notiz.txt", "lose im Startordner")
    _datei(d / U1 / "scan1.txt", "Telekom Deutschland GmbH Rechnung Oktober 2026")
    _datei(d / U1 / "scan2.txt", "Versicherungsschein Allianz Boot")                 # gleich wie in der Ablage
    _datei(d / U1 / "Unter" / "zettel.txt", "Einkaufszettel")
    _datei(d / U2 / "foto.txt", "Urlaubsfoto Lindau")
    _datei(d / U3 / "alt.txt", "noch nicht dran")
    _datei(d / U4 / "alt4.txt", "auch noch nicht dran")
    return d


class KI:
    """Gespielte KI: antwortet nach dem Dateinamen, merkt sich jede Frage."""

    def __init__(self, antworten=None):
        self.fragen = []
        self.antworten = {"scan1.txt": ("rechnungen/2026", "2026-10 Telekom Rechnung"), "zettel.txt": (U3 + "/Zettel", "Zettel"),
                          "foto.txt": ("Fotos", "Lindau Urlaub"), "alt.txt": ("Fotos", "Altes Foto"), **(antworten or {})}

    def __call__(self, system, text):
        self.fragen.append(text)
        name = text.split("Datei: ", 1)[1].split("\n", 1)[0]
        o, n = self.antworten.get(name, (None, None))
        return json.dumps({"ordner": o, "name": n, "grund": "Test"})


def _lauf(d, ki, auswahl, **kw):
    return af.Vorschlagslauf(d, ki, auswahl=auswahl, lesen=lambda p, s, z, o: p.read_text()[:z], **kw).laufen()


# ---------------------------------------------------------------- Auswahl prüfen und merken

def test_auswahl_ordnen():
    a = af.auswahl_ordnen({"lose": 1, "ordner": [U1, U1 + "/Unter", "../x", "/abs", U2, U2],
                           "auslassen": [U3, U1 + "/Unter", "", "a/../b"]})
    assert a == {"lose": True, "ordner": [U1, U2], "auslassen": [U3]}
    assert af.auswahl_ordnen(None) == {"lose": False, "ordner": [], "auslassen": []}
    assert af.ganzer_ordner({}) and af.ganzer_ordner({"auslassen": [U3]}) and not af.ganzer_ordner({"lose": True})


def test_auswahl_je_startordner_gemerkt(tmp_path):
    d, e = tmp_path / "Dokumente", tmp_path / "Schreibtisch"
    d.mkdir(); e.mkdir()
    prot = tmp_path / "p"
    assert af.auswahl_laden(prot, d) == {"lose": False, "ordner": [], "auslassen": []}
    af.auswahl_speichern(prot, d, {"ordner": [U1, U2], "auslassen": [U3]})
    af.auswahl_speichern(prot, e, {"lose": True})
    assert af.auswahl_laden(prot, d) == {"lose": False, "ordner": [U1, U2], "auslassen": [U3]}
    assert af.auswahl_laden(prot, str(d) + "/") == af.auswahl_laden(prot, d)       # gleicher Ordner, andere Schreibweise
    assert af.auswahl_laden(prot, e)["lose"]


# ---------------------------------------------------------------- Vorschlag mit vorhandener Ablage

def test_nur_angehakte_ordner_bekommen_vorschlaege(tmp_path):
    d = _dokumente(tmp_path)
    vorher = _bestand(d)
    ki = KI()
    erg = _lauf(d, ki, {"ordner": [U1, U2]})
    e = {x["pfad"]: x for x in erg["eintraege"]}
    assert sorted(e) == [f"{U1}/Unter/zettel.txt", f"{U1}/scan1.txt", f"{U1}/scan2.txt", f"{U2}/foto.txt"]
    assert _bestand(d) == vorher                                                         # Vorschlag verändert nichts
    # die KI sieht die Ablage (mit Beispielnamen), aber nie die aufzuräumenden Ordner
    f = ki.fragen[0]
    assert "in der vorhandenen Ablage" in f and "Rechnungen/2026 — 2 Dateien, z. B.: 2026-09 Telekom Rechnung.pdf; " in f
    assert "Versicherungen" in f and U3 in f and U4 in f
    assert U1 not in f.split("Datei:")[0] and U2 not in f.split("Datei:")[0]
    # Schreibweise vorhandener Ordner übernommen
    assert e[f"{U1}/scan1.txt"]["ordner"] == "Rechnungen/2026" and e[f"{U1}/scan1.txt"]["status"] == "vorschlag"
    # Doppelt gegen die Ablage: Ordner „Doppelt“ (ohne „?“), die Zeile nennt das Original
    s2 = e[f"{U1}/scan2.txt"]
    assert s2["status"] == "doppelt" and s2["ordner"] == "Doppelt" and s2["verschieben"]
    assert s2["gleich_wie"] == "Versicherungen/Allianz Boot Police.pdf" and "liegt schon in der Ablage" in s2["grund"]
    assert len(ki.fragen) == 3                                                           # die Kopie fragt die KI nicht
    # „unaufgeräumt 3“ ist hier noch Ablage → erlaubtes Ziel; neue Ordner werden erkannt
    assert e[f"{U1}/Unter/zettel.txt"]["ordner"] == f"{U3}/Zettel"
    assert af.ordner_liste(erg["eintraege"], erg["vorhanden"]) == [("Doppelt", 1, True), ("Fotos", 1, True),
                                                                   ("Rechnungen/2026", 1, False), (f"{U3}/Zettel", 1, True)]


def test_kein_ziel_und_aufzuraeumende_nie_als_ziel(tmp_path):
    d = _dokumente(tmp_path)
    ki = KI({"foto.txt": (U1 + "/Bilder", "x")})                                    # schlägt einen aufzuräumenden Ordner vor
    erg = _lauf(d, ki, {"ordner": [U1, U2], "auslassen": [U3, U4]})
    e = {x["pfad"]: x for x in erg["eintraege"]}
    for pfad in (f"{U1}/Unter/zettel.txt", f"{U2}/foto.txt"):
        assert e[pfad]["status"] == "unklar" and not e[pfad]["verschieben"] and not e[pfad]["ordner"]
        assert "KI schlug" in e[pfad]["grund"]
    vor_datei = ki.fragen[0].split("Datei:")[0]
    assert U3 not in vor_datei and U4 not in vor_datei                                  # „Kein Ziel“: die KI sieht sie gar nicht
    assert af.ziel_gesperrt(f"{U3}/x", [U3]) and af.ziel_gesperrt(U1.upper(), [U1]) and not af.ziel_gesperrt("Fotos", [U1])


def test_lose_dateien_und_hoechstzahl(tmp_path):
    d = _dokumente(tmp_path)
    erg = _lauf(d, KI(), {"lose": True})
    assert [x["pfad"] for x in erg["eintraege"]] == ["lose Notiz.txt"] and not erg["zu_viele"]
    # Höchstzahl gilt nur für die angehakten Ordner (die Ablage zählt nicht mit)
    erg = _lauf(d, KI(), {"ordner": [U1, U2]}, max_dateien=2)
    assert len(erg["eintraege"]) == 2 and erg["zu_viele"]


def test_anderes_laufwerk_wird_ausgelassen(tmp_path, monkeypatch):
    d = _dokumente(tmp_path)
    echt = af._geraet
    monkeypatch.setattr(af, "_geraet", lambda p: 999 if str(p).endswith(U2) else echt(p))
    meldungen: list = []
    dateien, _ = af.quellen_sammeln(d, {"ordner": [U1, U2]}, meldungen=meldungen)
    assert all(x["pfad"].startswith(U1) for x in dateien) and any("anderen Laufwerk" in m and U2 in m for m in meldungen)


def test_ganzer_ordner_wie_bisher(tmp_path):
    d = _dokumente(tmp_path)
    ki = KI()
    erg = _lauf(d, ki, {})
    assert len(erg["eintraege"]) == len(_bestand(d)) and "im aufgeräumten Ordner" in ki.fragen[0]


# ---------------------------------------------------------------- Ausführen, frühere Läufe, Rückgängig je Lauf

def test_zwei_laeufe_nacheinander(tmp_path):
    d, prot = _dokumente(tmp_path), tmp_path / "protokoll"
    vorher = _bestand(d)
    auswahl = {"ordner": [U1, U2], "auslassen": [U3, U4]}
    erg = _lauf(d, KI({"zettel.txt": ("Notizen", "Einkauf")}), auswahl)
    a = af.ausfuehren(d, erg["eintraege"], prot, auswahl=auswahl)
    assert a["anzahl"] == 4 and not a["fehler"]
    # ab 0.1.34 ist „neuer Name“ vorgewählt: foto.txt heißt jetzt so, wie die KI es vorgeschlagen hat
    assert (d / "Doppelt" / "scan2.txt").exists() and (d / "Fotos" / "Lindau Urlaub.txt").exists()
    # leere Quellordner bleiben stehen und werden genannt (nie gelöscht)
    assert a["leere_ordner"] == [U1, U2] and (d / U1 / "Unter").is_dir() and (d / U2).is_dir()
    lauf1 = af.laeufe(prot)[0]
    assert lauf1["quellen"] == [U1, U2] and not lauf1["lose"]

    fr = af.fruehere_laeufe(prot, d)
    assert fr["quellen"] == [U1, U2] and "Fotos" in fr["befuellt"] and "Rechnungen/2026" in fr["befuellt"]
    namen = {o["pfad"]: o for o in af.ordner_zur_auswahl(d, "", fr)}
    assert U1 not in namen and U2 not in namen                                          # früher aufgeräumt + leer: nicht mehr angeboten
    assert namen["Fotos"]["frueher_befuellt"] and not namen["Boot"]["frueher_befuellt"] and namen[U3]["dateien"] == 1

    # zweiter Lauf: jetzt „unaufgeräumt 3“; Ordner aus dem ersten Lauf stehen vorn („bevorzugt“)
    ki = KI()
    erg2 = af.Vorschlagslauf(d, ki, auswahl={"ordner": [U3]}, frueher=fr, lesen=lambda p, s, z, o: p.read_text()).laufen()
    f = ki.fragen[0].split("Datei:")[0]
    baum = f.split("Beispielnamen der neuesten Dateien):\n", 1)[1].splitlines()
    assert baum[0] == "Aus früheren Läufen — hierhin bevorzugt einsortieren:"
    trenner = baum.index("Weitere vorhandene Ordner:")
    assert "Fotos — 1 Datei, z. B.: Lindau Urlaub.txt" in baum[1:trenner] and any(z.startswith("Boot — ") for z in baum[trenner:])
    assert U1 not in f and U2 not in f                                                   # leere frühere Quellen sind kein Ziel
    assert erg2["eintraege"][0]["ordner"] == "Fotos"
    af.ausfuehren(d, erg2["eintraege"], prot, auswahl={"ordner": [U3]})
    assert (d / "Fotos" / "Altes Foto.txt").exists() and not (d / U3 / "alt.txt").exists()

    # Rückgängig je Lauf: erst Lauf 2, dann Lauf 1
    af.rueckgaengig(prot)
    assert (d / U3 / "alt.txt").exists() and (d / "Fotos" / "Lindau Urlaub.txt").exists()
    af.rueckgaengig(prot)
    assert _bestand(d) == vorher and not (d / "Fotos").exists() and not (d / "Doppelt").exists()


def test_ausfuehren_lehnt_gesperrte_ziele_ab(tmp_path):
    d, prot = _dokumente(tmp_path), tmp_path / "protokoll"
    vorher = _bestand(d)
    eintraege = [{"pfad": f"{U1}/scan1.txt", "ordner": f"{U2}/x", "name": "", "verschieben": True, "umbenennen": False,
                  "status": "hand"},
                 {"pfad": f"{U1}/zettel.txt", "ordner": U4, "name": "", "verschieben": True, "umbenennen": False, "status": "hand"}]
    erg = af.ausfuehren(d, eintraege, prot, auswahl={"ordner": [U1, U2], "auslassen": [U4]})
    assert erg["anzahl"] == 0 and len(erg["fehler"]) == 2 and _bestand(d) == vorher and not list(prot.glob("lauf-*.json"))


def test_alter_vorschlag_aus_0_1_20_laedt(tmp_path):
    d, prot = _dokumente(tmp_path), tmp_path / "protokoll"
    prot.mkdir()
    (prot / "vorschlag.json").write_text(json.dumps({
        "wurzel": str(d), "datum": "2026-11-22T10:00:00", "einstellung": {"seiten": 2},
        "eintraege": [{"pfad": "lose Notiz.txt", "ordner": "Doppelt?", "name": "", "verschieben": True, "umbenennen": False,
                       "status": "doppelt", "grund": "gleicher Inhalt"}]}))
    v = af.vorschlag_laden(prot)
    assert af.auswahl_ordnen(v["einstellung"].get("auswahl")) == {"lose": False, "ordner": [], "auslassen": []}
    assert af.aktion(v["eintraege"][0]) == ("lose Notiz.txt", "Doppelt?/lose Notiz.txt")


# ---------------------------------------------------------------- Suche, Schnellfilter, Kopf-Häkchen

def _liste():
    return [
        {"pfad": f"{U1}/scan1.txt", "ordner": "Rechnungen/2026", "name": "2026-10 Telekom", "status": "vorschlag",
         "verschieben": True, "umbenennen": False, "grund": "Telekom-Rechnung"},
        {"pfad": f"{U1}/scan2.txt", "ordner": "Doppelt", "name": "", "status": "doppelt", "verschieben": True, "umbenennen": False,
         "grund": "gleicher Inhalt", "gleich_wie": "Versicherungen/Allianz Boot Police.pdf"},
        {"pfad": f"{U2}/foto.txt", "ordner": "Fotos", "name": "Lindau Urlaub", "status": "vorschlag", "verschieben": True,
         "umbenennen": True, "grund": "Urlaub"},
        {"pfad": f"{U1}/zettel.txt", "ordner": "", "name": "", "status": "unklar", "verschieben": False, "umbenennen": False,
         "grund": "unsicher"},
        {"pfad": "Boot/Vertrag.pdf", "ordner": "Boot", "name": "", "status": "bleibt", "verschieben": False, "umbenennen": False,
         "grund": ""},
        {"pfad": f"{U2}/kopie.txt", "ordner": "Doppelt", "name": "", "status": "doppelt", "verschieben": True, "umbenennen": False,
         "grund": "gleicher Inhalt", "gleich_wie": f"{U2}/foto.txt"},
    ]


def test_suche_und_schnellfilter():
    e, vorh = _liste(), ["Rechnungen", "Rechnungen/2026", "Boot"]
    assert af.sichtbare(e, "", "alle", vorh) == [0, 1, 2, 3, 4, 5]
    assert af.sichtbare(e, "", "doppelt", vorh) == [1, 5]
    assert af.sichtbare(e, "", "unklar", vorh) == [3]
    assert af.sichtbare(e, "", "bleibt", vorh) == [4]
    assert af.sichtbare(e, "", "neu", vorh) == [1, 2, 5]                                # Doppelt und Fotos gibt es noch nicht
    assert af.sichtbare(e, "telekom") == [0]                                             # neuer Name
    assert af.sichtbare(e, "allianz") == [1]                                             # wo die gleiche Datei liegt
    assert af.sichtbare(e, "unaufgeräumt 2") == [2, 5]                                   # bisheriger Ordner, nicht „…1/scan2“
    assert af.sichtbare(e, "  RECHNUNGEN/2026 ") == [0] and af.sichtbare(e, "URLAUB") == [2]
    assert af.sichtbare(e, "unaufgera\u0308umt 2") == [2, 5]                            # Umlaut zerlegt (ältere Mac-Dateinamen)
    assert af.filter_zaehlen(e, "", vorh) == {"alle": 6, "doppelt": 2, "unklar": 1, "neu": 3, "bleibt": 1}
    assert af.filter_zaehlen(e, "unaufgeräumt 2", vorh) == {"alle": 2, "doppelt": 1, "unklar": 0, "neu": 2, "bleibt": 0}


def test_kopf_haekchen_wirken_nur_auf_sichtbare_zeilen():
    e = _liste()
    alle = af.sichtbare(e)
    assert af.kopf_zustand(e, alle, "verschieben") == "alle"                            # unklar/bleibt zählen nicht mit
    assert af.kopf_zustand(e, alle, "umbenennen") == "teils"
    # Peters Fall: Filter „Doppelt“ → Kopf „Verschieben“ aus → keine Kopie wird angefasst, alles andere bleibt
    doppelt = af.sichtbare(e, "", "doppelt")
    assert af.alle_setzen(e, doppelt, "verschieben", False) == 2
    assert [x["verschieben"] for x in e] == [True, False, True, False, False, False]
    assert af.kopf_zustand(e, doppelt, "verschieben") == "keine" and af.kopf_zustand(e, alle, "verschieben") == "teils"
    # wieder an: unklar (ohne Ordner) und „liegt schon richtig“ bleiben aus
    assert af.alle_setzen(e, alle, "verschieben", True) == 2
    assert [x["verschieben"] for x in e] == [True, True, True, False, False, True]
    # Umbenennen setzen geht nur, wo ein Name vorgeschlagen ist
    af.alle_setzen(e, alle, "umbenennen", True)
    assert [x["umbenennen"] for x in e] == [True, False, True, False, False, False]
    assert af.kopf_zustand(e, af.sichtbare(e, "", "unklar"), "verschieben") == "leer"
    assert af.kopf_zustand(e, [], "umbenennen") == "leer"


# ---------------------------------------------------------------- ab 0.1.34: Kacheln, Gruppen nach Ziel, Häkchen „ausführen“

def test_kacheln_zaehlen_und_filtern():
    e = _liste()
    vorhanden = ["Rechnungen", "Rechnungen/2026", "Boot", "Doppelt"]
    z = af.kacheln_zaehlen(e, vorhanden)
    assert z == {"alle": 6, "einsortieren": 2, "namen": 2, "doppelt": 2, "unklar": 1, "neue_ordner": 1}   # neu: nur „Fotos“
    assert [i for i, x in enumerate(e) if af.kachel_passt(x, "unklar")] == [3]
    assert [i for i, x in enumerate(e) if af.kachel_passt(x, "neue_ordner", vorhanden)] == [2]
    assert [i for i, x in enumerate(e) if af.kachel_passt(x, "namen")] == [0, 2]


def test_gruppen_nach_ziel_unklar_oben_doppelt_unten():
    e = _liste()
    g = af.gruppen_bilden(e, ["Rechnungen/2026", "Boot"])
    assert [(x["art"], x["titel"], x["indizes"]) for x in g] == [
        ("unklar", "\x00unklar", [3]), ("ziel", "Rechnungen/2026", [0]), ("ziel", "Fotos", [2]), ("ziel", "Boot", [4]),
        ("doppelt", "\x00doppelt", [1, 5])]
    assert [x["neu"] for x in g] == [False, False, True, False, False]
    assert [x["art"] for x in af.gruppen_bilden(e, kachel="doppelt")] == ["doppelt"]
    assert af.gruppen_bilden(e, kachel="einsortieren")[0]["indizes"] == [0]


def test_haekchen_ausfuehren_aus_heisst_gar_nichts():
    e = _liste()
    tel, doppelt, foto, zettel, boot = e[0], e[1], e[2], e[3], e[4]
    af.zeile_setzen(foto, False)                    # aus: weder verschieben noch umbenennen (sonst würde an Ort und Stelle umbenannt)
    assert not foto["verschieben"] and not foto["umbenennen"] and af.aktion(foto) is None
    af.zeile_setzen(foto, True)                     # an: verschieben und den vorgeschlagenen Namen übernehmen
    assert foto["verschieben"] and foto["umbenennen"] and af.aktion(foto) == (f"{U2}/foto.txt", "Fotos/Lindau Urlaub.txt")
    assert not af.zeile_waehlbar(zettel)            # unklar ohne Ordner: erst Ordner wählen
    af.zeile_setzen(zettel, True)
    assert not zettel["verschieben"]
    assert not af.zeile_waehlbar(boot)              # liegt schon richtig, ohne neuen Namen: nichts zu tun
    boot["name"] = "2026 Liegeplatz Vertrag"
    assert af.zeile_waehlbar(boot)
    af.zeile_setzen(boot, True)
    assert not boot["verschieben"] and boot["umbenennen"] and af.aktion(boot) == ("Boot/Vertrag.pdf", "Boot/2026 Liegeplatz Vertrag.pdf")
    assert af.auswahl_zaehlen(e) == {"gewaehlt": 5, "gesamt": 6, "namen": 2}       # Telekom: Name vorgeschlagen, Häkchen aus
    af.zeile_setzen(doppelt, False)
    assert af.auswahl_zaehlen(e)["gewaehlt"] == 4 and af.zeile_aktiv(tel)


def test_rolle_aus_gemerkter_auswahl():
    a = {"lose": True, "ordner": [U1], "auslassen": [U3, "Archiv/2024"]}
    assert af.rolle_fuer(a, U1) == ("auf", False) and af.rolle_fuer(a, f"{U1}/Unter") == ("auf", True)
    assert af.rolle_fuer(a, U3) == ("nie", False) and af.rolle_fuer(a, "Archiv/2024/Mai") == ("nie", True)
    assert af.rolle_fuer(a, "Archiv") == ("ablage", False) and af.rolle_fuer(a, "Rechnungen") == ("ablage", False)


def test_ziele_zur_wahl_ohne_gesperrte_und_doppelt():
    e = _liste()
    z = af.ziele_zur_wahl(e, ["Rechnungen", U1, "Doppelt", "Boot"], gesperrt=[U1, U2])
    assert z == ["Boot", "Fotos", "Rechnungen", "Rechnungen/2026"]


def test_lauf_zusammenfassung_fuer_verlauf(tmp_path):
    d, prot = _dokumente(tmp_path), tmp_path / "protokoll"
    auswahl = {"ordner": [U1, U2], "auslassen": [U3, U4]}
    erg = _lauf(d, KI({"zettel.txt": ("Notizen/2026", "Einkauf")}), auswahl)
    af.ausfuehren(d, erg["eintraege"], prot, auswahl=auswahl)
    z = af.lauf_zusammenfassung(af.laeufe(prot)[0])
    assert z["anzahl"] == 4 and dict(z["ziele"]) == {"Rechnungen/2026": 1, "Doppelt": 1, "Notizen/2026": 1, "Fotos": 1}
    assert sorted(z["angelegt"]) == ["Doppelt", "Fotos", "Notizen/2026"]          # nur die tiefsten neuen Ordner
    assert z["umbenannt"] == 3                                                      # scan1, zettel, foto (die Kopie nicht)
    assert af.lauf_zusammenfassung({"datei": str(tmp_path / "fehlt.json"), "anzahl": 2})["anzahl"] == 2


def test_geschaetzte_dauer_und_tempo(tmp_path):
    assert af.dauer_text(30) == "unter einer Minute"
    assert af.dauer_text(14 * 5) == "etwa 1–2 Minuten"                              # Beispiel aus dem Klick-Dummy
    assert af.dauer_text(41 * 5) == "etwa 3–5 Minuten"
    assert af.dauer_text(300 * 5) == "etwa 20–33 Minuten" and af.dauer_text(5000 * 5).endswith("Stunden")
    assert af.rest_text(38) == "noch etwa 40 s" and af.rest_text(200) == "noch etwa 3 min"
    assert af.tempo(tmp_path, "datei") == 5.0 and af.tempo(tmp_path, "datei_ohne_inhalt") == 1.0 and af.tempo(tmp_path, "mail") == 5.0
    for s in (8.0, 2.0, 4.0, 30.0, 6.0, 7.0):                                         # die letzten 5, Mittelwert (Median)
        af.tempo_merken(tmp_path, "datei", s)
    assert af.tempo(tmp_path, "datei") == 6.0 and af.tempo(tmp_path, "mail") == 5.0
    af.tempo_merken(tmp_path, "datei", 0)                                            # ungültig: nicht gemerkt
    assert af.tempo(tmp_path, "datei") == 6.0
