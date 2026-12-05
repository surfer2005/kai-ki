"""Reiter „Aufräumen“, Quelle „Postfach“ einmal ganz durchgespielt — Konto im Dialog verbinden, Ordner laden, Vorschlag mit einer
gespielten KI, Liste (Filter „Doppelt“, Kopf-Häkchen, Zielordner von Hand), ausführen, rückgängig. Gegen den kleinen IMAP-Server
aus tests/imap_fake.py; läuft auf dem Mac (beim Bauen) und unter Linux ohne Bildschirm (offscreen)."""
import imaplib
import os
import sys
import time

import pytest

pytest.importorskip("PySide6")
if sys.platform != "darwin":
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from imap_fake import Server, mail  # noqa: E402

PASSWORT = "Geheim-123"


class MailKI:
    def __init__(self):
        self.fragen = []

    def bereit(self):
        return True

    def json_fragen(self, system, text):
        self.fragen.append(text)
        if "Betreff: Telekom" in text:
            return '{"ordner": "Rechnungen", "grund": "Rechnung"}'
        if "Betreff: Versicherung" in text:
            return '{"ordner": "Versicherungen", "grund": "Versicherung"}'
        return '{"ordner": null, "grund": "unklar"}'


@pytest.fixture()
def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


@pytest.fixture()
def antworten(monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    gesehen = []
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: (gesehen.append(a[2]), QMessageBox.Yes)[1])
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: gesehen.append(a[2]))
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: gesehen.append(a[2]))
    return gesehen


@pytest.fixture()
def server():
    s = Server()
    s.ordner("Rechnungen"); s.ordner("Papierkorb", ["\\Trash"])
    s.mail("INBOX", mail("Telekom Rechnung Oktober", mid="<a@t>"))
    s.mail("INBOX", mail("Versicherung Police", absender="Allianz <a@allianz.de>", mid="<b@t>"))
    s.mail("INBOX", mail("Vereinsfest", absender="Segelclub <v@sc.de>", mid="<c@t>"))
    s.mail("INBOX", mail("Telekom Rechnung Oktober", mid="<a@t>"))
    yield s
    s.stoppen()


def _oeffnen(konto):
    return imaplib.IMAP4(konto["host"], int(konto["port"]), timeout=10)


def _warten(app, bedingung, sekunden=20):
    ende = time.time() + sekunden
    while not bedingung() and time.time() < ende:
        app.processEvents(); time.sleep(0.01)
    app.processEvents()
    assert bedingung(), "wurde nicht rechtzeitig fertig"


def _fenster(tmp_path, ki, speicher, **kw):
    from kai_ki.aufraeumfenster import AufraeumFenster
    return AufraeumFenster(lambda: ki, tmp_path / "protokoll", schluesselbund=speicher, imap_oeffnen=_oeffnen, **kw)


def _konto_verbinden(app, f, server, passwort=PASSWORT):
    """Schritt ① Konto: Anbieter „Anderer Server“, Felder ausfüllen, „Prüfen und verbinden“."""
    form = f.konto_form
    form.anbieter_setzen("anders")
    form.adresse.setText("peter@example.de"); form.host.setText("127.0.0.1"); form.port.setValue(server.port); form.passwort.setText(passwort)
    form.pruefen()
    _warten(app, lambda: form.ok_knopf.isEnabled() and f.arbeit is None)
    return form


def _chips(f):
    return [b.text() for b in f.pf_ordner_gruppe.buttons()]


def _gruppen(f):
    from PySide6.QtWidgets import QLabel
    raus = []
    for k in range(f.v_gruppen_lay.count()):
        w = f.v_gruppen_lay.itemAt(k).widget()
        if w is not None and hasattr(w, "indizes"):
            p = w.findChild(QLabel, "plakette")
            raus.append((w.findChild(QLabel, "gruppentitel").text(), p.text() if p else ""))
    return raus


def test_postfach_ganz_durchgespielt(tmp_path, app, antworten, server):
    from kai_ki import aufraeumen as af
    from kai_ki import schluesselbund as sb
    from kai_ki.aufraeumfenster import POSTFACH, UNTERTITEL
    speicher = sb.Arbeitsspeicher()
    ki = MailKI()
    f = _fenster(tmp_path, ki, speicher)
    titel = []
    f.untertitel_neu.connect(titel.append)
    f.quelle_setzen(POSTFACH)
    assert titel == [UNTERTITEL[POSTFACH]] and f.schritt[POSTFACH] == 0 and f.stapel.currentIndex() == f.seiten_index["konto"]
    assert not f.start_knopf.isEnabled() and f.p_grund.text() == "Erst ein Postfach verbinden." and not f.konten_karte.isVisibleTo(f)

    # falsches Passwort: klare Meldung, nichts gespeichert, Passwort taucht nicht auf
    form = _konto_verbinden(app, f, server, passwort="falsch-geheim")
    assert form.ergebnis is None and "Anmeldung abgelehnt" in form.status.text() and "falsch-geheim" not in form.status.text()
    assert not f.konten and speicher.werte == {}
    # richtig: Konto gespeichert, Passwort nur im Schlüsselbund, weiter zu ② Auswählen, Ordner geladen
    form = _konto_verbinden(app, f, server)
    assert form.ergebnis and form.ergebnis["ordner_anzahl"] == 3
    assert f.schritt[POSTFACH] == 1 and f.konto_id == form.ergebnis["id"]
    assert list(speicher.werte.values()) == [PASSWORT]
    assert PASSWORT not in (tmp_path / "protokoll" / "postfach" / "konten.json").read_text("utf-8")
    assert _chips(f) == ["Posteingang · 4", "Rechnungen · 0"] and f.pf_quelle == "INBOX"     # Papierkorb ist nie Quelle
    assert f.konto_adresse.text() == "peter@example.de" and "verbunden · 3 Ordner" in f.konto_text.text()
    zielchips = [f.pf_ziele_fluss.itemAt(k).widget().text() for k in range(f.pf_ziele_fluss.count())]
    assert zielchips == ["Rechnungen"]
    f.pf_tage_knoepfe[0].click()                                                     # „alle“ (die Testmails sind vom 01.10.)
    _warten(app, lambda: f.pf_zahl == 4)
    assert "<b>4 Mails</b> aus „Posteingang“, alle" in f.p_info.text() and f.start_knopf.isEnabled()
    assert "für 4 Mails" in f.p_dauer.text()
    f.pf_quelle_waehlen("Rechnungen"); _warten(app, lambda: f.pf_zahl == 0)
    assert not f.start_knopf.isEnabled() and f.p_grund.text() == "Keine passenden Mails in „Rechnungen“."
    f.pf_quelle_waehlen("INBOX"); _warten(app, lambda: f.pf_zahl == 4)

    vorher = server.inhalt("INBOX")
    f.vorschlag_starten(); _warten(app, lambda: f.lauf is None)
    assert server.inhalt("INBOX") == vorher                                         # nur gelesen
    assert f.schritt[POSTFACH] == 2 and len(f.eintraege) == 4 and len(ki.fragen) == 3
    e = {(x["betreff"], x["status"]): x for x in f.eintraege}
    assert e[("Telekom Rechnung Oktober", "doppelt")]["ordner"] == "Doppelt"
    assert e[("Versicherung Police", "vorschlag")]["ordner"] == "Versicherungen"
    assert _gruppen(f) == [("Nicht zugeordnet", "unklar · bitte wählen"), ("Versicherungen", "neuer Ordner"), ("Rechnungen", ""),
                           ("Doppelt (gleiche Nachricht)", "doppelt")]                   # Ziele in der Reihenfolge des Auftretens
    assert [c[2].text() for c in f.kachel_knoepfe] == ["Mails", "einsortieren", "neue Ordner", "doppelt", "unklar"]
    assert [c[1].text() for c in f.kachel_knoepfe] == ["4", "2", "1", "1", "1"]
    zeile = f._zeilen[next(i for i, x in enumerate(f.eintraege) if x["betreff"] == "Versicherung Police")]
    assert zeile.titel.text() == "Versicherung Police" and zeile.unter.text().startswith("Allianz · ")   # Betreff, Absender · Datum
    assert zeile.name_haken is None                                                  # Mails werden nie umbenannt

    # Kachel „doppelt“ → Gruppenhäkchen aus → die Kopie wird nicht angefasst
    f.kachel_setzen("doppelt")
    f.gruppe_setzen(f.sichtbare_indizes())
    assert not e[("Telekom Rechnung Oktober", "doppelt")]["verschieben"] and e[("Versicherung Police", "vorschlag")]["verschieben"]
    f.kachel_setzen("alle")
    # unklare Mail: Papierkorb von Hand → abgelehnt; „Verein“ → gewählt
    i = next(k for k, x in enumerate(f.eintraege) if x["betreff"] == "Vereinsfest")
    fehler = f.ziel_setzen(i, "Papierkorb/Alt")
    assert fehler and "Sonderordner" in fehler and not f.eintraege[i]["verschieben"]
    assert f.ziel_setzen(i, "Verein") is None
    v = f.eintraege[i]
    assert v["verschieben"] and v["status"] == "hand" and f._zeilen[i].an.isChecked()

    # gemerkt: ein neues Fenster startet im Postfach bei „Vorschlag prüfen“ mit demselben Vorschlag — ohne Serverabfrage
    g = _fenster(tmp_path, ki, speicher)
    assert g.quelle == POSTFACH and len(g.eintraege) == 4 and g.arbeit is None and g.schritt[POSTFACH] == 2
    assert g.pf_quelle == "INBOX" and g.start_knopf.isEnabled()

    f.ausfuehren(); _warten(app, lambda: f.arbeit is None)
    assert server.message_ids("Rechnungen") == ["<a@t>"] and server.message_ids("Versicherungen") == ["<b@t>"]
    assert server.message_ids("Verein") == ["<c@t>"] and server.message_ids("INBOX") == ["<a@t>"]   # Kopie blieb (Häkchen aus)
    assert [x["status"] for x in f.eintraege] == ["doppelt"]
    assert f.schritt[POSTFACH] == 3 and f.e_titel.text() == "3 Mails verschoben"
    assert "2 neue Ordner (Verein, Versicherungen)" in f.e_text.text() and "nichts gelöscht, Ungelesene unberührt" in f.e_text.text()
    vl = f.verlauf_eintraege()
    assert len(vl) == 1 and vl[0]["aktiv"] and "3 Mails" in vl[0]["text"] and "Posteingang" in vl[0]["text"]

    f.rueckgaengig(); _warten(app, lambda: f.arbeit is None)
    assert sorted(server.message_ids("INBOX")) == ["<a@t>", "<a@t>", "<b@t>", "<c@t>"]
    assert f.e_titel.text() == "3 Mails zurückgelegt" and not f.verlauf_eintraege()[0]["offen"]
    assert af.laeufe(tmp_path / "protokoll" / "postfach")[0]["rueckgaengig"]
    assert "Verein" in server.boxen                                                 # angelegte Ordner bleiben stehen

    # zurück zu „Ordner auf dem Mac“: dort ist alles wie vorher
    f.quelle_setzen("ordner")
    assert f.eintraege == [] and f.schritt["ordner"] == 0 and f.untertitel() == UNTERTITEL["ordner"]


def test_outlook_konto_mit_microsoft_anmeldung(tmp_path, app, antworten, server, monkeypatch):
    import time as zeit
    from kai_ki import postfach as pf
    from kai_ki import schluesselbund as sb
    from kai_ki.aufraeumfenster import POSTFACH
    server.token = "AT-1"
    aufrufe = []

    def anmelden(client_id, adresse, abbruch=None):
        aufrufe.append((client_id, adresse))
        return {"access_token": "AT-1", "refresh_token": "RT-1", "laeuft_ab": zeit.time() + 3000}
    speicher = sb.Arbeitsspeicher()
    f = _fenster(tmp_path, MailKI(), speicher, ms_anmelden=anmelden)
    f.quelle_setzen(POSTFACH)
    d = f.konto_form
    d.anbieter_setzen("outlook")
    assert not d.passwort.isVisibleTo(d) and d.client_id.isVisibleTo(d) and "Microsoft" in d.ok_knopf.text()
    d.adresse.setText("peter@example.de")
    d.pruefen()                                                                   # ohne Client-ID: klare Meldung
    assert "eigene Client-ID" in d.status.text() and not aufrufe
    d.client_id.setText("11111111-2222-3333-4444-555555555555")
    echt = pf.konto_ordnen                                                         # Testserver statt outlook.office365.com
    monkeypatch.setattr(pf, "konto_ordnen", lambda k: {**echt(k), "host": "127.0.0.1", "port": server.port})
    d.pruefen(); _warten(app, lambda: d.ok_knopf.isEnabled() and f.arbeit is None)
    assert d.ergebnis, d.status.text()
    assert aufrufe == [("11111111-2222-3333-4444-555555555555", "peter@example.de")]
    assert server.anmeldungen[-1] == ("XOAUTH2", "peter@example.de")
    assert speicher.lesen(sb.schluessel(d.ergebnis["id"], "refresh")) == "RT-1"
    k = pf.konten_laden(tmp_path / "protokoll" / "postfach")[0]
    assert k["anmeldung"] == "oauth" and "RT-1" not in str(k) and "AT-1" not in str(k)
    # Konto steht jetzt unter „Verbundene Postfächer“ — Ändern und Entfernen bleiben erreichbar
    f.schritt_setzen(0)
    assert f.konten_karte.isVisibleTo(f) and d.form_titel.text() == "Weiteres Postfach verbinden"
    d.bearbeiten(k)
    assert d.form_titel.text() == "Postfach ändern" and d.anbieter() == "outlook" and d.client_id.text().startswith("1111")
    f.konto_entfernen(k["id"])
    assert not f.konten and speicher.werte == {} and f.konto_id is None


def test_gmail_konto_mit_app_passwort(tmp_path, app, antworten, monkeypatch):
    from kai_ki import postfach as pf
    from kai_ki import schluesselbund as sb
    from kai_ki.aufraeumfenster import POSTFACH
    s = Server(benutzer="name@gmail.com", passwort="abcdefghijklmnop")
    try:
        s.ordner("[Gmail]", ["\\Noselect"]); s.ordner("[Gmail]/Alle Nachrichten", ["\\All"]); s.ordner("[Gmail]/Papierkorb", ["\\Trash"])
        s.ordner("[Gmail]/Gesendet", ["\\Sent"]); s.ordner("[Gmail]/Wichtig", ["\\Important"]); s.ordner("Rechnungen")
        s.mail("INBOX", mail("Telekom Rechnung Oktober", mid="<a@t>"))
        speicher = sb.Arbeitsspeicher()
        f = _fenster(tmp_path, MailKI(), speicher)
        f.quelle_setzen(POSTFACH)
        d = f.konto_form
        d.anbieter_setzen("gmail")
        assert d.kacheln["gmail"].property("an") and d.anb_titel.text() == "Gmail" and d.anleitung.count() == 3
        assert d.passwort.isVisibleTo(d) and not d.host.isVisibleTo(d) and not d.client_id.isVisibleTo(d)
        assert d.passwort_titel.text() == "App-Passwort" and "Labels" in d.hinweis.text()
        echt = pf.konto_ordnen
        monkeypatch.setattr(pf, "konto_ordnen", lambda k: {**echt(k), "host": "127.0.0.1", "port": s.port, "sicherheit": "ssl"})
        d.adresse.setText("name@gmail.com"); d.passwort.setText("abcd efgh ijkl mnop")      # so zeigt es Google an
        d.pruefen(); _warten(app, lambda: d.ok_knopf.isEnabled() and f.arbeit is None)
        assert d.ergebnis and d.ergebnis["host"] == "127.0.0.1" and list(speicher.werte.values()) == ["abcdefghijklmnop"]
        assert _chips(f) == ["Posteingang · 1", "Rechnungen · 0"]                      # „Alle Nachrichten“ & Co. sind nie Quelle
        zielchips = [f.pf_ziele_fluss.itemAt(k).widget().text() for k in range(f.pf_ziele_fluss.count())]
        assert zielchips == ["Rechnungen"]                                             # … und nie Ziel
        assert "Gmail · verbunden" in f.konto_text.text()
    finally:
        s.stoppen()
