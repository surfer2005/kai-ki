"""Seite „Aktivität“ (0.1.27, nach dem Klick-Dummy): was gerade läuft, die Zahlen von heute und die erledigten Aufträge mit Dauer
und Tokens (bleiben nach einem Neustart), darunter die Meldungen der App.
0.1.30 (Peter 02.12.: „wie viel Tokens benötigt werden, live sieht man nicht mehr … vielleicht oben Reiter Erledigt, Token, und oben
die Summe ist auch nicht da“): „Läuft gerade“ zählt die Tokens live mit, Reiter Erledigt · Tokens · Meldungen; „Tokens“ zeigt die
Summen je Tag und je Art; die Kacheln oben zeigen auch den gesprochenen Ton (Sprechen rechnet ohne Tokens).
0.1.31 (Peter 02.12.: „bau 1–6 noch mit ein“): Füllstand der Frage als Balken, Kästen Arbeitsspeicher (mit den geladenen Modellen),
Strom und Wärme, Verbindung zu KAI (letzter Kontakt, wartende Aufträge); Tempo gelb, wenn deutlich langsamer als üblich.
0.1.32 (Peter 03.12.: „Hier scheint etwas noch nicht genau zu passen mit der Token-Anzeige“ — 227 Aufträge, 0 Tokens, leere Tabellen):
die Zahl stimmte (nur Sprechen und Hören, die rechnen ohne Tokens), sah aber nach Fehler aus. Die Kacheln sagen jetzt „nur Chat und
Lesen“, und ohne Aufträge mit Tokens stehen statt leerer Tabellen nur der Hinweis und die Erklärung."""
import html
import time

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QAbstractItemView, QFrame, QGridLayout, QGroupBox, QHBoxLayout, QHeaderView, QLabel, QListWidget,
                               QProgressBar, QSizePolicy, QTableWidget, QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget)

from . import modelle
from .aktivitaet import (ART_NAME, KONTEXT, dauer_text, langsam, live_text, tag_text, tempo_markierungen, token_uebersicht,
                         ueblich_tempo, zahl, zeit_text)
from .aussehen import farbe, ton
from .rechner import DRUCK_TEXT, WAERME_TEXT, gb, seit_text

SPALTEN = ["Wann", "Von", "Art", "Dauer", "Tokens hinein", "Tokens heraus", "Tokens/s", "    Ergebnis"]
TAG_SPALTEN = ["Tag", "Aufträge", "Tokens hinein", "Tokens heraus", "Ø hinein", "Ø heraus", "Rechenzeit", "Tokens/s"]
ART_SPALTEN = ["Art", "Von", "Aufträge", "Ø hinein", "Ø heraus", "Größte Frage", "Ø Dauer", "Tokens/s"]
REITER_HOEHE = 340   # Erledigt: Tabelle mind. 220 px + Hinweis; Meldungen: Liste mind. 160 px — beide passen hinein
KACHELN = (("anzahl", "Aufträge heute"), ("tokens_ein", "Tokens hinein (Frage + Daten)\nnur Chat und Lesen"),
           ("tokens_aus", "Tokens heraus (Antwort)\nnur Chat und Lesen"),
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
    if e.get("zweck"):
        zusatz.append("Vorlesen" if e["zweck"] == "vorlesen" else "Vertonen")
    if e.get("laden_s"):
        zusatz.append(f"Laden {e['laden_s']:.1f} s".replace(".", ","))
    if e.get("erster_ton_s") is not None:
        zusatz.append(f"erster Ton nach {e['erster_ton_s']:.1f} s".replace(".", ","))
    if e.get("stuecke"):
        zusatz.append(f"{e['stuecke']} {'Satz' if e['stuecke'] == 1 else 'Sätze'}")
    if e.get("ton_s"):
        zusatz.append(f"{e['ton_s']:.1f} s Ton".replace(".", ","))
    if e.get("zeichen"):
        zusatz.append(f"{zahl(e['zeichen'])} Zeichen erkannt")
    return "✓ fertig" + (" · " + " · ".join(zusatz) if zusatz else "")


class AktivitaetFenster(QWidget):
    def __init__(self, protokoll, lader, stand_holen, mac_holen=lambda: {}, verbindungen_holen=lambda: []):
        super().__init__()
        self.protokoll, self.lader, self.stand_holen = protokoll, lader, stand_holen
        self.mac_holen, self.verbindungen_holen = mac_holen, verbindungen_holen
        lay = QVBoxLayout(self); lay.setContentsMargins(0, 0, 0, 0); lay.setSpacing(10)
        g1 = QGroupBox("Läuft gerade"); self.laufend_lay = QVBoxLayout(g1); self.laufend_lay.setSpacing(8)
        self.laeuft = QLabel(""); self.laeuft.setWordWrap(True); self.laeuft.setTextFormat(Qt.RichText); self.laufend_lay.addWidget(self.laeuft)
        self._zeilen: dict[str, tuple] = {}         # Schlüssel → (Widget, Text, Balken) je laufendem Auftrag
        lay.addWidget(g1)
        # Dieser Mac: Arbeitsspeicher · Strom und Wärme · Verbindung zu KAI (0.1.31)
        mac = QWidget(); gm = QGridLayout(mac); gm.setContentsMargins(0, 0, 0, 0); gm.setHorizontalSpacing(10)
        self.speicher_text, self.speicher_balken, self.speicher_info, self.geladen_text = QLabel(""), QProgressBar(), QLabel(""), QLabel("")
        self.speicher_text.setObjectName("kennzahl"); self.speicher_balken.setRange(0, 1000); self.speicher_balken.setTextVisible(False)
        self.speicher_balken.setFixedHeight(10)
        for w in (self.speicher_info, self.geladen_text):
            w.setWordWrap(True); w.setTextFormat(Qt.RichText)
        self.strom_text, self.verbindung_text = QLabel(""), QLabel("")
        for w in (self.strom_text, self.verbindung_text):
            w.setWordWrap(True); w.setTextFormat(Qt.RichText)
        for i, (titel, teile) in enumerate((("Arbeitsspeicher", (self.speicher_text, self.speicher_balken, self.speicher_info, self.geladen_text)),
                                            ("Strom und Wärme", (self.strom_text,)), ("Verbindung zu KAI", (self.verbindung_text,)))):
            box = QFrame(); box.setObjectName("kachel"); bv = QVBoxLayout(box); bv.setSpacing(4); bv.setContentsMargins(14, 10, 14, 12)
            k = QLabel(titel); k.setObjectName("gruppenkopf"); bv.addWidget(k)
            for t in teile:
                bv.addWidget(t)
            bv.addStretch(1); gm.addWidget(box, 0, i)
        gm.setColumnStretch(0, 3); gm.setColumnStretch(1, 2); gm.setColumnStretch(2, 3)
        lay.addWidget(mac)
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
        self._token_tabellen = (k1, self.je_tag, k2, self.je_art)   # ohne Aufträge mit Tokens ausgeblendet (0.1.32)
        erkl = QLabel(f"Hinein = Frage, mitgegebene KAI-Daten und Bilder; heraus = Antwort. Ein Token ist ungefähr ein Dreiviertel-Wort. "
                      f"Je Frage passen hinein und heraus zusammen höchstens {zahl(KONTEXT)} Tokens. Tokens/s = wie schnell das Modell "
                      f"die Antwort schreibt; das Lesen der Frage kommt davor.")
        erkl.setWordWrap(True); ton(erkl, "leise"); v3.addWidget(erkl)
        v3.addStretch(0); self._token_v3 = v3                    # Platzhalter: hält Hinweis und Erklärung oben, wenn die Tabellen fehlen
        self.reiter.addTab(s2, "Tokens")
        # Meldungen
        s3 = QWidget(); v4 = QVBoxLayout(s3); v4.setContentsMargins(0, 8, 0, 0)
        self.meldungen = QListWidget(); self.meldungen.setMinimumHeight(160); v4.addWidget(self.meldungen)
        self.reiter.addTab(s3, "Meldungen")
        # Alle Reiter gleich hoch (Peter 2026-12-03: „wenn … zwischen Token und Meldungen hin und her gewechselt wird, dann wird das
        # Bild kleiner und größer“): sonst richtet sich die Höhe nach dem gerade sichtbaren Reiter, und die scrollende Seite springt
        # bei jedem Wechsel (Meldungen war 32 px höher). Die Reiter füllen den Platz, den die Seite ihnen gibt, mindestens REITER_HOEHE.
        for s in (s1, s2, s3):
            s.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Ignored)
        self.reiter.setMinimumHeight(REITER_HOEHE)
        lay.addWidget(self.reiter, 1)

        self._anzahl = -1
        self.uhr = QTimer(self); self.uhr.timeout.connect(self.auffrischen); self.uhr.start(1000)
        lader.geaendert.connect(self.auffrischen)
        self.auffrischen()

    def meldung(self, text: str):
        self.meldungen.insertItem(0, f"{time.strftime('%H:%M:%S')}  {text}")
        while self.meldungen.count() > 100:
            self.meldungen.takeItem(self.meldungen.count() - 1)

    def _zeile(self, schluessel: str) -> tuple:
        if schluessel not in self._zeilen:
            w = QWidget(); v = QVBoxLayout(w); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(3)
            t = QLabel(""); t.setWordWrap(True); t.setTextFormat(Qt.RichText); v.addWidget(t)
            zb = QWidget(); hb = QHBoxLayout(zb); hb.setContentsMargins(14, 0, 0, 0); hb.setSpacing(8)
            b = QProgressBar(); b.setRange(0, KONTEXT); b.setTextVisible(False); b.setFixedHeight(8); b.setMaximumWidth(320)
            bt = QLabel(""); ton(bt, "leise"); hb.addWidget(b, 1); hb.addWidget(bt); hb.addStretch(1)
            v.addWidget(zb); self.laufend_lay.addWidget(w)
            self._zeilen[schluessel] = (w, t, b, bt, zb)
        return self._zeilen[schluessel]

    def laufend_zeigen(self):
        da = set()
        for k, e in list(self.protokoll.laufend.items()):
            da.add(k); w, t, b, bt, zb = self._zeile(k)
            frage = f" — „{html.escape(e['text'])}“" if e.get("text") else ""
            live = e.get("live") or {}
            zeile = f"● <b>{html.escape(e['von'])}</b> · {ART_NAME.get(e['art'], e['art'])}{frage} · seit {int(time.time() - e['seit'])} s"
            tokens = live_text(live)
            if tokens:
                u = ueblich_tempo(self.protokoll.erledigt, e.get("art"), e.get("modell"))
                if (live.get("aus") or 0) >= 30 and langsam(live.get("je_s"), u):
                    tokens += f" <span style='color:{farbe('gelb')}'>— langsamer als üblich ({u:.1f})</span>".replace(".", ",", 1)
                zeile += f"<br>&nbsp;&nbsp;&nbsp;{tokens}"
            t.setText(zeile)
            belegt = (live.get("ein") or 0) + (live.get("aus") or 0)
            zb.setVisible(belegt > 0)
            if belegt:
                anteil = belegt / KONTEXT
                b.setValue(min(belegt, KONTEXT)); ton(b, "rot" if anteil > 0.9 else ("gelb" if anteil > 0.75 else "gruen"))
                bt.setText(f"Frage {zahl(belegt)} von {zahl(KONTEXT)} Tokens ({anteil * 100:.0f} %)")
        for mid, st in list(self.lader.stand.items()):
            k = f"laden:{mid}"; da.add(k); w, t, b, bt, zb = self._zeile(k)
            name = (modelle.eintrag(mid) or {}).get("name", mid)
            t.setText(f"● {html.escape(name)} — {html.escape('wartet' if st.get('wartet') else st.get('text') or 'lädt …')}")
            zb.setVisible(False)
        for k in [k for k in self._zeilen if k not in da]:
            w = self._zeilen.pop(k)[0]; self.laufend_lay.removeWidget(w); w.deleteLater()
        self.laeuft.setVisible(not da)
        self.laeuft.setText(f"Nichts — {html.escape(self.stand_holen())}")

    def mac_zeigen(self):
        m = self.mac_holen() or {}
        g, b = m.get("gesamt"), m.get("belegt")
        if g and b:
            d = m.get("druck")
            self.speicher_text.setText(f"{gb(b)} von {gb(g)}")
            self.speicher_balken.setValue(int(1000 * min(b, g) / g)); self.speicher_balken.setVisible(True)
            ton(self.speicher_balken, "rot" if d == 4 else ("gelb" if d == 2 else "gruen"))
            druck = DRUCK_TEXT.get(d, "unbekannt")
            if d in (2, 4):
                druck = f"<span style='color:{farbe('rot' if d == 4 else 'gelb')}'>{druck} – der Mac lagert aus, alles wird langsamer</span>"
            swap = f" · ausgelagert {gb(m['swap'])}" if m.get("swap") else ""
            self.speicher_info.setText(f"Speicherdruck {druck}{swap}")
        else:
            self.speicher_text.setText("—"); self.speicher_balken.setVisible(False)
            self.speicher_info.setText("Wird gemessen, solange diese Seite offen ist (nur auf dem Mac).")
        pro = m.get("prozesse") or {}
        zeilen = []
        for x in m.get("geladen") or []:
            p = pro.get(x["pid"]) or {}
            teile = [f"<b>{html.escape(x['name'])}</b>", html.escape(x["rolle"])]
            if p.get("bytes"):
                teile.append(gb(p["bytes"]))
            if p.get("seit_s") is not None:
                teile.append(seit_text(p["seit_s"]))
            zeilen.append(" · ".join(teile))
        self.geladen_text.setText("Geladen:<br>" + "<br>".join(zeilen) if zeilen else "Kein Modell im Arbeitsspeicher.")
        st = m.get("strom") or {}
        teile = []
        if st.get("quelle") == "Akku":
            teile.append(f"<span style='color:{farbe('gelb')}'>Akku {st.get('prozent') or '?'} % – rechnet langsamer, "
                         f"Netzteil anschließen</span>")
        elif st.get("quelle") == "Netzteil":
            teile.append("Netzteil" + (f" · Akku {st['prozent']} %" if st.get("prozent") is not None else "")
                         + (" (lädt)" if st.get("laedt") else ""))
        else:
            teile.append("Stromquelle unbekannt")
        if st.get("sparmodus"):
            teile.append(f"<span style='color:{farbe('gelb')}'>Stromsparmodus an – der Mac rechnet gebremst</span>")
        w = m.get("waerme")
        wt = WAERME_TEXT.get(w, "unbekannt")
        if w in (2, 3):
            wt = f"<span style='color:{farbe('rot' if w == 3 else 'gelb')}'>{wt}</span>"
        teile.append(f"Wärme: {wt}")
        self.strom_text.setText("<br>".join(teile))
        zeilen = []
        for v in self.verbindungen_holen() or []:
            if not v.get("laeuft"):
                zeilen.append(f"<span style='color:{farbe('leise')}'>●</span> <b>{html.escape(v['name'])}</b> – Dienst aus"); continue
            if v.get("fehler"):
                seit = time.strftime("%H:%M", time.localtime(v["fehler_seit"])) if v.get("fehler_seit") else ""
                zeilen.append(f"<span style='color:{farbe('rot')}'>●</span> <b>{html.escape(v['name'])}</b> – getrennt"
                              + (f" seit {seit}" if seit else "") + f"<br>&nbsp;&nbsp;&nbsp;{html.escape(v['fehler'][:140])}")
                continue
            kontakt = f"zuletzt vor {int(time.time() - v['kontakt'])} s" if v.get("kontakt") else "verbindet …"
            offen = v.get("offen")
            wartet = "" if offen is None else (" · nichts wartet" if offen == 0 else f" · wartet in KAI: {offen} Auftrag" + ("" if offen == 1 else "e"))
            zeilen.append(f"<span style='color:{farbe('gruen')}'>●</span> <b>{html.escape(v['name'])}</b> – verbunden · {kontakt}{wartet}")
        self.verbindung_text.setText("<br>".join(zeilen) if zeilen else "Noch nicht mit KAI gekoppelt (Einstellungen → Geräte).")

    def auffrischen(self):
        self.laufend_zeigen()
        self.mac_zeigen()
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
        for i, u in tempo_markierungen(daten).items():          # deutlich langsamer als die Aufträge davor → gelb
            it = self.tabelle.item(i, 6)
            it.setForeground(QColor(farbe("gelb"))); it.setToolTip(f"Langsamer als üblich ({u:.1f} Tokens/s)".replace(".", ","))
        self.tokens_fuellen()

    def tokens_fuellen(self):
        u = token_uebersicht(self.protokoll.erledigt)
        g = u["gesamt"]
        self.gesamt.setText(f"Gespeichert: {zahl(g['anzahl'])} Aufträge mit Tokens · {zahl(g['ein'])} hinein · {zahl(g['aus'])} heraus · "
                            f"Rechenzeit {dauer_text(g['sekunden'])}" if g["anzahl"] else
                            "Noch keine Aufträge mit Tokens gespeichert. Tokens entstehen nur beim Chat und beim Lesen von Lieferscheinen; "
                            "Sprechen und Hören rechnen ohne Tokens.")
        for w in self._token_tabellen:
            w.setVisible(bool(g["anzahl"]))
        self._token_v3.setStretch(self._token_v3.count() - 1, 0 if g["anzahl"] else 1)
        zeilen_setzen(self.je_tag, [[tag_text(t["tag"]), zahl(t["anzahl"]), zahl(t["ein"]), zahl(t["aus"]), zahl(t["ein_schnitt"]),
                                     zahl(t["aus_schnitt"]), dauer_text(t["sekunden"]), tempo_text(t["je_s"])] for t in u["je_tag"]],
                      {1, 2, 3, 4, 5, 6, 7})
        zeilen_setzen(self.je_art, [[ART_NAME.get(a["art"], a["art"]), a["von"], zahl(a["anzahl"]), zahl(a["ein_schnitt"]), zahl(a["aus_schnitt"]),
                                     zahl(a["ein_max"]), dauer_text(a["sekunden"] / a["anzahl"]), tempo_text(a["je_s"])] for a in u["je_art"]],
                      {2, 3, 4, 5, 6, 7})
