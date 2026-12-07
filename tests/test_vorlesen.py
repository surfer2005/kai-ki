"""0.1.37 (Peter 2026-12-07, Chef prüfte die App: „über 1 Minute, obwohl Vorladen eingestellt war“): Vorlesen Satz für Satz an allen
Stellen, Stückregel gleich wie in KAI, Überlappung (nächster Satz wird berechnet, während der vorige spielt), Anhalten verwirft den Rest,
Aufwärmen nach dem Laden, Vorladen wirkt (Start, Einschalten, Modelle geladen/entfernt), zwei Schalter Vorlesen/Vertonen und Messung
für die Aktivität. Ohne Mac/Modell prüfbar (Sprecher sind Attrappen)."""
import json
import threading
import time
from pathlib import Path

from kai_ki import sprecher_qwen, sprecher_wahl
from kai_ki.aktivitaet import Protokoll
from kai_ki.vorlesen import satzweise, vorlese_stuecke

FAELLE = json.loads((Path(__file__).parent / "vorlese_stuecke_faelle.json").read_text("utf-8"))


# ---------- Stückregel = vorleseStuecke() in KAI ----------
def test_stuecke_wie_in_kai():
    """Die Fälle in vorlese_stuecke_faelle.json hat `vorleseStuecke()` aus server/src/ki-geraet.js gerechnet (node) — Python muss
    Zeichen für Zeichen dasselbe liefern."""
    assert len(FAELLE) >= 8
    for f in FAELLE:
        assert vorlese_stuecke(f["text"]) == f["stuecke"], f["text"][:60]


def test_stuecke_beispiele_aus_dem_kai_test():
    assert vorlese_stuecke("") == []
    assert vorlese_stuecke("Nur ein Satz.") == ["Nur ein Satz."]
    text = "Heute sind zwei Meldungen offen. " + "Die Tür am Oberdeck klemmt seit Montag, die Werkstatt kümmert sich morgen darum. " * 8
    s = vorlese_stuecke(text)
    assert s[0] == "Heute sind zwei Meldungen offen."
    assert " ".join(s) == " ".join(text.split())
    assert all(len(x) <= 280 for x in s[1:])
    lang = vorlese_stuecke("Ein sehr langer erster Satz, " + "der immer weitergeht und weitergeht, " * 8 + "bis er endet.")
    assert len(lang[0]) <= 140 and lang[0].endswith(",")


# ---------- Überlappung, erster Ton, Anhalten ----------
def test_naechster_satz_wird_berechnet_waehrend_der_vorige_spielt():
    ereignisse, sperre = [], threading.Lock()

    def notiz(x):
        with sperre:
            ereignisse.append((round(time.monotonic(), 3), x))

    def erzeugen(text, messung):
        notiz(f"rechne {text}"); time.sleep(0.2); notiz(f"fertig {text}")
        if text == "A":
            messung["laden_s"] = 2.0
        return text.encode()

    def abspielen(wav):
        notiz(f"spielt {wav.decode()}"); time.sleep(0.5); notiz(f"aus {wav.decode()}")

    r = satzweise(["A", "B", "C"], erzeugen, abspielen)
    folge = [x for _t, x in ereignisse]
    assert r["ok"] and r["gesprochen"] == 3 and r["stuecke"] == 3 and r["laden_s"] == 2.0
    # B wird schon berechnet, während A spielt (nicht erst danach)
    assert folge.index("rechne B") < folge.index("aus A") and folge.index("rechne C") < folge.index("aus B")
    assert [x for x in folge if x.startswith("spielt")] == ["spielt A", "spielt B", "spielt C"]
    # erster Ton nach dem ersten Stück, nicht erst nach allen drei (3 × 0,2 s). Die Überlappung prüft die Reihenfolge oben —
    # feste Gesamtdauer-Grenzen wackeln auf den langsamen GitHub-Macs (dort zweimal knapp gerissen, 07.12.)
    assert r["erster_ton_s"] < 0.6 and r["dauer_s"] > 0


def test_anhalten_verwirft_den_rest():
    gesprochen, berechnet = [], []
    halt = threading.Event()

    def erzeugen(text, messung):
        berechnet.append(text); time.sleep(0.05); return text.encode()

    def abspielen(wav):
        gesprochen.append(wav.decode()); halt.set()          # während A spielt, wird angehalten
        time.sleep(0.05)

    r = satzweise(["A", "B", "C", "D", "E"], erzeugen, abspielen, abgebrochen=halt.is_set)
    assert gesprochen == ["A"] and r["gestoppt"] and r["gesprochen"] == 1
    assert "E" not in berechnet                               # danach wird nichts mehr berechnet


def test_fehler_im_sprecher_kommt_an():
    def erzeugen(text, messung):
        raise sprecher_wahl.SprecherFehler(sprecher_wahl.AUS_TEXT)
    r = satzweise(["A"], erzeugen, lambda w: None)
    assert not r["ok"] and r["fehler"] == sprecher_wahl.AUS_TEXT and r["gesprochen"] == 0 and r["erster_ton_s"] is None


# ---------- Vorladen wirkt, Aufwärmen, Messung ----------
class Sprecher:
    """Attrappe eines QwenSprecher mit Aufwärmen und Ladezeit."""

    def __init__(self, laden_s=0.0):
        self.lock = threading.Lock(); self.laeuft = False; self.aufgewaermt = False
        self.gestartet = 0; self.gewaermt = 0; self.texte = []; self.laden_s = laden_s

    def bereit(self):
        return self.laeuft

    def starten(self, fortschritt=lambda t: None):
        if not self.laeuft:
            time.sleep(self.laden_s); self.laeuft = True; self.gestartet += 1; self.aufgewaermt = False

    def eingebaute_stimme(self, art, sprache, fortschritt=lambda t: None):
        return "/tmp/x.wav", "Satz"

    def aufwaermen(self, sprache="de", eingebaut="maennlich", fortschritt=lambda t: None):
        if self.aufgewaermt:
            return 0.0
        self.gewaermt += 1; self.aufgewaermt = True
        return 0.01

    def sprechen(self, text, sprache="de", stimme_pfad=None, stimme_schluessel=None, eingebaut="maennlich", temperatur=None,
                 fortschritt=lambda t: None):
        with self.lock:
            self.starten(fortschritt); self.texte.append(text); self.aufgewaermt = True
            return b"RIFF", 1.0

    def stoppen(self):
        self.laeuft = False; self.aufgewaermt = False


class Uhr:
    t = 1000.0

    def __call__(self):
        return self.t


def wahl(monkeypatch, tmp_path, cfg, schnell=True, laden_s=0.0):
    monkeypatch.setattr(sprecher_wahl, "fehlt", lambda *a: [])
    stand = {"da": schnell}
    monkeypatch.setattr(sprecher_wahl, "schnell_da", lambda: stand["da"])
    monkeypatch.setattr(sprecher_qwen, "LOG", tmp_path / "log")
    gemeldet = []
    w = SprecherWahl(cfg, ram_gb=16, uhr=Uhr(), melden=gemeldet.append)
    w._qwen, w._schnell = Sprecher(laden_s), Sprecher(laden_s)
    return w, stand, gemeldet


SprecherWahl = sprecher_wahl.SprecherWahl


def warten(bedingung, s=2.0):
    ende = time.monotonic() + s
    while time.monotonic() < ende and not bedingung():
        time.sleep(0.01)
    return bedingung()


def test_vorladen_waermt_auf_und_erster_satz_wartet_nicht(monkeypatch, tmp_path):
    w, _st, gemeldet = wahl(monkeypatch, tmp_path, {"vorlesen_vorladen": True})
    assert w.vorladen()
    assert w._schnell.gestartet == 1 and w._schnell.gewaermt == 1          # nach dem Laden einmal stumm vorab gesprochen
    assert any("Stimme zum Vorlesen geladen" in m and "Aufwärmen" in m for m in gemeldet)
    m = {}
    w.sprechen("Erster Satz.", zweck="vorlesen", messung=m)
    assert m == {} and w._schnell.gestartet == 1                            # bereit: kein Laden, keine Wartezeit
    assert w.vorladen() and w._schnell.gewaermt == 1                        # zweites Vorladen tut nichts


def test_wer_waehrend_des_ladens_vorliest_wartet_und_das_steht_in_der_messung(monkeypatch, tmp_path):
    w, _st, _g = wahl(monkeypatch, tmp_path, {"vorlesen_vorladen": True}, laden_s=0.3)
    t = w.vorladen_im_hintergrund()
    assert warten(lambda: w._laedt)
    m = {}
    w.sprechen("Satz.", zweck="vorlesen", messung=m)
    t.join(2)
    assert m["laden_s"] > 0 and w._schnell.gestartet == 1                   # nicht zweimal geladen


def test_vorladen_beim_start_einschalten_und_modellwechsel(monkeypatch, tmp_path):
    """„Stimme geladen halten“ an: abgleichen() lädt (so beim App-Start, nach dem Einschalten, jede Minute); wird die schnelle Variante
    geladen, lädt sie; wird sie entfernt, lädt das große Modell und die schnelle wird beendet."""
    w, st, _g = wahl(monkeypatch, tmp_path, {"vorlesen_vorladen": False}, schnell=False)
    w.abgleichen(); time.sleep(0.05)
    assert not w._qwen.bereit()                                              # aus → nichts geladen
    w.cfg["vorlesen_vorladen"] = True
    w.abgleichen()
    assert warten(lambda: w._qwen.bereit() and w._qwen.aufgewaermt)          # eingeschaltet → großes Modell (keine schnelle da)
    st["da"] = True; w.modelle_geaendert()
    assert warten(lambda: w._schnell.bereit() and w._schnell.aufgewaermt)    # schnelle geladen → sie liest vor, vorgeladen
    st["da"] = False; w.modelle_geaendert()
    assert warten(lambda: not w._schnell.bereit())                           # entfernt → beendet; großes liest wieder vor
    assert w._qwen.bereit()


def test_neustart_der_app_laedt_wieder(monkeypatch, tmp_path):
    """Nach einem Neustart ist der Speicher leer: ein neues Exemplar mit gemerktem „an“ lädt und wärmt wieder auf."""
    cfg = {"vorlesen_vorladen": True}
    w1, _st, _g = wahl(monkeypatch, tmp_path, cfg); w1.vorladen(); w1.stoppen()
    w2, _st2, _g2 = wahl(monkeypatch, tmp_path, cfg)
    assert sprecher_wahl.halten(cfg) and w2.vorladen() and w2._schnell.bereit() and w2._schnell.gewaermt == 1


def test_vorlesen_ueberall_aus_haelt_die_stimme_nicht(monkeypatch, tmp_path):
    """„Stimme geladen halten“ an, aber Vorlesen für KAI, im Chat und im Heimnetz aus → nicht gehalten, Speicher frei."""
    cfg = {"vorlesen_vorladen": True, "kai_aufgaben": {"vorlesen": False}, "chat_vorlesen": False, "heimnetz": {"an": False}}
    assert not sprecher_wahl.vorlesen_gebraucht(cfg) and not sprecher_wahl.halten(cfg)
    w, _st, _g = wahl(monkeypatch, tmp_path, cfg)
    w._schnell.starten()
    w.abgleichen()
    assert not w._schnell.bereit()
    # irgendeines an → gehalten
    for k, v in (("chat_vorlesen", True), ("heimnetz", {"an": True, "vorlesen": True}), ("kai_aufgaben", {"vorlesen": True})):
        c = {**cfg, k: v}
        assert sprecher_wahl.vorlesen_gebraucht(c) and sprecher_wahl.halten(c), k
    assert not sprecher_wahl.vorlesen_gebraucht({**cfg, "heimnetz": {"an": True, "vorlesen": False}})


def test_vertonen_bleibt_beim_grossen_modell_mit_fester_stimme(monkeypatch, tmp_path):
    """Punkt 8: Vertonen unverändert — großes Modell (1.7B Base bf16), feste Männerstimme; das Tempo des Vorlesens ändert daran nichts."""
    w, _st, _g = wahl(monkeypatch, tmp_path, {"vorlesen_vorladen": True})
    w.vorladen()
    w.sprechen("Erklärvideo-Satz.", zweck="vertonen")
    assert w._qwen.texte == ["Erklärvideo-Satz."] and w._schnell.texte == []
    assert sprecher_qwen.MODELL_KLON == "mlx-community/Qwen3-TTS-12Hz-1.7B-Base-bf16"
    assert sprecher_wahl.FEST == {"sprecher": "qwen3", "eingebaut": "maennlich"}
    from kai_ki.sprecher_qwen import QwenSprecher
    assert QwenSprecher().modell == sprecher_qwen.MODELL_KLON


def test_dienst_satz_und_aufwaermen_unveraendert():
    """Der Dienst (DIENST) ist unverändert gültig; das Aufwärmen nutzt denselben Auftrag wie ein Satz (kein eigener Pfad im Dienst)."""
    compile(sprecher_qwen.DIENST, "dienst.py", "exec")
    assert '"entwurf"' in sprecher_qwen.DIENST and "aufwaermen" not in sprecher_qwen.DIENST
    assert sprecher_qwen.AUFWAERM_SATZ.endswith(".")


# ---------- zwei Schalter Vorlesen / Vertonen ----------
def test_zwei_schalter_und_uebernahme_des_alten():
    from kai_ki.sprecher_wahl import kai_aufgaben
    a = kai_aufgaben({})
    assert a == {"lesen": True, "chat": True, "hoeren": True, "vorlesen": True, "vertonen": True}      # neuer Mac: Vertonen an
    assert kai_aufgaben({"kai_aufgaben": {"sprechen": False}})["vorlesen"] is False                     # 0.1.35/36 „aus“ gilt weiter
    assert kai_aufgaben({"kai_aufgaben": {"sprechen": False}})["vertonen"] is False
    b = kai_aufgaben({"kai_aufgaben": {"sprechen": True, "vorlesen": False}})
    assert b["vorlesen"] is False and b["vertonen"] is True


def test_arbeiter_zweck_aus_meldet_sofort():
    from kai_ki import arbeiter as ar

    class Kai:
        def __init__(self):
            self.ergebnisse = []

        def ergebnis(self, i, **kw):
            self.ergebnisse.append((i, kw))

    class Sp:
        def __init__(self):
            self.aufrufe = []

        def sprechen(self, text, *a, **kw):
            kw.get("messung", {})["laden_s"] = 4.2; self.aufrufe.append(kw["zweck"]); return b"RIFF", 1.0

        def ablauf_endet(self):
            pass

    class H:
        def stoppen(self):
            pass
    schalter = {"aufgaben": {"lesen": True, "chat": True, "hoeren": True, "sprechen": True, "vorlesen": True, "vertonen": False},
                "stimme_an": True}
    assert ar.zwecke_an(schalter) == ("vorlesen",)
    erledigt = []
    a = ar.Arbeiter(Kai(), engine=None, sprecher=Sp(), hoerer=H(), erledigt=erledigt.append, einstellung=lambda: schalter)
    a.melden_kai = lambda *x, **k: None
    a.sprechen({"id": 1, "text": "Film", "zweck": "vertonen"})
    assert a.kai.ergebnisse[-1] == (1, {"fehler": "Vertonen ist auf diesem KI-Gerät ausgeschaltet.", "dauer_ms": 0}) and not a.sprecher.aufrufe
    a.sprechen({"id": 2, "text": "Antwort.", "zweck": "vorlesen"})
    assert a.sprecher.aufrufe == ["vorlesen"] and erledigt[-1]["zweck"] == "vorlesen" and erledigt[-1]["laden_s"] == 4.2


def test_aktivitaet_je_zweck_und_messung(tmp_path, monkeypatch):
    from kai_ki import aktivitaet, einstellungen
    from kai_ki.aktivitaetfenster import ergebnis_text
    monkeypatch.setattr(einstellungen, "ORDNER", tmp_path)
    p = Protokoll()
    p.beendet("T:1", {"von": "Test", "art": "sprechen", "ok": True, "dauer_s": 3, "zweck": "vorlesen", "laden_s": 12.5})
    p.beendet("T:2", {"von": "Test", "art": "sprechen", "ok": True, "dauer_s": 9, "zweck": "vertonen"})
    p.beendet("T:3", {"von": "Test", "art": "sprechen", "ok": True, "dauer_s": 9})                    # alt, ohne Zweck → Vertonen
    p.beendet(None, {"von": "Chat (Mac)", "art": "vorlesen_mac", "ok": True, "dauer_s": 21.4, "laden_s": 0, "erster_ton_s": 2.6,
                     "stuecke": 4})
    je = p.je_aufgabe()
    assert je["vorlesen"]["heute"] == 1 and je["vertonen"]["heute"] == 2 and je["sprechen"]["heute"] == 3
    t = ergebnis_text(p.erledigt[0])
    assert "erster Ton nach 2,6 s" in t and "4 Sätze" in t and "Laden" not in t
    assert "Laden 12,5 s" in ergebnis_text(p.erledigt[3]) and "Vorlesen" in ergebnis_text(p.erledigt[3])
    assert aktivitaet.ART_NAME["vorlesen_mac"] == "Vorlesen"


# ---------- Chat der App: Satz für Satz, Chats-Liste mit ⋯ ----------
import os  # noqa: E402
import sys  # noqa: E402

import pytest  # noqa: E402

fenster_nur = pytest.mark.skipif(sys.platform != "darwin" and not os.environ.get("KAI_KI_FENSTER"), reason="Fenster nur mit Qt prüfbar")


@pytest.fixture()
def ordner(tmp_path, monkeypatch):
    from kai_ki import einstellungen
    monkeypatch.setattr(einstellungen, "ORDNER", tmp_path)
    monkeypatch.setattr(einstellungen, "DATEI", tmp_path / "einstellungen.json")
    return tmp_path


def _qt():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def _warten(app, bedingung, s=5.0):
    ende = time.time() + s
    while time.time() < ende:
        app.processEvents()
        if bedingung():
            return True
        time.sleep(0.02)
    return False


@fenster_nur
def test_chat_der_app_liest_satz_fuer_satz(ordner, monkeypatch):
    app = _qt()
    from kai_ki import verlauf
    from kai_ki.chatfenster import ChatFenster
    antwort = "Felchen gibt es im Bodensee. " + "Man brät sie in Butter, mit Mandeln und Zitrone, bis sie goldbraun sind. " * 5

    class Sp:
        def __init__(self):
            self.texte = []

        def sprechen(self, text, sprache="de", *a, zweck="vertonen", messung=None, **k):
            time.sleep(0.05); self.texte.append((text, zweck))
            return text.encode(), 1.0

    sp, gespielt, p = Sp(), [], Protokoll()
    cfg = {"vorlesen_vorladen": True}
    c = ChatFenster(lambda: None, lambda: None, lambda: sp, cfg, lambda x: None, protokoll=p)
    monkeypatch.setattr(c, "_afplay", lambda wav, lauf: (gespielt.append(wav.decode()), time.sleep(0.05)))
    try:
        c.nachrichten = [{"role": "user", "content": "Rezept?"}, {"role": "assistant", "content": antwort}]
        c.vorlesen_nr(1)
        assert _warten(app, lambda: c.spricht is None)
        assert gespielt == vorlese_stuecke(antwort) and len(gespielt) >= 3              # Stück für Stück, Reihenfolge bleibt
        assert {z for _t, z in sp.texte} == {"vorlesen"}
        e = p.erledigt[0]
        assert e["art"] == "vorlesen_mac" and e["ok"] and e["stuecke"] == len(gespielt) and e["erster_ton_s"] < e["dauer_s"]
        # Anhalten verwirft den Rest
        gespielt.clear()
        # (wie „anhalten“: neuer Lauf-Zähler — hier aus dem Abspiel-Faden, darum ohne Oberfläche)
        monkeypatch.setattr(c, "_afplay", lambda wav, lauf: (gespielt.append(wav.decode()), setattr(c, "_vorlese_lauf", c._vorlese_lauf + 1)))
        c.vorlesen_nr(1)
        assert _warten(app, lambda: p.erledigt[0] is not e)
        assert gespielt == vorlese_stuecke(antwort)[:1] and p.erledigt[0]["gestoppt"] is True
    finally:
        c.deleteLater()
    assert verlauf  # gleiche Ablage wie die Liste


@fenster_nur
def test_chats_liste_mit_mehr_menue(ordner):
    app = _qt()
    from PySide6.QtWidgets import QLabel, QPushButton, QToolButton
    from kai_ki import verlauf
    from kai_ki.gespraechsliste import GespraechsListe
    g = verlauf.speichern({"titel": "Felchen am Abend", "nachrichten": [{"role": "user", "content": "Rezept?"}]})
    liste = GespraechsListe()
    try:
        assert any(x.text() == "Chats" for x in liste.findChildren(QLabel))
        assert liste.neu_knopf.text() == "+ Chat" and isinstance(liste.neu_knopf, QPushButton)
        assert liste.suche.placeholderText() == "Chats suchen"
        zeile = liste.liste.itemWidget(liste.liste.item(0))
        mehr = zeile.findChild(QToolButton, "chatmehr")
        assert mehr.text() == "⋯" and "Felchen am Abend" in mehr.accessibleName()
        m = liste.menue_bauen(g["id"])
        assert [a.text() for a in m.actions() if not a.isSeparator()] == ["Umbenennen", "Löschen"]
        liste.titel_fragen = lambda alt: ("Felchen gebraten", True)
        m.actions()[0].trigger(); app.processEvents()
        assert verlauf.laden(g["id"])["titel"] == "Felchen gebraten"
        gefragt = []
        liste.fragen = lambda _e, t: (gefragt.append(t), False)[1]                   # Löschen fragt nach — „Abbrechen“ lässt ihn
        liste.menue_bauen(g["id"]).actions()[-1].trigger()
        assert gefragt == ["Felchen gebraten"] and verlauf.laden(g["id"])
        liste.fragen = lambda *_: True
        liste.menue_bauen(g["id"]).actions()[-1].trigger()
        assert verlauf.laden(g["id"]) is None and liste.liste.count() == 0 and liste.leer.text().startswith("Noch keine Chats")
    finally:
        liste.deleteLater()
