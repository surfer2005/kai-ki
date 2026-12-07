"""Chatverlauf (0.1.26, Peter 2026-12-02: „gibt es auch den Chatverlauf … ja bitte bauen“) und — ab 0.1.34 — „Vorlesen“ unter
jeder Antwort mit der festen Stimme (Peter 2026-12-05, Klick-Dummy „Chat & Vorlesen“: keine Stimmenwahl und kein „Jede Antwort
vorlesen“ mehr unten). Reine Teile überall, das Fenster mit Qt „offscreen“ (KAI_KI_FENSTER=1 bzw. auf dem Mac)."""
import os
import sys
import time
from datetime import datetime

import pytest

from kai_ki import einstellungen, verlauf


@pytest.fixture()
def ordner(tmp_path, monkeypatch):
    monkeypatch.setattr(einstellungen, "ORDNER", tmp_path)
    monkeypatch.setattr(einstellungen, "DATEI", tmp_path / "einstellungen.json")
    return tmp_path


def test_speichern_laden_liste_suchen(ordner):
    g = verlauf.speichern({"nachrichten": [{"role": "user", "content": "Wie lange kocht ein Ei?", "anhang": "ei.png",
                                            "seiten": [{"data": "GROSS", "mime": "image/png"}]},
                                           {"role": "assistant", "content": "Etwa sieben Minuten."},
                                           {"role": "system", "content": "nie speichern"}]})
    assert g["titel"] == "Wie lange kocht ein Ei?"
    roh = (ordner / "gespraeche" / f"{g['id']}.json").read_text("utf-8")
    assert "GROSS" not in roh and "nie speichern" not in roh and "ei.png" in roh     # Anhang nur mit Namen
    time.sleep(1.1)
    h = verlauf.speichern({"titel": "Urlaub planen", "nachrichten": [{"role": "user", "content": "Wohin im Mai?"}]})
    assert [e["id"] for e in verlauf.liste()] == [h["id"], g["id"]]              # zuletzt geändertes oben
    assert [e["id"] for e in verlauf.suchen("sieben EI")] == [g["id"]]            # Text + Titel, jedes Wort, egal wie geschrieben
    assert [e["id"] for e in verlauf.suchen("urlaub")] == [h["id"]]
    assert verlauf.suchen("") == verlauf.liste()
    assert verlauf.umbenennen(g["id"], "  Eier kochen ")["titel"] == "Eier kochen"
    verlauf.loeschen(g["id"])
    assert verlauf.laden(g["id"]) is None and [e["id"] for e in verlauf.liste()] == [h["id"]]
    assert verlauf.laden("../einstellungen") is None          # nur eigene Dateien im Ordner „gespraeche“
    with pytest.raises(ValueError):
        verlauf.loeschen("../einstellungen")


def test_titel():
    assert verlauf.titel_vorlaeufig("") == "Neues Gespräch"
    lang = "Bitte erkläre mir ganz genau, wie ich in Excel eine Pivot-Tabelle aus mehreren Blättern zusammenbaue"
    t = verlauf.titel_vorlaeufig(lang)
    assert len(t) <= verlauf.TITEL_LAENGE and t.endswith("…") and " " not in t[-2:]
    assert verlauf.titel_saeubern('Titel: „Pivot-Tabelle in Excel“.\nweitere Zeile') == "Pivot-Tabelle in Excel"
    assert verlauf.titel_saeubern("**Eier kochen**") == "Eier kochen"


def test_zeit_kurz():
    h = datetime(2026, 12, 2, 18, 0)
    assert verlauf.zeit_kurz("2026-12-02T09:05:00", h) == "09:05"
    assert verlauf.zeit_kurz("2026-12-01T09:05:00", h) == "gestern"
    assert verlauf.zeit_kurz("2026-11-28T09:05:00", h) == "28.11."
    assert verlauf.zeit_kurz("2025-11-28T09:05:00", h) == "28.11.2025"
    assert verlauf.zeit_kurz("quatsch", h) == ""


# ---------- Fenster ----------
fenster_nur = pytest.mark.skipif(sys.platform != "darwin" and not os.environ.get("KAI_KI_FENSTER"), reason="Fenster nur mit Qt prüfbar")


class EngineAttrappe:
    def __init__(self):
        self.anfragen = []

    def bereit(self):
        return True

    def chat(self, n, max_tokens=1500, temperatur=0.3, beim_schreiben=lambda t: True, zaehler=None):
        self.anfragen.append(n)
        if max_tokens == 30:                                  # Titel-Anfrage
            return "„Eier richtig kochen“", 1, 1
        beim_schreiben("Etwa")
        return "Etwa sieben Minuten.", 10, 5


class SprecherAttrappe:
    def __init__(self):
        self.aufrufe = []; self.halt = None

    def sprechen(self, text, sprache="de", lebhaft=None, tempo=None, stimme=None, fortschritt=lambda t: None, modell=None, eingebaut=None,
                 zweck="vertonen", messung=None):
        self.aufrufe.append({"text": text, "stimme": stimme, "modell": modell, "eingebaut": eingebaut, "zweck": zweck})
        if self.halt is not None:                             # „spricht gerade“, bis die Prüfung es freigibt
            self.halt.wait(5)
        raise RuntimeError("nur Prüfung")                     # kein afplay im Test


def warten(app, bedingung, s=5.0):
    ende = time.time() + s
    while time.time() < ende:
        app.processEvents()
        if bedingung():
            return True
        time.sleep(0.02)
    return False


@fenster_nur
def test_chatfenster_verlauf_und_vorlesen(ordner, monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from kai_ki.chatfenster import MARKIERUNG, ChatFenster
    eng, sp = EngineAttrappe(), SprecherAttrappe()
    cfg = einstellungen.laden(); gespeichert = []
    c = ChatFenster(lambda: eng, lambda: None, lambda: sp, cfg, lambda x: gespeichert.append(dict(x)))
    try:
        assert c.markierung.text() == MARKIERUNG and "ohne KAI-Daten" in MARKIERUNG
        assert not c.kai_knopf.isVisibleTo(c)                 # ohne gekoppelte KAI kein Knopf
        assert c.liste.leer.text().startswith("Noch keine Chats")
        # Frage → gespeichert, Antwort → gespeichert, Titel von der KI
        c.eingabe.setPlainText("Wie lange kocht ein Ei?"); c.senden()
        assert warten(app, lambda: not c.laeuft)
        assert warten(app, lambda: c.titel.text() == "Eier richtig kochen")
        g = verlauf.laden(c.gid)
        assert [m["role"] for m in g["nachrichten"]] == ["user", "assistant"] and g["titel"] == "Eier richtig kochen"
        assert c.liste.liste.count() == 1 and c.liste.liste.item(0).text() == "Eier richtig kochen"
        assert c.liste.liste.item(0).isSelected()
        # zweite Frage: kein zweiter Titel, Verlauf wächst
        c.eingabe.setPlainText("Und hart?"); c.senden(); assert warten(app, lambda: not c.laeuft)
        assert sum(1 for n in eng.anfragen if len(n) == 1) == 1
        assert len(verlauf.laden(c.gid)["nachrichten"]) == 4
        # Neues Gespräch, dann das alte wieder öffnen und weiterschreiben
        alt = c.gid; c.neu()
        assert c.gid is None and c.titel.text() == "Neuer Chat" and not c.liste.liste.selectedItems()
        c.liste.oeffnen.emit(alt); app.processEvents()
        assert c.gid == alt and len(c.nachrichten) == 4 and "sieben Minuten" in c.anzeige.toPlainText()
        # umbenennen und löschen über die Liste (Rückfrage ersetzt)
        c.liste.titel_fragen = lambda t: ("Frühstück", True); c.liste.umbenennen(alt)
        assert c.titel.text() == "Frühstück" and verlauf.laden(alt)["titel"] == "Frühstück"
        c.liste.fragen = lambda *_: False; c.liste.loeschen(alt); assert verlauf.laden(alt)
        c.liste.fragen = lambda *_: True; c.liste.loeschen(alt)
        assert verlauf.laden(alt) is None and c.gid is None and c.liste.liste.count() == 0
        # Vorlesen unter JEDER Antwort (0.1.34): keine Leiste unten mehr, feste Stimme (keine Vorgaben an den Sprecher)
        for name in ("stimme_wahl", "auto_vorlesen", "probe_knopf", "vorlesen_knopf"):
            assert not hasattr(c, name), name
        c.eingabe.setPlainText("Wie lange kocht ein Ei?"); c.senden(); assert warten(app, lambda: not c.laeuft)
        c.eingabe.setPlainText("Und hart?"); c.senden(); assert warten(app, lambda: not c.laeuft)
        html = c.anzeige.toHtml()
        assert "vorlesen:1" in html and "vorlesen:3" in html and c.anzeige.toPlainText().count("Vorlesen") == 2
        assert "Etwa sieben Minuten." in c.anzeige.toPlainText()
        from PySide6.QtCore import QUrl
        import threading
        # 0.1.35: „Stimme geladen halten“ aus (Vorgabe) → sofort die Meldung, der Sprecher wird nicht gefragt
        c.verweis_geklickt(QUrl("vorlesen:1")); app.processEvents()
        assert c.hinweis.text() == "Die Stimme ist ausgeschaltet (Einstellungen → Allgemein)." and not sp.aufrufe and c.spricht is None
        cfg["vorlesen_vorladen"] = True
        sp.halt = threading.Event()
        c.verweis_geklickt(QUrl("vorlesen:1")); assert warten(app, lambda: sp.aufrufe)
        assert sp.aufrufe[-1] == {"text": "Etwa sieben Minuten.", "stimme": None, "modell": None, "eingebaut": None, "zweck": "vorlesen"}
        assert c.spricht == 1 and "wird gesprochen …" in c.anzeige.toPlainText()          # nur diese Antwort
        assert c.anzeige.toPlainText().count("Vorlesen") == 1
        c.verweis_geklickt(QUrl("vorlesen:1"))                                            # noch einmal = anhalten
        assert c.spricht is None and "wird gesprochen" not in c.anzeige.toPlainText()
        sp.halt.set(); app.processEvents(); time.sleep(0.1); app.processEvents()
        assert "fehlgeschlagen" not in c.hinweis.text()                                  # angehaltener Lauf meldet nichts mehr
        sp.halt = None
        c.verweis_geklickt(QUrl("vorlesen:3")); assert warten(app, lambda: "fehlgeschlagen" in c.hinweis.text())
        assert c.spricht is None and len(sp.aufrufe) == 2
        c.verweis_geklickt(QUrl("vorlesen:0")); app.processEvents()                       # eine Frage wird nicht vorgelesen
        assert len(sp.aufrufe) == 2
        # Einstellungen → Chat → Vorlesen aus: kein „Vorlesen“ unter den Antworten, Klick wirkt nicht; Mikrofon aus: kein Knopf
        cfg["chat_vorlesen"] = False; cfg["chat_mikro"] = False; c.einstellungen_neu(); app.processEvents()
        assert "Vorlesen" not in c.anzeige.toPlainText() and c.mikro.isHidden()
        c.verweis_geklickt(QUrl("vorlesen:1")); app.processEvents()
        assert len(sp.aufrufe) == 2
        cfg["chat_vorlesen"] = True; cfg["chat_mikro"] = True; c.einstellungen_neu(); app.processEvents()
        assert c.anzeige.toPlainText().count("Vorlesen") == 2 and not c.mikro.isHidden()
        # mit gekoppelter KAI: Knopf sichtbar, öffnet den KI-Chat
        cfg["verbindungen"] = [{"kai_url": "https://kai-bsb.de/test/", "token": "t", "name": "Mac"}]
        c.symbole_auffrischen(); assert c.kai_knopf.isVisibleTo(c)
        offen = []
        monkeypatch.setattr("kai_ki.chatfenster.QDesktopServices.openUrl", lambda u: offen.append(u.toString()))
        c.kai_oeffnen(); assert offen == ["https://kai-bsb.de/test/#ki_chat"]
    finally:
        c.deleteLater(); app.processEvents()
