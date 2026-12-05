"""Reiter „Aufräumen“ einmal ganz durchgespielt — mit einer gespielten KI, in einem Temp-Ordner: Ordner wählen, Vorschlag
erstellen, Ordner und Namen in der Liste ändern, ausführen, rückgängig. Läuft auf dem Mac (beim Bauen) und unter Linux ohne
Bildschirm (offscreen)."""
import hashlib
import os
import sys
import time
from pathlib import Path

import pytest

pytest.importorskip("PySide6")
if sys.platform != "darwin":
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


class GespielteKI:
    def __init__(self, laeuft=True):
        self.laeuft, self.fragen = laeuft, []

    def bereit(self):
        return self.laeuft

    def json_fragen(self, system, text):
        self.fragen.append(text)
        if "Datei: telekom.txt" in text:
            return '{"ordner": "Rechnungen/2026", "name": "2026-10 Telekom Rechnung", "grund": "Telekom-Rechnung"}'
        if "Datei: police.txt" in text:
            return '{"ordner": "Versicherungen", "name": "2026 Boot Police", "grund": "Versicherung"}'
        return '{"ordner": null, "name": null, "grund": "unklar"}'


@pytest.fixture()
def app():
    from PySide6.QtWidgets import QApplication
    a = QApplication.instance() or QApplication([])
    return a


@pytest.fixture()
def antworten(monkeypatch):
    """Rückfragen automatisch mit „Ja“ beantworten, Meldungen mitschreiben."""
    from PySide6.QtWidgets import QMessageBox
    gesehen = []
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: (gesehen.append(a[2]), QMessageBox.Yes)[1])
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: gesehen.append(a[2]))
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: gesehen.append(a[2]))
    return gesehen


def _bestand(wurzel: Path) -> dict:
    return {p.relative_to(wurzel).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in wurzel.rglob("*") if p.is_file()}


def _warten(app, fenster, sekunden=20):
    ende = time.time() + sekunden
    while fenster.lauf is not None and time.time() < ende:
        app.processEvents(); time.sleep(0.01)
    app.processEvents()
    assert fenster.lauf is None, "Vorschlag wurde nicht fertig"


def _i(f, pfad):
    return next(i for i, x in enumerate(f.eintraege) if x["pfad"] == pfad)


def _gruppen(f):
    """Gruppen im Schritt „Vorschlag prüfen“: [(Titel, Plakette, [Pfade])]."""
    from PySide6.QtWidgets import QLabel
    raus = []
    for k in range(f.v_gruppen_lay.count()):
        w = f.v_gruppen_lay.itemAt(k).widget()
        if w is None or not hasattr(w, "indizes"):
            continue
        p = w.findChild(QLabel, "plakette")
        raus.append((w.findChild(QLabel, "gruppentitel").text(), p.text() if p else "", [f.eintraege[i]["pfad"] for i in w.indizes]))
    return raus


def test_ganz_durchgespielt(tmp_path, app, antworten):
    from kai_ki import aufraeumen as af
    from kai_ki.aufraeumfenster import ORDNER, AufraeumFenster
    wurzel, prot = tmp_path / "Dokumente", tmp_path / "protokoll"
    wurzel.mkdir()
    (wurzel / "telekom.txt").write_text("Telekom Deutschland GmbH, Rechnung Oktober 2026")
    (wurzel / "kopie von telekom.txt").write_text("Telekom Deutschland GmbH, Rechnung Oktober 2026")
    (wurzel / "police.txt").write_text("Versicherungsschein Boot")
    (wurzel / "notiz.txt").write_text("irgendwas")
    os.utime(wurzel / "kopie von telekom.txt", (9_999_999_999, 9_999_999_999))
    vorher = _bestand(wurzel)
    ki = GespielteKI()
    f = AufraeumFenster(lambda: ki, prot)
    assert not f.start_knopf.isEnabled() and f.o_grund.text() == "Erst einen Startordner wählen."
    assert f.ordner_setzen(wurzel) and f.start_knopf.isEnabled()
    # nur lose Dateien: die Zeile „Lose Dateien“ steht vorbelegt auf „Aufräumen“
    assert f.auswahl() == {"lose": True, "ordner": [], "auslassen": []} and "4 Dateien" in f.o_info.text()

    f.vorschlag_starten(); _warten(app, f)
    assert f.schritt[ORDNER] == 1 and f.stapel.currentIndex() == f.seiten_index["vorschlag"]          # gleich bei „Vorschlag prüfen“
    assert len(f.eintraege) == 4 and len(ki.fragen) == 3                                             # die Kopie fragt die KI nicht
    e = {x["pfad"]: x for x in f.eintraege}
    assert e["kopie von telekom.txt"]["status"] == "doppelt" and e["notiz.txt"]["status"] == "unklar"
    notiz = f._zeilen[_i(f, "notiz.txt")]
    assert not notiz.an.isChecked() and not notiz.an.isEnabled() and notiz.ziel_wahl is not None      # ohne Ordner nicht wählbar
    assert e["telekom.txt"]["umbenennen"] and f._zeilen[_i(f, "telekom.txt")].name_haken.isChecked()  # „neuer Name“ vorgewählt
    assert _bestand(wurzel) == vorher                                                                 # der Vorschlag verändert nichts
    gruppen = _gruppen(f)
    assert gruppen[0] == ("Nicht zugeordnet", "unklar · bitte wählen", ["notiz.txt"])
    assert gruppen[-1] == ("Doppelt (gleicher Inhalt)", "doppelt", ["kopie von telekom.txt"])
    assert sorted(g[0] for g in gruppen[1:-1]) == ["Rechnungen/2026", "Versicherungen"]
    assert all(g[1] == "neuer Ordner" for g in gruppen[1:-1])
    assert [c[1].text() for c in f.kachel_knoepfe] == ["4", "2", "2", "1", "1"]
    assert [c[2].text() for c in f.kachel_knoepfe] == ["Dateien", "einsortieren", "neue Namen", "doppelt", "unklar"]
    f.kachel_setzen("unklar")
    assert [g[2] for g in _gruppen(f)] == [["notiz.txt"]] and f.sichtbare_indizes() == [_i(f, "notiz.txt")]
    f.kachel_setzen("alle")

    # Ordner umbenennen (Gruppenkopf) → gilt für alle Dateien dorthin; ungültig → abgelehnt
    assert f.gruppe_umbenennen("Rechnungen/2026", "Rechnungen 2026") is None
    assert e["telekom.txt"]["ordner"] == "Rechnungen 2026"
    assert f.gruppe_umbenennen("Rechnungen 2026", "../draussen") and e["telekom.txt"]["ordner"] == "Rechnungen 2026"
    # Police: böser Ordner per Stift → abgelehnt, nichts geändert; dann „ausführen“ aus → bleibt liegen
    assert f.ziel_setzen(_i(f, "police.txt"), "../../draussen") and e["police.txt"]["ordner"] == "Versicherungen"
    f.zeile_an(_i(f, "police.txt"), False)
    assert not e["police.txt"]["verschieben"] and not e["police.txt"]["umbenennen"]
    # unklare Notiz: Ordner gewählt → wird ausgeführt, eigener Name
    assert f.ziel_setzen(_i(f, "notiz.txt"), "Notizen") is None and f.name_setzen(_i(f, "notiz.txt"), "Merkzettel") is None
    assert e["notiz.txt"]["status"] == "hand" and e["notiz.txt"]["verschieben"] and e["notiz.txt"]["umbenennen"]
    assert f._zeilen[_i(f, "notiz.txt")].an.isChecked()
    assert "3 von 4" in f.v_info.text() and "2</b> bekommen einen neuen Namen" in f.v_info.text()

    # gemerkt: ein neues Fenster lädt denselben Vorschlag und steht bei „Vorschlag prüfen“
    g = AufraeumFenster(lambda: ki, prot)
    assert len(g.eintraege) == 4 and g.schritt[ORDNER] == 1 and g.wurzel == f.wurzel

    f.ausfuehren()
    nachher = _bestand(wurzel)
    assert sorted(nachher) == ["Doppelt/kopie von telekom.txt", "Notizen/Merkzettel.txt", "Rechnungen 2026/2026-10 Telekom Rechnung.txt",
                               "police.txt"]
    assert sorted(nachher.values()) == sorted(vorher.values())                                       # nichts gelöscht
    assert not (tmp_path / "draussen").exists()
    assert [x["pfad"] for x in f.eintraege] == ["police.txt"]                                          # Erledigtes verschwindet
    assert f.schritt[ORDNER] == 2 and f.e_titel.text() == "3 Dateien einsortiert"                    # Ergebnis statt Textfenster
    assert "3 neue Ordner angelegt" in f.e_text.text() and "2 Dateien umbenannt" in f.e_text.text()
    assert not any("einsortiert" in str(t) for t in antworten)
    v = f.verlauf_eintraege()
    assert len(v) == 1 and v[0]["offen"] and v[0]["aktiv"] and f.zurueck_knopf.isVisibleTo(f)

    f.rueckgaengig()
    assert _bestand(wurzel) == vorher
    assert sorted(p.name for p in wurzel.iterdir()) == sorted(vorher)                                 # angelegte Ordner wieder weg
    assert f.e_titel.text() == "3 Dateien zurückgelegt" and not f.zurueck_knopf.isVisibleTo(f)
    assert not f.verlauf_eintraege()[0]["offen"] and af.laeufe(prot)[0]["rueckgaengig"]


def test_ohne_modell_passiert_nichts(tmp_path, app, antworten):
    from kai_ki.aufraeumfenster import MODELL_AUS, AufraeumFenster
    (tmp_path / "D").mkdir(); (tmp_path / "D" / "a.txt").write_text("a")
    ki = GespielteKI(laeuft=False)
    for holen in (lambda: None, lambda: ki):
        f = AufraeumFenster(holen, tmp_path / "p")
        f.ordner_setzen(tmp_path / "D")
        assert f.start_knopf.isEnabled()                       # Zustand noch unbekannt (wird im Hintergrund geprüft)
        f.vorschlag_starten()
        assert f.lauf is None and f.eintraege == [] and "Modell läuft nicht" in f.stand_text.text()
        assert not f.start_knopf.isEnabled() and f.o_grund.text() == MODELL_AUS                       # Grund steht neben dem Knopf
        assert "Gerät“" not in f.stand_text.text() and "Einstellungen → KAI" in f.stand_text.text()
    assert ki.fragen == [] and (tmp_path / "D" / "a.txt").read_text() == "a"


def test_verbotene_ordner_werden_abgelehnt(tmp_path, app, antworten):
    from kai_ki.aufraeumfenster import AufraeumFenster
    f = AufraeumFenster(lambda: None, tmp_path / "p")
    assert not f.ordner_setzen(Path.home()) and not f.ordner_setzen("/")
    assert f.wurzel is None and len(antworten) == 2


class DokumenteKI(GespielteKI):
    def json_fragen(self, system, text):
        self.fragen.append(text)
        if "Datei: scan1.txt" in text:
            return '{"ordner": "rechnungen/2026", "name": "2026-10 Telekom Rechnung", "grund": "Telekom-Rechnung"}'
        if "Datei: foto.txt" in text:
            return '{"ordner": "Fotos", "name": "Lindau Urlaub", "grund": "Urlaubsfoto"}'
        if "Datei: zettel.txt" in text:
            return '{"ordner": "unaufgeräumt 3", "name": "Zettel", "grund": "passt zu den alten"}'
        return '{"ordner": null, "name": null, "grund": "unklar"}'


def test_rollen_gruppen_haekchen_und_verlauf(tmp_path, app, antworten):
    """Peters Fall: Dokumente mit „unaufgeräumt 1–4“; 1 und 2 aufräumen, 3 und 4 erst später (Nicht anfassen). Kachel „doppelt“ →
    Häkchen im Gruppenkopf aus → keine Kopie wird angefasst."""
    from kai_ki import aufraeumen as af
    from kai_ki.aufraeumfenster import AW_NAME, LOSE, ORDNER, UNTERTITEL, AufraeumFenster
    wurzel, prot = tmp_path / "Dokumente", tmp_path / "protokoll"
    for rel, inhalt in (("Rechnungen/2026/2026-09 Telekom Rechnung.pdf", "Telekom September"),
                        ("Versicherungen/Allianz Police.pdf", "Versicherungsschein"), ("lose.txt", "lose"),
                        ("unaufgeräumt 1/scan1.txt", "Telekom Oktober"), ("unaufgeräumt 1/scan2.txt", "Versicherungsschein"),
                        ("unaufgeräumt 1/Unter/zettel.txt", "Zettel"), ("unaufgeräumt 2/foto.txt", "Foto"),
                        ("unaufgeräumt 2/foto kopie.txt", "Foto"), ("unaufgeräumt 3/alt.txt", "alt"), ("unaufgeräumt 4/alt4.txt", "alt4")):
        (wurzel / rel).parent.mkdir(parents=True, exist_ok=True); (wurzel / rel).write_text(inhalt)
    os.utime(wurzel / "unaufgeräumt 2/foto kopie.txt", (9_999_999_999, 9_999_999_999))
    ki = DokumenteKI()
    f = AufraeumFenster(lambda: ki, prot)
    titel = []
    f.untertitel_neu.connect(titel.append)
    assert f.untertitel() == UNTERTITEL[ORDNER] and f.schritt[ORDNER] == 0
    f.ordner_setzen(wurzel)
    namen = [f.auswahl_baum.topLevelItem(i).text(AW_NAME) for i in range(f.auswahl_baum.topLevelItemCount())]
    assert namen[0] == "Lose Dateien direkt in „Dokumente“" and namen[1:] == ["Rechnungen", "unaufgeräumt 1", "unaufgeräumt 2",
                                                                             "unaufgeräumt 3", "unaufgeräumt 4", "Versicherungen"]
    assert f._rw(f.auswahl_baum.topLevelItem(0)).rolle() == "auf"                                   # lose Dateien vorbelegt
    assert list(f._rw(f.auswahl_baum.topLevelItem(0)).knoepfe) == ["auf", "nie"]                      # dort keine „Ablage“
    f.rolle_setzen(LOSE, "nie")
    assert f.zusammen.text().startswith("Bei keinem Ordner steht „Aufräumen“") and not f.start_knopf.isEnabled()
    assert f.o_grund.text() == "Bei mindestens einem Ordner „Aufräumen“ wählen."
    f.rolle_setzen("unaufgeräumt 1", "auf"); f.auswahl_setzen("unaufgeräumt 2", aufraeumen=True)     # alt (zwei Häkchen) geht weiter
    f.rolle_setzen("unaufgeräumt 3", "nie"); f.auswahl_setzen("unaufgeräumt 4", kein_ziel=True)
    assert f.auswahl() == {"lose": False, "ordner": ["unaufgeräumt 1", "unaufgeräumt 2"],
                           "auslassen": ["unaufgeräumt 3", "unaufgeräumt 4"]}
    assert f.zusammen.text() == ("<b>5 Dateien</b> aus „unaufgeräumt 1“, „unaufgeräumt 2“ werden in <b>2 Ablage-Ordner</b> einsortiert · "
                                 "nicht angefasst: „unaufgeräumt 3“, „unaufgeräumt 4“.")
    assert "5 Dateien</b> werden vorgeschlagen" in f.o_info.text()
    assert f.o_dauer.text() == "Geschätzte Dauer: <b>unter einer Minute</b> für 5 Dateien."                # 5 × 5 s
    unter = f._finden("unaufgeräumt 1/Unter", laden=True)
    assert f._rw(unter).rolle() == "auf" and not f._rw(unter).isEnabled()                            # geerbt, nicht änderbar
    f.rolle_setzen("unaufgeräumt 1", "ablage")
    assert f._rw(unter).rolle() == "ablage" and f._rw(unter).isEnabled()                             # Unterordner wieder frei
    f.rolle_setzen("unaufgeräumt 1", "auf")
    # gemerkt je Startordner: ein neues Fenster zeigt dieselbe Auswahl
    g = AufraeumFenster(lambda: ki, prot); g.ordner_setzen(wurzel)
    assert g.auswahl() == f.auswahl() and g.auswahl_baum.topLevelItem(0).data(0, 256) == LOSE

    vorher = _bestand(wurzel)
    f.vorschlag_starten(); _warten(app, f)
    pfade = sorted(x["pfad"] for x in f.eintraege)
    assert pfade == ["unaufgeräumt 1/Unter/zettel.txt", "unaufgeräumt 1/scan1.txt", "unaufgeräumt 1/scan2.txt",
                     "unaufgeräumt 2/foto kopie.txt", "unaufgeräumt 2/foto.txt"]
    assert _bestand(wurzel) == vorher
    vor_datei = ki.fragen[0].split("Datei:")[0]
    assert "2026-09 Telekom Rechnung.pdf" in vor_datei and "unaufgeräumt" not in vor_datei
    e = {x["pfad"]: x for x in f.eintraege}
    assert e["unaufgeräumt 1/scan1.txt"]["ordner"] == "Rechnungen/2026"
    assert e["unaufgeräumt 1/scan2.txt"]["gleich_wie"] == "Versicherungen/Allianz Police.pdf"
    assert e["unaufgeräumt 1/Unter/zettel.txt"]["status"] == "unklar"                                # „Nicht anfassen“ abgelehnt
    plaketten = {t: p for t, p, _ in _gruppen(f)}
    assert plaketten == {"Nicht zugeordnet": "unklar · bitte wählen", "Rechnungen/2026": "", "Fotos": "neuer Ordner",
                         "Doppelt (gleicher Inhalt)": "doppelt"}
    zettel = f._zeilen[_i(f, "unaufgeräumt 1/Unter/zettel.txt")]
    assert [zettel.ziel_wahl.itemText(k) for k in range(zettel.ziel_wahl.count())] == [
        "— Ordner wählen —", "Fotos", "Rechnungen", "Rechnungen/2026", "Versicherungen"]                 # nie die gesperrten, nie „Doppelt“

    # Kachel „doppelt“ → Häkchen im Gruppenkopf aus → nur die Kopien sind abgewählt
    f.kachel_setzen("doppelt")
    doppelt = [i for i in f.sichtbare_indizes()]
    assert sorted(f.eintraege[i]["pfad"] for i in doppelt) == ["unaufgeräumt 1/scan2.txt", "unaufgeräumt 2/foto kopie.txt"]
    f.gruppe_setzen(doppelt)
    assert not e["unaufgeräumt 1/scan2.txt"]["verschieben"] and not e["unaufgeräumt 2/foto kopie.txt"]["verschieben"]
    assert e["unaufgeräumt 1/scan1.txt"]["verschieben"] and e["unaufgeräumt 2/foto.txt"]["verschieben"]   # die übrigen bleiben
    f.kachel_setzen("alle")
    rahmen = [f.v_gruppen_lay.itemAt(k).widget() for k in range(f.v_gruppen_lay.count())]
    from PySide6.QtCore import Qt
    assert [r.alle.checkState() for r in rahmen] == [Qt.Unchecked, Qt.Checked, Qt.Checked, Qt.Unchecked]
    # Häkchen und Kachel stehen im gemerkten Vorschlag
    h = AufraeumFenster(lambda: ki, prot)
    assert h.auswahl() == f.auswahl() and h.kachel[ORDNER] == "alle"
    assert not {x["pfad"]: x for x in h.eintraege}["unaufgeräumt 1/scan2.txt"]["verschieben"]

    f.ausfuehren()
    nachher = _bestand(wurzel)
    assert "Rechnungen/2026/2026-10 Telekom Rechnung.txt" in nachher and "Fotos/Lindau Urlaub.txt" in nachher   # Namen übernommen
    assert "unaufgeräumt 1/scan2.txt" in nachher and "unaufgeräumt 2/foto kopie.txt" in nachher     # Kopien nicht angefasst
    assert sorted(nachher.values()) == sorted(vorher.values())
    assert "1 unklare liegt weiter in „unaufgeräumt 1/Unter“" in f.e_text.text()
    assert f.e_todo.isVisibleTo(f) and "1 Datei hat die KI nicht zuordnen können" in f.e_todo_text.text()
    # die Auswahl bleibt gemerkt; „unaufgeräumt 2“ ist nicht leer (die Kopie liegt noch dort) und bleibt angeboten
    assert f.auswahl()["ordner"] == ["unaufgeräumt 1", "unaufgeräumt 2"]

    # zweiter Lauf: nur der neueste offene Lauf lässt sich zurücknehmen
    f.schritt_setzen(1); f.zeile_an(_i(f, "unaufgeräumt 1/scan2.txt"), True); f.ausfuehren()
    v = f.verlauf_eintraege()
    assert [x["aktiv"] for x in v] == [True, False] and all(x["offen"] for x in v)
    alt_knopf = f.verlauf_knoepfe[v[1]["id"]]
    assert not alt_knopf.isEnabled() and alt_knopf.toolTip() == "Erst die neueren Läufe zurücknehmen"
    f.rueckgaengig(v[1]["id"])                                                                         # älterer zuerst: nein
    assert "Erst die neueren" in f.stand_text.text() and not af.laeufe(prot)[1]["rueckgaengig"]
    f.rueckgaengig(v[0]["id"])
    v = f.verlauf_eintraege()
    assert [x["offen"] for x in v] == [False, True] and v[1]["aktiv"] and f.verlauf_knoepfe[v[1]["id"]].isEnabled()
    f.rueckgaengig()
    assert _bestand(wurzel) == vorher
    assert af.laeufe(prot)[-1]["quellen"] == ["unaufgeräumt 1", "unaufgeräumt 2"]


def test_leere_quellordner_werden_genannt_und_nicht_mehr_angeboten(tmp_path, app, antworten):
    from kai_ki.aufraeumfenster import AufraeumFenster
    wurzel, prot = tmp_path / "Dokumente", tmp_path / "protokoll"
    (wurzel / "unaufgeräumt 2").mkdir(parents=True); (wurzel / "unaufgeräumt 2" / "foto.txt").write_text("Foto")
    (wurzel / "Boot").mkdir(); (wurzel / "Boot" / "Vertrag.pdf").write_text("Vertrag")
    ki = DokumenteKI()
    f = AufraeumFenster(lambda: ki, prot); f.ordner_setzen(wurzel)
    f.auswahl_setzen("unaufgeräumt 2", aufraeumen=True)
    f.vorschlag_starten(); _warten(app, f)
    f.ausfuehren()
    assert (wurzel / "unaufgeräumt 2").is_dir() and (wurzel / "Fotos" / "Lindau Urlaub.txt").exists()   # nie gelöscht
    assert "„unaufgeräumt 2“ ist jetzt leer und bleibt stehen" in f.e_text.text()
    namen = [f.auswahl_baum.topLevelItem(i).data(0, 256) for i in range(f.auswahl_baum.topLevelItemCount())]
    assert "unaufgeräumt 2" not in namen and "Fotos" in namen
    fotos = f._finden("Fotos")
    assert "aus früheren Läufen" in fotos.text(0)
    # ein neues Fenster merkt sich den Startordner (auch ohne Vorschlag)
    assert AufraeumFenster(lambda: ki, prot).wurzel == f.wurzel


def test_stift_auswahl_und_neuer_name_in_der_zeile(tmp_path, app, antworten):
    """Bedienung in einer Zeile von „Vorschlag prüfen“: „— Ordner wählen —“ bei unklaren Dateien, Häkchen „neuer Name“, Stift-Dialog
    (prüft, bevor er schließt)."""
    from PySide6.QtWidgets import QDialog
    from kai_ki.aufraeumfenster import AendernDialog, AufraeumFenster
    wurzel = tmp_path / "Dokumente"
    (wurzel / "Boot").mkdir(parents=True); (wurzel / "Boot" / "Vertrag.pdf").write_text("Vertrag")
    for n, t in (("telekom.txt", "Telekom"), ("police.txt", "Police"), ("notiz.txt", "Notiz")):
        (wurzel / n).write_text(t)
    f = AufraeumFenster(lambda: GespielteKI(), tmp_path / "p"); f.ordner_setzen(wurzel)
    f.vorschlag_starten(); _warten(app, f)
    e = {x["pfad"]: x for x in f.eintraege}
    # unklare Notiz: „— Ordner wählen —“ → „Boot“ → wird ausgeführt und rutscht in die Gruppe „Boot“
    z = f._zeilen[_i(f, "notiz.txt")]
    k = z.ziel_wahl.findText("Boot"); z.ziel_wahl.setCurrentIndex(k); z.ziel_wahl.activated.emit(k)
    assert e["notiz.txt"]["ordner"] == "Boot" and e["notiz.txt"]["status"] == "hand" and e["notiz.txt"]["verschieben"]
    assert [g[0] for g in _gruppen(f)][0] != "Nicht zugeordnet" and any(g[0] == "Boot" and "notiz.txt" in g[2] for g in _gruppen(f))
    # „neuer Name“ aus → wird nur verschoben, nicht umbenannt; „ausführen“ aus → nichts
    t = f._zeilen[_i(f, "telekom.txt")]
    t.name_haken.click()
    assert not e["telekom.txt"]["umbenennen"] and e["telekom.txt"]["verschieben"]
    t.an.click()
    assert not e["telekom.txt"]["verschieben"] and not t.name_haken.isEnabled()
    t.an.click()
    assert e["telekom.txt"]["verschieben"] and e["telekom.txt"]["umbenennen"]          # wieder an: Vorschlag samt Namen
    # Stift: ungültig → Meldung im Dialog, nichts geändert; gültig → übernommen
    d = AendernDialog(f, _i(f, "police.txt"), f._ziele_zur_wahl())
    d.ordner.setEditText("../../draussen"); d.uebernehmen()
    assert d.result() != QDialog.Accepted and "Ungültiger Ordnername" in d.fehler.text() and e["police.txt"]["ordner"] == "Versicherungen"
    d.ordner.setEditText("Boot"); d.name.setText("a/b"); d.uebernehmen()
    assert d.result() != QDialog.Accepted and "Ungültiger Dateiname" in d.fehler.text() and e["police.txt"]["ordner"] == "Versicherungen"
    d.name.setText("2026 Boot Police"); d.uebernehmen()
    assert d.result() == QDialog.Accepted and e["police.txt"]["ordner"] == "Boot" and e["police.txt"]["name"] == "2026 Boot Police"
