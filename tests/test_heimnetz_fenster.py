"""Einstellungen in Reitern KAI · Chat · Heimnetz · Allgemein (0.1.35, Klick-Dummy „KAI KI“ Version 8): je Aufgabe ein Schalter mit
„heute · zuletzt“, Hinweis auf die Vertonung, „Alles anhalten/starten“; Chat-Einstellungen (Antwortmodell, Vorlesen, Mikrofon); Heimnetz
ohne Jan.ai mit „Benutzer mit Kennwort“ oder „Ohne Kennwort“ und Schalter Vorlesen; Allgemein mit der festen Stimme („Stimme geladen
halten“, Vorgabe aus) und den Modellen nach Zweck. Qt „offscreen“ (KAI_KI_FENSTER=1 bzw. auf dem Mac)."""
import os
import shutil
import socket
import sys

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "darwin" and not os.environ.get("KAI_KI_FENSTER"), reason="Fenster nur mit Qt prüfbar")


def freier_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


_BEHALTEN = []          # Fenster aller Tests dieses Moduls (s. Ende der Fixture)

@pytest.fixture()
def bauen(tmp_path, monkeypatch):
    monkeypatch.setenv("KAI_KI_ORDNER", str(tmp_path))
    monkeypatch.setenv("KAI_KI_HEIM", str(tmp_path))          # 0.1.38: nie die echte ~/Library/LaunchAgents
    from kai_ki import einstellungen, modelle
    monkeypatch.setattr(einstellungen, "ORDNER", tmp_path)
    monkeypatch.setattr(einstellungen, "DATEI", tmp_path / "einstellungen.json")
    monkeypatch.setattr(modelle, "auf_dem_mac", lambda mid: mid in ("llm:qwen35-9b", "chatterbox"))
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    app.setQuitOnLastWindowClosed(False)
    from kai_ki import app as kapp
    fenster = []

    def neu(ram=16, cfg=None):
        monkeypatch.setattr(kapp, "ram_gb", lambda: ram)
        if cfg:
            einstellungen.speichern(cfg)
        f = kapp.Fenster(); f.show(); app.processEvents()
        f.reiter.setCurrentIndex(f.einstellungen_index); app.processEvents()
        fenster.append(f)
        return f
    neu.app = app
    yield neu
    for f in fenster:
        f.heimnetz.stoppen(); f.tray.hide(); f.hide()
    # Fenster NICHT löschen, sondern bis zum Ende behalten: ein gelöschtes Fenster wurde erst im nächsten Test zerstört, und der
    # app-weite Ereignisfilter (KeinWischen) bekam dabei Ereignisse des halb zerstörten Fensters → Absturz (Segmentation fault)
    _BEHALTEN.extend(fenster)
    app.processEvents()


def _texte(w) -> str:
    from PySide6.QtWidgets import QAbstractButton, QLabel
    return " ".join([x.text() for x in w.findChildren(QLabel)] + [x.text() for x in w.findChildren(QAbstractButton)])


def test_einstellungen_in_vier_reitern(bauen):
    f = bauen(ram=16)
    r = f.einst_reiter
    assert [r.tabText(i) for i in range(r.count())] == ["Allgemein", "KAI", "Chat", "Heimnetz"] and r.documentMode()   # 0.1.37
    assert r.currentIndex() == 0                                         # Allgemein beim Öffnen
    # jede Einstellung genau einmal — und an ihrem Platz
    allg, kai, chat, heim = (r.widget(i) for i in range(4))
    assert f.modell.window() is f and kai.isAncestorOf(f.modell) and kai.isAncestorOf(f.alles_knopf) and kai.isAncestorOf(f.verb_gruppe)
    assert chat.isAncestorOf(f.chat.modell_wahl) and chat.isAncestorOf(f.chat_vorlesen_schalter) and chat.isAncestorOf(f.chat_mikro_schalter)
    assert heim.isAncestorOf(f.heimnetz_karte)
    assert allg.isAncestorOf(f.stimme) and allg.isAncestorOf(f.modelle_karte)
    assert allg.isAncestorOf(f.autostart)                                # 0.1.38 „Beim Anmelden starten“
    assert not f.chat.isAncestorOf(f.chat.modell_wahl)                  # nicht mehr im Chatfenster
    texte = _texte(r)
    for weg in ("KAI-Dienst", "Jan", "Chef", "Aussehen", "Stimme beim Start laden", "Chatterbox wird"):
        assert weg not in texte, weg
    # der Inhalt passt in die Seite (nichts seitlich abgeschnitten) — auch mit einem langen Rechnernamen (GitHub-Mac: 67 Zeichen)
    lang = "sjc20-cw715-805853b2-bba7-4f6e-aa35-b7264cd218c2-12C5CE9E7CF9.local"
    f.heimnetz.rechner = lang; f.heimnetz_karte.zeichnen()
    for _ in range(5):
        bauen.app.processEvents()
    assert f.heimnetz_karte.adresse_name.text() == f"http://{lang}:8080" and lang in f.heimnetz_karte.adresse_name.toolTip()
    seite = f.einstellungen_seite
    inhalt = seite.widget() if hasattr(seite, "widget") else seite
    breit = {r.tabText(i): r.widget(i).minimumSizeHint().width() for i in range(r.count())}
    assert inhalt.minimumSizeHint().width() <= seite.viewport().width() + 2, (inhalt.minimumSizeHint().width(), seite.viewport().width(), breit)


def test_reiter_kai_aufgaben_schalter(bauen, monkeypatch):
    from datetime import datetime
    f = bauen(ram=16)
    f.einst_reiter.setCurrentIndex(f.einst_index["kai"]); bauen.app.processEvents()
    # 0.1.37 (Peter 07.12.): zwei Schalter „Vorlesen“ und „Vertonen“ statt „Vorlesen / Vertonen“, Vertonen auf einem neuen Mac an
    assert list(f.aufgaben_schalter) == ["lesen", "chat", "hoeren", "vorlesen", "vertonen"]
    assert [s.accessibleName() for s in f.aufgaben_schalter.values()] == ["Lieferscheine lesen", "KI-Chat beantworten", "Mikrofon (Sprache erkennen)",
                                                                  "Vorlesen", "Vertonen"]
    assert all(s.isChecked() for s in f.aufgaben_schalter.values())
    assert "Vertonung der Erklärvideos" in f.vertonung_hinweis.text() and "KI-Chat in KAI" in f.vorlesen_hinweis.text()
    assert f.alles_knopf.text() in ("Alles starten", "Alles anhalten") and not hasattr(f, "start_knopf")
    # „heute n · zuletzt …“ aus der Aktivität (nur Aufträge aus KAI)
    jetzt = datetime.now()
    f.protokoll.beendet(None, {"von": "Test", "art": "lesen", "ok": True, "id": 1})
    f.protokoll.beendet(None, {"von": "Chat (Mac)", "art": "chat_mac", "ok": True})
    f.aufgaben_zeichnen()
    assert f.aufgaben_stand["lesen"].text() == f"heute 1 · zuletzt {jetzt:%H:%M}"
    assert f.aufgaben_stand["chat"].text() == "heute 0"
    # Stimme aus (Vorgabe) → beim Vorlesen steht es dabei, beim Vertonen nicht
    assert "Stimme ausgeschaltet" in f.aufgaben_stand["vorlesen"].text()
    assert "Stimme ausgeschaltet" not in f.aufgaben_stand["vertonen"].text()
    # Schalter aus: gemerkt, an KAI gemeldet, Text „aus · nimmt keine Aufträge an“
    gemeldet = []
    monkeypatch.setattr(f, "kai_melden", lambda: gemeldet.append(dict(f.kai_zusatz()["aufgaben"])))
    f.aufgaben_schalter["lesen"].click(); bauen.app.processEvents()
    from kai_ki import einstellungen
    assert einstellungen.laden()["kai_aufgaben"]["lesen"] is False and gemeldet[-1]["lesen"] is False
    assert f.aufgaben_stand["lesen"].text() == "aus · nimmt keine Aufträge an"
    assert f.kai_zusatz() == {"aufgaben": {"lesen": False, "chat": True, "hoeren": True, "vorlesen": True, "vertonen": True, "sprechen": True},
                              "stimme_an": False, "umschalten": False}
    # 0.1.40: „Modell aus KAI umschalten erlauben“ — Vorgabe aus, gemerkt, an KAI gemeldet
    assert not f.umschalten_schalter.isChecked()
    f.umschalten_schalter.click(); bauen.app.processEvents()
    assert einstellungen.laden()["kai_modell_umschalten"] is True and f.kai_zusatz()["umschalten"] is True and len(gemeldet) >= 2
    f.umschalten_schalter.click(); bauen.app.processEvents()
    assert f.kai_zusatz()["umschalten"] is False
    # Vorlesen und Vertonen getrennt: Vorlesen aus → KAI erfährt es, Vertonen bleibt; beide aus → auch `sprechen` aus (älteres KAI)
    monkeypatch.setattr(f, "stimme_abgleichen", lambda: None)
    f.aufgaben_schalter["vorlesen"].click(); bauen.app.processEvents()
    z = f.kai_zusatz()["aufgaben"]
    assert z["vorlesen"] is False and z["vertonen"] is True and z["sprechen"] is True and gemeldet[-1]["vorlesen"] is False
    assert einstellungen.laden()["kai_aufgaben"]["vorlesen"] is False
    f.aufgaben_schalter["vertonen"].click(); bauen.app.processEvents()
    assert f.kai_zusatz()["aufgaben"]["sprechen"] is False and f.aufgaben_stand["vertonen"].text() == "aus · nimmt keine Aufträge an"
    f.aufgaben_schalter["vorlesen"].click(); f.aufgaben_schalter["vertonen"].click(); bauen.app.processEvents()
    # Stimme an → „Vorlesen: Stimme ausgeschaltet“ verschwindet, stimme_an geht mit
    monkeypatch.setattr(f.sprecher_holen(), "vorladen_im_hintergrund", lambda *a, **k: None)
    f.stimme.schalter.click(); bauen.app.processEvents()
    assert "Stimme ausgeschaltet" not in f.aufgaben_stand["vorlesen"].text() and f.kai_zusatz()["stimme_an"] is True
    for w in (f.adresse, f.code, f.modell, f.speichern_knopf, f.alles_knopf, f.umschalten_schalter, *f.aufgaben_schalter.values()):
        assert w.height() >= w.minimumSizeHint().height(), w


def test_reiter_chat_vorlesen_und_mikrofon(bauen):
    f = bauen(ram=16)
    assert f.chat_vorlesen_schalter.isChecked() and f.chat_mikro_schalter.isChecked()
    f.chat_vorlesen_schalter.click(); f.chat_mikro_schalter.click(); bauen.app.processEvents()
    from kai_ki import einstellungen
    cfg = einstellungen.laden()
    assert cfg["chat_vorlesen"] is False and cfg["chat_mikro"] is False
    assert not f.chat.vorlesen_an() and not f.chat.mikro_an() and f.chat.mikro.isHidden()


def test_stimme_fest_und_vorgabe_aus_auch_auf_grossen_macs(bauen):
    f = bauen(ram=64)
    v = f.stimme
    assert v.title() == "Stimme zum Vorlesen"
    texte = " ".join(w.text() for w in v.findChildren(type(v.zustand)))
    assert "Männerstimme · Qwen3-TTS" in texte and "(fest" in texte
    assert not v.schalter.isChecked() and v.schalter.accessibleName() == "Stimme geladen halten"         # Vorgabe aus — auch mit 64 GB
    assert "Aus:" in v.text.text() and "Vertonen geht trotzdem" in v.text.text()
    assert "liegt nicht auf dem Mac" in v.zustand.text() and v.zustand.property("art") == "rot"       # Qwen3-TTS fehlt (hier)
    assert "15 Minuten" in v.hinweis.text() and "nach dem letzten Vertonungsauftrag" in v.hinweis.text()
    assert "Qwen3-TTS schnell (Vorlesen)" in v.hinweis.text()
    v.schalter.click(); bauen.app.processEvents()
    from kai_ki import einstellungen
    assert einstellungen.laden()["vorlesen_vorladen"] is True and "An:" in v.text.text()
    # „Benutzt von“: Qwen3-TTS vom Vorlesen, Chatterbox von niemandem
    assert f.benutzt_von("qwen-klon") == ["Vorlesen / Vertonen"] and f.benutzt_von("chatterbox") == []
    assert not hasattr(f, "sprecher_wahl") and not hasattr(f, "stimme_wahl") and not hasattr(f, "vorlesen")
    g = bauen(ram=16, cfg={"vorlesen_vorladen": True})                   # schon gemerkt (auch aus 0.1.34) → bleibt
    assert g.stimme.schalter.isChecked()


def test_modelle_nach_zweck_und_chatterbox_nur_zum_entfernen(bauen):
    f = bauen(ram=16)
    ml = f.modellliste
    texte = _texte(f.modelle_karte)
    for g in ("Antworten", "Vorlesen", "Mikrofon", "Nicht mehr benutzt", "Wofür"):
        assert g in texte, g
    assert "Qwen3-TTS Stimmentwurf" in texte and "nur einmal nötig" in texte
    assert "chatterbox" in ml.zeilen and "chatterbox" in ml.knoepfe and ml.knoepfe["chatterbox"].text().startswith("Entfernen")
    assert ml.knoepfe["chatterbox"].isEnabled()


def test_modelle_ohne_chatterbox_keine_zeile(bauen, monkeypatch):
    from kai_ki import modelle
    monkeypatch.setattr(modelle, "auf_dem_mac", lambda mid: mid == "llm:qwen35-9b")
    f = bauen(ram=16)
    assert "chatterbox" not in f.modellliste.zeilen and "Nicht mehr benutzt" not in _texte(f.modelle_karte)


def test_heimnetz_gruppe(bauen, monkeypatch):
    f = bauen(ram=16, cfg={"heimnetz": {"port": freier_port()}})
    h = f.heimnetz_karte
    app = bauen.app
    f.einst_reiter.setCurrentIndex(f.einst_index["heimnetz"]); app.processEvents()
    assert h.title() == "Chat im Heimnetz" and not h.an.isChecked() and h.stand.text() == "aus" and not f.heimnetz.laeuft()
    assert h.adresse_name.text().startswith("http://") and h.adresse_name.text().endswith(f".local:{h.e['port']}")
    assert not hasattr(h, "quelle_knoepfe") and not hasattr(h, "jan_zeile") and "Jan" not in _texte(h)
    assert "Antwortmodell des Chats" in h.antworten.text()
    assert "bis zu <b>1</b> Frage gleichzeitig" in h.gleichzeitig.text() and "16 GB" in h.gleichzeitig.text()
    # Anmeldung: „Benutzer mit Kennwort“ (Vorgabe) oder „Ohne Kennwort“ (gelbe Warnung) — sonst nichts
    assert [b.text() for b in h.anm_knoepfe.values()] == ["Benutzer mit Kennwort", "Ohne Kennwort"]
    assert h.anm_knoepfe["benutzer"].isChecked() and all(w.isVisibleTo(h) for w in h.benutzer_reihe) and not h.warnung.isVisibleTo(h)
    assert h.benutzer_text.text() == "noch kein Benutzer festgelegt" and h.benutzer_knopf.text() == "Festlegen …"

    class Dialog:
        def __init__(self, eltern, titel, mit_name, entfernen_text=""):
            from PySide6.QtWidgets import QLineEdit
            self.titel = titel
            self.name, self.kennwort = QLineEdit(""), QLineEdit("geheim123")
            _BEHALTEN.append(self)   # nie mitten im Lauf vom Speicherbereiniger löschen lassen (Qt-Objekte ohne Eltern → Absturz im Ereignisfilter)

        def exec(self):
            from PySide6.QtWidgets import QDialog
            if not self.name.text():
                self.name.setText("Familie")
            return QDialog.Accepted
    h.dialog_bauen = Dialog
    h.benutzer_knopf.click(); app.processEvents()
    b = f.heimnetz.zugaenge.benutzer()
    assert b["name"] == "Familie" and "<b>Familie</b> · Kennwort gesetzt" in h.benutzer_text.text() and h.benutzer_knopf.text() == "Ändern …"
    erste_id = b["id"]
    h.benutzer_knopf.click(); app.processEvents()                       # ändern: Name vorbelegt, gleicher Benutzer
    assert f.heimnetz.zugaenge.benutzer()["id"] == erste_id and f.heimnetz.zugaenge.benutzer()["name"] == "Familie"
    h.anm_knoepfe["ohne"].click(); app.processEvents()
    assert h.warnung.isVisibleTo(h) and not any(w.isVisibleTo(h) for w in h.benutzer_reihe) and "jeder im WLAN" in h.warnung.text()
    h.anm_knoepfe["benutzer"].click(); app.processEvents()             # Benutzer gibt es schon → kein Dialog
    assert f.cfg["heimnetz"]["anmeldung"] == "benutzer"
    # Vorlesen im Heimnetz: Vorgabe an, aus → gemerkt
    assert h.vorlesen.isChecked()
    h.vorlesen.click(); app.processEvents()
    assert f.cfg["heimnetz"]["vorlesen"] is False
    # Anbieten: Server läuft, Stand zeigt die angemeldeten Geräte
    h.an.click(); app.processEvents()
    assert f.heimnetz.laeuft() and h.stand.text() == "läuft · 0 Geräte angemeldet" and h.stand.property("art") == "gruen"
    import requests
    st = requests.get(f"http://127.0.0.1:{h.e['port']}/api/stand", timeout=5).json()
    assert st["anmeldung"] == "benutzer" and st["vorlesen"] is False
    for _ in range(10):
        app.processEvents()
    for w in (h.an, h.port, h.adresse_name, h.benutzer_knopf, h.vorlesen, *h.anm_knoepfe.values()):
        assert w.height() >= w.minimumSizeHint().height(), f"{getattr(w, 'text', lambda: '')()} {w.height()} < {w.minimumSizeHint().height()}"
    # Wischen über das Zahlenfeld „Anschluss“ ändert den Wert nicht (wie bei den Auswahlfeldern)
    from PySide6.QtCore import QPoint, QPointF, Qt
    from PySide6.QtGui import QWheelEvent
    vorher = h.port.value()
    app.sendEvent(h.port, QWheelEvent(QPointF(5, 5), QPointF(5, 5), QPoint(0, 0), QPoint(0, 120), Qt.NoButton, Qt.NoModifier,
                                      Qt.NoScrollPhase, False)); app.processEvents()
    assert h.port.value() == vorher
    if shutil.which("openssl"):
        h.https.click(); app.processEvents()
        assert f.heimnetz.laeuft() and h.qr_zeile.isVisibleTo(h) and h.qr.matrix and "/einrichten" in h.qr_text.text()
        assert h.adresse_name.text().startswith("https://")
    h.an.click(); app.processEvents()
    assert not f.heimnetz.laeuft() and h.stand.text() == "aus"


def test_seitenleiste_ganz_zu_sehen(bauen):
    """0.1.34: die Höhe der Seitenliste wird erst mit dem Stylesheet gerechnet — „Chat“ ist nicht mehr oben abgeschnitten."""
    f = bauen(ram=16)
    n = f.reiter.nav
    gesamt = sum(n.visualItemRect(n.item(i)).height() for i in range(n.count()))
    assert n.height() >= gesamt and n.verticalScrollBar().value() == 0
    assert n.visualItemRect(n.item(0)).top() >= 0
