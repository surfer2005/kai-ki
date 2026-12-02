"""Seite „Aktivität“ (0.1.27, nach dem Klick-Dummy): was gerade läuft, die Zahlen von heute und die erledigten Aufträge mit Dauer
und Tokens (bleiben nach einem Neustart), darunter die Meldungen der App.
0.1.30 (Peter 02.12.: „wie viel Tokens benötigt werden, live sieht man nicht mehr … vielleicht oben Reiter Erledigt, Token, und oben
die Summe ist auch nicht da“): „Läuft gerade“ zählt die Tokens live mit, Reiter Erledigt · Tokens · Meldungen; „Tokens“ zeigt die
Summen je Tag und je Art; die Kacheln oben zeigen auch den gesprochenen Ton (Sprechen rechnet ohne Tokens)."""
import time

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QAbstractItemView, QFrame, QGridLayout, QGroupBox, QHeaderView, QLabel, QListWidget, QTableWidget,
                               QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget)

from . import modelle
from .aktivitaet import ART_NAME, KONTEXT, dauer_text, live_text, tag_text, token_uebersicht, zahl, zeit_text
from .aussehen import ton

SPALTEN = ["Wann", "Von", "Art", "Dauer", "Tokens hinein", "Tokens heraus", "Tokens/s", "    Ergebnis"]
TAG_SPALTEN = ["Tag", "Aufträge", "Tokens hinein", "Tokens heraus", "Ø hinein", "Ø heraus", "Rechenzeit", "Tokens/s"]
ART_SPALTEN = ["Art", "Von", "Aufträge", "Ø hinein", "Ø heraus", "Größte Frage", "Ø Dauer", "Tokens/s"]
KACHELN = (("anzahl", "Aufträge heute"), ("tokens_ein", "Tokens hinein (Frage + Daten)"), ("tokens_aus", "Tokens heraus (Antwort)"),
           ("sekunden", "Rechenzeit heute"), ("ton_s", "Ton gesprochen heute"))


def tempo_text(je_s) -> str:
    return f"{je_s:.1f}".replace(".", ",") if je_s else "—"


def tabelle_bauen(spalten: list[str], hoehe: int, dehnen: int = -1) -> QTableWidget:
    """`dehnen` = Spalte, die den übrigen Platz bekommt (Erledigt: Ergebnis; Tokens: Tag bzw. Art — sonst klebt die Zahl rechts)."""
    t = QTableWidget(0, len(spalten)); t.setHorizontalHeaderLabels(spalten)
    t.verticalHeader().setVisible(False); t.setEditTriggers(QAbstractItemView.NoEditTriggers)
    t.setSelectionBehavior(QAbstractItemView.SelectRows); t.setShowGrid(False); t.setObjectName("aktivitaet")
    t.dehnen = dehnen % len(spalten)
    h = t.horizontalHeader(); h.setStretchLastSection(False)
    for i in range(len(spalten)):
        h.setSectionResizeMode(i, QHeaderView.Stretch if i == t.dehnen else QHeaderView.Interactive)
    t.setMinimumHeight(hoehe)
    return t


def zeilen_setzen(t: QTableWidget, zeilen: list[list[str]], rechts: set[int]) -> None:
    t.setRowCount(len(zeilen))
    for r, werte in enumerate(zeilen):
        for c, w in enumerate(werte):
            it = QTableWidgetItem(w)
            if c in rechts:
                it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            t.setItem(r, c, it)
    t.resizeColumnsToContents()                      # dann Luft zwischen den Spalten (Zahl rechtsbündig, Text links daneben)
    for c in range(t.columnCount()):
        if c != t.dehnen:
            t.setColumnWidth(c, t.columnWidth(c) + 22)


def ergebnis_text(e: dict) -> str:
    if not e.get("ok"):
        return f"Fehler – {e.get('fehler', '')}"
    zusatz = []
    if e.get("gestoppt"):
        zusatz.append("gestoppt")
    if e.get("ton_s"):
        zusatz.append(f"{e['ton_s']:.1f} s Ton".replace(".", ","))
    if e.get("zeichen"):
        zusatz.append(f"{zahl(e['zeichen'])} Zeichen erkannt")
    return "✓ fertig" + (" · " + " · ".join(zusatz) if zusatz else "")


class AktivitaetFenster(QWidget):
    def __init__(self, protokoll, lader, stand_holen):
        super().__init__()
        self.protokoll, self.lader, self.stand_holen = protokoll, lader, stand_holen
        lay = QVBoxLayout(self); lay.setContentsMargins(0, 0, 0, 0); lay.setSpacing(10)
        g1 = QGroupBox("Läuft gerade"); v1 = QVBoxLayout(g1)
        self.laeuft = QLabel(""); self.laeuft.setWordWrap(True); self.laeuft.setTextFormat(Qt.RichText); v1.addWidget(self.laeuft)
        lay.addWidget(g1)
        zahlen = QWidget(); gz = QGridLayout(zahlen); gz.setContentsMargins(0, 0, 0, 0); gz.setHorizontalSpacing(10)
        self.kennzahlen = {}
        for i, (k, text) in enumerate(KACHELN):
            box = QFrame(); box.setObjectName("kachel"); bv = QVBoxLayout(box); bv.setSpacing(0); bv.setContentsMargins(14, 10, 14, 10)
            w = QLabel("0"); w.setObjectName("kennzahl"); u = QLabel(text); ton(u, "leise"); u.setWordWrap(True)
            bv.addWidget(w); bv.addWidget(u); gz.addWidget(box, 0, i); self.kennzahlen[k] = w
        lay.addWidget(zahlen)

        self.reiter = QTabWidget(); self.reiter.setDocumentMode(True)
        # Erledigt
        s1 = QWidget(); v2 = QVBoxLayout(s1); v2.setContentsMargins(0, 8, 0, 0)
        self.tabelle = tabelle_bauen(SPALTEN, 220); v2.addWidget(self.tabelle, 1)
        hinweis = QLabel("Die Liste bleibt auch nach einem Neustart der App erhalten (die letzten 500). Sprechen und Hören rechnen ohne "
                         "Tokens, dort steht der Ton bzw. der erkannte Text.")
        hinweis.setWordWrap(True); ton(hinweis, "leise"); v2.addWidget(hinweis)
        self.reiter.addTab(s1, "Erledigt")
        # Tokens
        s2 = QWidget(); v3 = QVBoxLayout(s2); v3.setContentsMargins(0, 8, 0, 0); v3.setSpacing(8)
        self.gesamt = QLabel(""); self.gesamt.setWordWrap(True); self.gesamt.setObjectName("gruppenkopf"); v3.addWidget(self.gesamt)
        k1 = QLabel("Je Tag"); k1.setObjectName("gruppenkopf"); v3.addWidget(k1)
        self.je_tag = tabelle_bauen(TAG_SPALTEN, 120, 0); v3.addWidget(self.je_tag, 3)
        k2 = QLabel("Je Art und Herkunft"); k2.setObjectName("gruppenkopf"); v3.addWidget(k2)
        self.je_art = tabelle_bauen(ART_SPALTEN, 110, 0); v3.addWidget(self.je_art, 2)
        erkl = QLabel(f"Hinein = Frage, mitgegebene KAI-Daten und Bilder; heraus = Antwort. Ein Token ist ungefähr ein Dreiviertel-Wort. "
                      f"Je Frage passen hinein und heraus zusammen höchstens {zahl(KONTEXT)} Tokens. Tokens/s = wie schnell das Modell "
                      f"die Antwort schreibt; das Lesen der Frage kommt davor.")
        erkl.setWordWrap(True); ton(erkl, "leise"); v3.addWidget(erkl)
        self.reiter.addTab(s2, "Tokens")
        # Meldungen
        s3 = QWidget(); v4 = QVBoxLayout(s3); v4.setContentsMargins(0, 8, 0, 0)
        self.meldungen = QListWidget(); self.meldungen.setMinimumHeight(160); v4.addWidget(self.meldungen)
        self.reiter.addTab(s3, "Meldungen")
        lay.addWidget(self.reiter, 1)

        self._anzahl = -1
        self.uhr = QTimer(self); self.uhr.timeout.connect(self.auffrischen); self.uhr.start(1000)
        lader.geaendert.connect(self.auffrischen)
        self.auffrischen()

    def meldung(self, text: str):
        self.meldungen.insertItem(0, f"{time.strftime('%H:%M:%S')}  {text}")
        while self.meldungen.count() > 100:
            self.meldungen.takeItem(self.meldungen.count() - 1)

    def auffrischen(self):
        zeilen = []
        for e in list(self.protokoll.laufend.values()):
            text = f" — „{e['text']}“" if e.get("text") else ""
            tokens = live_text(e.get("live"))
            zeilen.append(f"● <b>{e['von']}</b> · {ART_NAME.get(e['art'], e['art'])}{text} · seit {int(time.time() - e['seit'])} s"
                          + (f"<br>&nbsp;&nbsp;&nbsp;{tokens}" if tokens else ""))
        for mid, st in list(self.lader.stand.items()):
            name = (modelle.eintrag(mid) or {}).get("name", mid)
            zeilen.append(f"● {name} — {'wartet' if st.get('wartet') else st.get('text') or 'lädt …'}")
        self.laeuft.setText("<br>".join(zeilen) if zeilen else f"Nichts — {self.stand_holen()}")
        h = self.protokoll.heute()
        self.kennzahlen["anzahl"].setText(zahl(h["anzahl"])); self.kennzahlen["tokens_ein"].setText(zahl(h["tokens_ein"]))
        self.kennzahlen["tokens_aus"].setText(zahl(h["tokens_aus"])); self.kennzahlen["sekunden"].setText(dauer_text(h["sekunden"]))
        self.kennzahlen["ton_s"].setText(dauer_text(h.get("ton_s") or 0))
        if len(self.protokoll.erledigt) != self._anzahl or (self.protokoll.erledigt and self.tabelle.rowCount() == 0):
            self.tabelle_fuellen()

    def tabelle_fuellen(self):
        daten = self.protokoll.erledigt; self._anzahl = len(daten)
        zeilen = []
        for e in daten:
            art = ART_NAME.get(e.get("art"), e.get("art") or "")
            if e.get("id") is not None:
                art += f" {e['id']}"
            zeilen.append([zeit_text(e.get("zeit", "")), e.get("von", ""), art, dauer_text(e.get("dauer_s") or 0),
                           zahl(e["tokens_ein"]) if e.get("tokens_ein") else "—", zahl(e["tokens_aus"]) if e.get("tokens_aus") else "—",
                           tempo_text(e.get("je_s")) if e.get("tokens_aus") else "—", "    " + ergebnis_text(e)])  # Abstand zur Zahl davor
        zeilen_setzen(self.tabelle, zeilen, {3, 4, 5, 6})
        self.tokens_fuellen()

    def tokens_fuellen(self):
        u = token_uebersicht(self.protokoll.erledigt)
        g = u["gesamt"]
        self.gesamt.setText(f"Gespeichert: {zahl(g['anzahl'])} Aufträge mit Tokens · {zahl(g['ein'])} hinein · {zahl(g['aus'])} heraus · "
                            f"Rechenzeit {dauer_text(g['sekunden'])}" if g["anzahl"] else "Noch keine Aufträge mit Tokens gespeichert.")
        zeilen_setzen(self.je_tag, [[tag_text(t["tag"]), zahl(t["anzahl"]), zahl(t["ein"]), zahl(t["aus"]), zahl(t["ein_schnitt"]),
                                     zahl(t["aus_schnitt"]), dauer_text(t["sekunden"]), tempo_text(t["je_s"])] for t in u["je_tag"]],
                      {1, 2, 3, 4, 5, 6, 7})
        zeilen_setzen(self.je_art, [[ART_NAME.get(a["art"], a["art"]), a["von"], zahl(a["anzahl"]), zahl(a["ein_schnitt"]), zahl(a["aus_schnitt"]),
                                     zahl(a["ein_max"]), dauer_text(a["sekunden"] / a["anzahl"]), tempo_text(a["je_s"])] for a in u["je_art"]],
                      {2, 3, 4, 5, 6, 7})
