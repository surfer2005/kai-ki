"""Chatverlauf (0.1.26, Peter 2026-12-02: „gibt es auch den Chatverlauf … ja bitte bauen“) und eigene Stimmenwahl des Chats
(„können wir die nicht unten anbieten zum Auswählen für den normalen Chat“). Reine Teile überall, das Fenster mit Qt
„offscreen“ (KAI_KI_FENSTER=1 bzw. auf dem Mac)."""
import os
import sys
import time
from datetime import datetime

import pytest

from kai_ki import einstellungen, sprecher_wahl, verlauf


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


def test_chat_stimmen_vorgabe_und_bedarf(monkeypatch, tmp_path):
    keys = [e["key"] for e in sprecher_wahl.CHAT_STIMMEN]
    assert keys[0] == "qwen3:weiblich" and len(set(keys)) == len(keys)
    # noch nichts gewählt: wie bisher (Stimmprobe bzw. Grundeinstellung), danach die eigene Wahl
    assert sprecher_wahl.chat_stimme_vorgabe({}) == "chatterbox"
    assert sprecher_wahl.chat_stimme_vorgabe({"sprecher_modell": "qwen3", "sprecher_stimme": "weiblich"}) == "qwen3:weiblich"
    assert sprecher_wahl.chat_stimme_vorgabe({"chat_stimme": "/x.wav", "sprecher_modell": "qwen3"}) == "qwen3:probe"
    assert sprecher_wahl.chat_stimme_vorgabe({"chat_stimme_wahl": "qwen3:maennlich", "sprecher_modell": "chatterbox"}) == "qwen3:maennlich"
    assert sprecher_wahl.chat_stimme("unbekannt")["key"] == "qwen3:weiblich"
    frau = sprecher_wahl.chat_stimme("qwen3:weiblich"); probe = sprecher_wahl.chat_stimme("qwen3:probe")
    assert sprecher_wahl.braucht(frau) == ["qwen-klon", "qwen-entwurf"] and sprecher_wahl.braucht(probe) == ["qwen-klon"]
    assert sprecher_wahl.braucht(sprecher_wahl.chat_stimme("chatterbox")) == ["chatterbox"]
    # die Auswahl zeigt nur Geladenes (Peter 2026-12-02); eine schon erzeugte eingebaute Stimme braucht das Entwurfsmodell nicht mehr
    from kai_ki import modelle, sprecher_qwen
    da = {"qwen-klon"}
    monkeypatch.setattr(modelle, "auf_dem_mac", lambda mid: mid in da)
    monkeypatch.setattr(sprecher_qwen, "STIMMEN", tmp_path / "stimmen")
    assert sprecher_wahl.stimme_da(probe) and not sprecher_wahl.stimme_da(frau)
    (tmp_path / "stimmen").mkdir(); (tmp_path / "stimmen" / f"eingebaut-weiblich-{sprecher_qwen.STAND}.wav").write_bytes(b"RIFF")
    assert sprecher_wahl.stimme_da(frau)
    assert sprecher_wahl.chat_stimme_name(frau) == "Frauenstimme · Qwen3-TTS"
    assert sprecher_wahl.chat_stimme_name(sprecher_wahl.chat_stimme("chatterbox")) == "Chatterbox-Stimme"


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
        self.aufrufe = []

    def sprechen(self, text, sprache="de", lebhaft=None, tempo=None, stimme=None, fortschritt=lambda t: None, modell=None, eingebaut=None):
        self.aufrufe.append({"text": text, "stimme": stimme, "modell": modell, "eingebaut": eingebaut})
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
def test_chatfenster_verlauf_und_stimme(ordner, monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    import kai_ki.chatfenster as cf
    from kai_ki.chatfenster import MARKIERUNG, ChatFenster
    monkeypatch.setattr(cf, "stimme_da", lambda e: True)
    eng, sp = EngineAttrappe(), SprecherAttrappe()
    cfg = einstellungen.laden(); gespeichert = []
    c = ChatFenster(lambda: eng, lambda: None, lambda: sp, cfg, lambda x: gespeichert.append(dict(x)))
    try:
        assert c.markierung.text() == MARKIERUNG and "ohne KAI-Daten" in MARKIERUNG
        assert not c.kai_knopf.isVisibleTo(c)                 # ohne gekoppelte KAI kein Knopf
        assert c.liste.leer.text().startswith("Noch keine Gespräche")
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
        assert c.gid is None and c.titel.text() == "Neues Gespräch" and not c.liste.liste.selectedItems()
        c.liste.oeffnen.emit(alt); app.processEvents()
        assert c.gid == alt and len(c.nachrichten) == 4 and "sieben Minuten" in c.anzeige.toPlainText()
        # umbenennen und löschen über die Liste (Rückfrage ersetzt)
        c.liste.titel_fragen = lambda t: ("Frühstück", True); c.liste.umbenennen(alt)
        assert c.titel.text() == "Frühstück" and verlauf.laden(alt)["titel"] == "Frühstück"
        c.liste.fragen = lambda *_: False; c.liste.loeschen(alt); assert verlauf.laden(alt)
        c.liste.fragen = lambda *_: True; c.liste.loeschen(alt)
        assert verlauf.laden(alt) is None and c.gid is None and c.liste.liste.count() == 0
        # Stimme unten: eigene Wahl des Chats, geht so an den Sprecher
        c.auswahlen_fuellen(); i = c.stimme_wahl.findData("qwen3:weiblich"); c.stimme_wahl.setCurrentIndex(i); c.stimme_wahl.activated.emit(i)
        assert cfg["chat_stimme_wahl"] == "qwen3:weiblich" and not c.probe_knopf.isVisibleTo(c)
        assert "sprecher_modell" not in cfg                     # Grundeinstellung für KAI bleibt unberührt
        c.vorlesen("Hallo"); assert warten(app, lambda: sp.aufrufe)
        assert sp.aufrufe[-1]["modell"] == "qwen3" and sp.aufrufe[-1]["eingebaut"] == "weiblich" and sp.aufrufe[-1]["stimme"] is None
        assert warten(app, lambda: c.vorlesen_knopf.isEnabled())
        # eigene Stimmprobe: ohne Datei kein Vorlesen, mit Datei geht sie mit
        monkeypatch.setattr("kai_ki.chatfenster.QFileDialog.getOpenFileName", lambda *a, **k: ("", ""))
        k = c.stimme_wahl.findData("chatterbox:probe"); c.stimme_wahl.setCurrentIndex(k); c.stimme_wahl.activated.emit(k)
        assert c.probe_knopf.isVisibleTo(c) and c.probe_knopf.text() == "Stimmprobe wählen …"
        n = len(sp.aufrufe); c.vorlesen("Hallo"); app.processEvents()
        assert len(sp.aufrufe) == n and "erst eine Datei" in c.hinweis.text()
        probe = ordner / "probe.wav"; probe.write_bytes(b"RIFFprobe"); cfg["chat_stimme"] = str(probe); c.probe_beschriften()
        assert c.probe_knopf.text() == "probe.wav"
        c.vorlesen("Hallo"); assert warten(app, lambda: len(sp.aufrufe) == n + 1)
        assert sp.aufrufe[-1]["modell"] == "chatterbox" and sp.aufrufe[-1]["stimme"]["mime"] == "audio/wav"
        # mit gekoppelter KAI: Knopf sichtbar, öffnet den KI-Chat
        cfg["verbindungen"] = [{"kai_url": "https://kai-bsb.de/test/", "token": "t", "name": "Mac"}]
        c.symbole_auffrischen(); assert c.kai_knopf.isVisibleTo(c)
        offen = []
        monkeypatch.setattr("kai_ki.chatfenster.QDesktopServices.openUrl", lambda u: offen.append(u.toString()))
        c.kai_oeffnen(); assert offen == ["https://kai-bsb.de/test/#ki_chat"]
    finally:
        c.deleteLater(); app.processEvents()
