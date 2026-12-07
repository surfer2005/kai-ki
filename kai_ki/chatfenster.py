"""Seite „Chat“ der App: Fragen direkt an das Modell auf diesem Mac — Antwort erscheint beim Schreiben. Eingabe wie in KAI:
ein abgerundetes Feld, links „+“ (Bild/PDF anhängen), rechts Mikrofon und Senden. Das Mikrofon nimmt mit Qt auf, erkannt wird
mit Whisper auf diesem Mac (derselbe Hörer wie für KAI). Das Antwort-Modell startet beim ersten Senden von selbst.

Ab 0.1.26 (Peter 2026-12-02): jedes Gespräch wird auf diesem Mac gespeichert (verlauf.py) und steht in der Seitenleiste
(gespraechsliste.py); oben steht ausdrücklich „Allgemeiner Chat · ohne KAI-Daten“ — Fragen mit KAI-Daten gehören in den KI-Chat
in KAI (Knopf daneben).

Ab 0.1.34 (Peter 2026-12-05, Klick-Dummy „Chat & Vorlesen“): EINE feste Stimme (Männerstimme · Qwen3-TTS, sprecher_wahl.py) — die
Leiste unten mit „Jede Antwort vorlesen“ und der Stimmenwahl ist entfallen. „Vorlesen“ steht unter JEDER Antwort (wie im KI-Chat in
KAI), noch einmal klicken hält an; daneben Modell und Dauer. Die Frage steht als Sprechblase rechts.

Ab 0.1.35 (Klick-Dummy „KAI KI“ Version 8): Antwortmodell, Vorlesen an/aus und Mikrofon an/aus stehen unter Einstellungen → Chat (die
Modellwahl ist aus dem Kopf des Chats dorthin gewandert). Ist „Stimme geladen halten“ (Einstellungen → Allgemein) aus, kommt beim
Vorlesen sofort „Die Stimme ist ausgeschaltet (Einstellungen → Allgemein).“ — es wird nichts geladen, keine Wartezeit."""
import base64
import html
import re
import subprocess
import tempfile
import threading
import time
from pathlib import Path

from PySide6.QtCore import QObject, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QIcon, QTextDocument
from PySide6.QtWidgets import (QApplication, QComboBox, QFileDialog, QFrame, QHBoxLayout, QLabel, QMenu, QPlainTextEdit, QTextBrowser,
                               QToolButton, QVBoxLayout, QWidget)

from . import verlauf
from .aussehen import farbe, symbol, ton
from .einstellungen import bezeichnung, verbindungen
from .engine import chat_nachrichten
from .gespraech import system_text, vorlese_text, wav_aus_pcm
from .gespraechsliste import GespraechsListe
from .seite import texterkennung, zu_png
from . import modelle

LEER = ("## Wie kann ich helfen?\n\n*Allgemeiner Chat mit der KI auf diesem Mac — ohne Netz und ohne KAI-Daten. "
        "Fragen zu Meldungen, Bordbüchern, Rechnungen … stellst du im KI-Chat in KAI (Knopf oben rechts). "
        "Das Modell startet beim ersten Senden von selbst (das erste Mal dauert etwas).*")
MARKIERUNG = "Allgemeiner Chat · nur auf diesem Mac · ohne KAI-Daten"
TITEL_FRAGE = ("Gib diesem Gespräch einen kurzen deutschen Titel aus höchstens sechs Wörtern. Antworte nur mit dem Titel, ohne "
               "Anführungszeichen.\n\nFrage: {frage}\n\nAntwort: {antwort}")


class ChatBote(QObject):
    text = Signal(str)
    fertig = Signal(str, str)        # Antwort, Fehler
    erkannt = Signal(str, str)       # Text, Fehler
    vorgelesen = Signal(int, str)    # Lauf des Vorlesens, Fehler (leer = fertig)
    hinweis = Signal(str)
    titel = Signal(str, str)         # Gesprächs-ID, Titel von der KI
    tokens = Signal(int, int, float)  # Tokens hinein, heraus, Sekunden (Aktivität)


class Eingabe(QPlainTextEdit):
    """Mehrzeilig, Enter sendet, Umschalt+Enter macht eine neue Zeile; wächst bis zu sechs Zeilen mit."""
    senden = Signal()

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Return, Qt.Key_Enter) and not (e.modifiers() & Qt.ShiftModifier):
            self.senden.emit(); return
        super().keyPressEvent(e)


def md_html(md: str) -> str:
    """Markdown → HTML-Stück (Qt: QTextDocument), für den Verlauf mit Sprechblasen."""
    d = QTextDocument(); d.setMarkdown(md or "")
    m = re.search(r"<body[^>]*>(.*)</body>", d.toHtml(), re.S)
    return m.group(1) if m else ""


def dauer_text(s) -> str:
    if s is None:
        return ""
    return f"{round(s)} s" if s < 60 else f"{round(s / 60)} min"


def verlauf_html(nachrichten: list, laufend: str | None = None, spricht: int | None = None, cache: dict | None = None,
                 vorlesen: bool = True) -> str:
    """Verlauf wie im Klick-Dummy: Frage als Sprechblase rechts, Antwort als Text, darunter „Vorlesen“ (Verweis vorlesen:<nr>; während
    des Sprechens „wird gesprochen …“; nur mit vorlesen=True — Einstellungen → Chat) mit Modell und Dauer. laufend = Antwort im
    Entstehen. cache: Markdown → HTML (spart Arbeit beim Schreiben)."""
    cache = {} if cache is None else cache

    def umwandeln(md: str) -> str:
        if md not in cache:
            cache[md] = md_html(md)
        return cache[md]
    teile = []
    for i, m in enumerate(nachrichten):
        if m["role"] == "user":
            anh = f"📎 {html.escape(m['anhang'])}<br>" if m.get("anhang") else ""
            text = html.escape(m["content"]).replace("\n", "<br>")
            teile.append(f'<table width="100%" cellspacing="0" cellpadding="0" style="margin-top:16px;margin-bottom:10px"><tr><td width="25%"></td>'
                         f'<td align="right"><table cellpadding="10" cellspacing="0" style="background-color:{farbe("primaer_weich")}">'
                         f'<tr><td>{anh}{text}</td></tr></table></td></tr></table>')
        elif m["role"] == "assistant":
            an = spricht == i
            info = " · ".join(x for x in (m.get("modell"), dauer_text(m.get("dauer_s"))) if x)
            teile.append(umwandeln(m["content"]))
            verweis = (f'<a href="vorlesen:{i}" style="color:{farbe("primaer")};text-decoration:none;font-weight:600">'
                       f'<img src="symbol:lautsprecher" width="15" height="15"> {"wird gesprochen …" if an else "Vorlesen"}</a>'
                       f'&nbsp;&nbsp;&nbsp;' if vorlesen else "")
            if verweis or info:
                teile.append(f'<p style="margin-top:4px;margin-bottom:10px">{verweis}'
                             + (f'<span style="color:{farbe("leise")};font-size:12px">{html.escape(info)}</span>' if info else "")
                             + "</p>")
    if laufend is not None:
        teile.append(md_html((laufend or "…") + " ▍"))
    return "\n".join(teile)


def rund(text: str, tip: str) -> QToolButton:
    b = QToolButton(); b.setText(text); b.setToolTip(tip); b.setFixedSize(34, 34); b.setCursor(Qt.PointingHandCursor)
    return b


class ChatFenster(QWidget):
    zu_modellen = Signal()                   # „Weitere … laden“ → Einstellungen → Modelle auf diesem Mac

    def __init__(self, engine_holen, hoerer_holen, sprecher_holen, cfg: dict, speichern, modelle_info=None, protokoll=None):
        super().__init__()
        self.engine_holen = engine_holen         # () → Engine (startet der Chat beim ersten Senden selbst)
        self.modelle_info = modelle_info or (lambda: [])   # () → [(Text, key, wählbar)] fürs Antwort-Modell
        self.protokoll = protokoll               # Aktivität (Chat auf diesem Mac mit Tokens)
        self._nr = 0
        self.hoerer_holen = hoerer_holen         # () → Hoerer (Whisper)
        self.sprecher_holen = sprecher_holen     # () → feste Stimme (SprecherWahl, Männerstimme · Qwen3-TTS)
        self.cfg, self.cfg_speichern = cfg, speichern
        self.abspielen = None                    # laufendes afplay
        self.spricht: int | None = None          # Nummer der Antwort, die gerade vorgelesen wird
        self._vorlese_lauf = 0                   # Zähler: ein Klick auf „anhalten“ verwirft einen noch laufenden Sprechauftrag
        self._html_cache: dict = {}
        self.nachrichten: list = []
        self.anhang: dict | None = None
        self.laeuft = False
        self.weiter = True
        self.aufnahme = None                     # (QAudioSource, QIODevice, bytearray, Format, Beginn)
        self.gid: str | None = None              # gespeichertes Gespräch (verlauf.py)
        self.bote = ChatBote(self)
        self.bote.text.connect(self.zeigen_laufend); self.bote.fertig.connect(self.antwort_fertig)
        self.bote.erkannt.connect(self.erkannt); self.bote.hinweis.connect(lambda t: self.hinweis.setText(t))
        self.bote.vorgelesen.connect(self.vorgelesen); self.bote.titel.connect(self.titel_bekommen)
        self.bote.tokens.connect(self.tokens_merken)

        # Gesprächsliste für die Seitenleiste (die App hängt sie unter die Seiten)
        self.liste = GespraechsListe()
        self.liste.oeffnen.connect(self.oeffnen); self.liste.neu.connect(self.neu)
        self.liste.geloescht.connect(lambda gid: gid == self.gid and self.neu(erzwingen=True))
        self.liste.umbenannt.connect(lambda gid, t: gid == self.gid and self.titel_zeigen(t))

        lay = QVBoxLayout(self)
        # Kopf: Titel des Gesprächs, darunter ausdrücklich „Allgemeiner Chat“; rechts der Weg zum KI-Chat in KAI
        kopf = QHBoxLayout(); kopf.setSpacing(10)
        kt = QVBoxLayout(); kt.setSpacing(0)
        self.titel = QLabel("Neuer Chat"); self.titel.setObjectName("chattitel")
        self.markierung = QLabel(MARKIERUNG); ton(self.markierung, "leise")
        self.markierung.setToolTip("Dieser Chat kennt keine Daten aus KAI und schickt nichts an KAI. Fragen zu Meldungen, Bordbüchern, "
                                   "Rechnungen … stellst du im KI-Chat in KAI — dort fragt KAI selbst ab und zeigt die Datenquelle.")
        kt.addWidget(self.titel); kt.addWidget(self.markierung)
        self.kai_knopf = QToolButton(); self.kai_knopf.setText("KI-Chat in KAI öffnen"); self.kai_knopf.setObjectName("kaiknopf")
        self.kai_knopf.setToolButtonStyle(Qt.ToolButtonTextBesideIcon); self.kai_knopf.setCursor(Qt.PointingHandCursor)
        self.kai_knopf.setToolTip("Fragen mit KAI-Daten: öffnet den KI-Chat in KAI im Browser"); self.kai_knopf.clicked.connect(self.kai_oeffnen)
        # Antwort-Modell des Chats (0.1.27): nur Geladenes; ein eigenes nur, wenn es neben dem KAI-Modell Platz hat. Ab 0.1.35 steht das
        # Feld unter Einstellungen → Chat (die App setzt es dort ein) — die Logik bleibt hier, beim Chat.
        self.modell_wahl = QComboBox(); self.modell_wahl.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.modell_wahl.setMinimumContentsLength(22); self.modell_wahl.view().setMinimumWidth(440)
        self.modell_wahl.setToolTip("Welches Modell im Chat (und im Heimnetz) antwortet. „Wie für KAI“ nimmt das Antwortmodell aus "
                                    "Einstellungen → KAI.")
        self.modell_wahl.activated.connect(self.modell_gewaehlt)
        # Zeile 1: Titel + KI-Chat in KAI; Zeile 2: „Allgemeiner Chat … ohne KAI-Daten“ (muss immer ganz zu lesen sein)
        kt.removeWidget(self.markierung)
        kopf.addLayout(kt, 1); kopf.addWidget(self.kai_knopf, 0, Qt.AlignVCenter)
        lay.addLayout(kopf)
        self.markierung.setWordWrap(True); self.markierung.setMinimumWidth(200)
        lay.addWidget(self.markierung)
        self.anzeige = QTextBrowser(); self.anzeige.setOpenExternalLinks(False); self.anzeige.setOpenLinks(False)
        self.anzeige.setObjectName("chatverlauf"); self.anzeige.anchorClicked.connect(self.verweis_geklickt)
        self.anzeige.setMarkdown(LEER)
        lay.addWidget(self.anzeige, 1)

        # Eingabefeld wie in KAI: abgerundet, + links, Mikrofon und Senden rechts
        self.feld = QFrame(); self.feld.setObjectName("feld")
        zeile = QHBoxLayout(self.feld); zeile.setContentsMargins(8, 5, 6, 5); zeile.setSpacing(6)
        self.plus = rund("+", "Bild oder PDF anhängen"); self.plus.clicked.connect(self.anhang_waehlen)
        self.eingabe = Eingabe(); self.eingabe.setPlaceholderText("Frage stellen …  ↵ zum Senden, ⇧↵ neue Zeile")
        self.eingabe.setFrameShape(QFrame.NoFrame); self.eingabe.senden.connect(self.senden)
        self.eingabe.textChanged.connect(self.hoehe_anpassen)
        self.aufnahme_text = QLabel(""); self.aufnahme_text.hide()
        self.mikro = rund("", "Frage sprechen (Mikrofon)"); self.mikro.setIconSize(QSize(18, 18)); self.mikro.clicked.connect(self.mikro_klick)
        self.mikro.setVisible(self.mikro_an())          # Einstellungen → Chat → Mikrofon (0.1.35)
        self.senden_knopf = rund("↑", "Senden"); self.senden_knopf.setObjectName("senden"); self.senden_knopf.clicked.connect(self.senden_oder_stopp)
        zeile.addWidget(self.plus, 0, Qt.AlignBottom); zeile.addWidget(self.eingabe, 1); zeile.addWidget(self.aufnahme_text, 1)
        zeile.addWidget(self.mikro, 0, Qt.AlignBottom); zeile.addWidget(self.senden_knopf, 0, Qt.AlignBottom)
        lay.addWidget(self.feld)
        self.hinweis = QLabel(""); ton(self.hinweis, "leise"); self.hinweis.setWordWrap(True)
        lay.addWidget(self.hinweis)
        # Vorlesen (0.1.34): keine Leiste unten mehr — „Vorlesen“ steht unter jeder Antwort im Verlauf (feste Stimme)
        self.auswahlen_fuellen(); self.symbole_auffrischen()
        self.stil(False); self.hoehe_anpassen()
        self.uhr = QTimer(self); self.uhr.timeout.connect(self.aufnahme_zeit)

    # ---------- Aussehen ----------
    def stil(self, rot: bool):
        """Eingabefeld wie in der Claude-App: abgerundete Karte, Farben aus dem aktuellen Modus (hell/dunkel)."""
        self._rot = rot
        rand = farbe("rot") if rot else farbe("linie_stark")
        self.feld.setStyleSheet(f"""
            QFrame#feld {{ border: 1px solid {rand}; border-radius: 22px; background: {farbe('flaeche')}; }}
            QPlainTextEdit {{ background: transparent; border: none; font-size: 14px; color: {farbe('text')}; }}
            QToolButton {{ border: none; border-radius: 17px; font-size: 17px; background: transparent; color: {farbe('leise')}; }}
            QToolButton:hover {{ background: {farbe('flaeche2')}; }}
            QToolButton#senden {{ background: {farbe('primaer')}; color: {farbe('primaer_text')}; font-weight: bold; }}
            QToolButton#senden:disabled {{ background: {farbe('primaer_weich')}; color: {farbe('blass')}; }}
            QToolButton#rot {{ background: {farbe('rot')}; color: {farbe('flaeche')}; }}
        """)

    def aussehen_auffrischen(self):
        """Nach dem Umschalten Hell/Dunkel: Eingabefeld, Symbole und Verlauf (Sprechblasen) neu einfärben."""
        self.stil(getattr(self, "_rot", False)); self.symbole_auffrischen(); self.liste.symbole_auffrischen()
        if not self.laeuft:
            self.verlauf_zeigen(unten=False)

    def symbole_auffrischen(self):
        self.mikro.setIcon(QIcon() if self.aufnahme else symbol("mikro", "leise", 18))
        self.kai_knopf.setIcon(symbol("extern", "primaer", 14))
        self.kai_knopf.setVisible(bool(verbindungen(self.cfg)))
        # Lautsprecher für „Vorlesen“ unter den Antworten (Bild im Verlauf, in der Farbe des Modus)
        self._lautsprecher = symbol("lautsprecher", "primaer", 15).pixmap(30, 30).toImage()

    def verlauf_zeigen(self, laufend: str | None = None, unten: bool = True):
        """Verlauf (Sprechblasen, „Vorlesen“ unter jeder Antwort) bzw. der Leertext."""
        sb = self.anzeige.verticalScrollBar(); stand = sb.value()
        if not self.nachrichten and laufend is None:
            self.anzeige.setMarkdown(LEER)
        else:
            self.anzeige.document().addResource(QTextDocument.ImageResource, QUrl("symbol:lautsprecher"), self._lautsprecher)
            self.anzeige.setHtml(verlauf_html(self.nachrichten, laufend, self.spricht, self._html_cache, vorlesen=self.vorlesen_an()))
        sb.setValue(sb.maximum() if unten else stand)

    def hoehe_anpassen(self):
        zeilen = max(1, min(6, int(self.eingabe.document().size().height())))
        h = int(self.eingabe.fontMetrics().lineSpacing() * zeilen + 14)
        self.eingabe.setFixedHeight(max(34, h))
        self.senden_knopf.setEnabled(self.laeuft or bool(self.eingabe.toPlainText().strip() or self.anhang))

    # ---------- Gespräch ----------
    def neu(self, erzwingen: bool = False):
        if self.laeuft and not erzwingen:
            self.hinweis.setText("Erst die laufende Antwort abwarten oder stoppen (■)."); return
        self.vorlesen_anhalten()
        self.nachrichten = []; self.anhang = None; self.hinweis.setText(""); self.gid = None
        self.verlauf_zeigen(); self.titel_zeigen("Neuer Chat"); self.liste.aktualisieren(None)
        self.eingabe.setFocus()

    def oeffnen(self, gid: str):
        """Gespeichertes Gespräch aus der Seitenleiste öffnen — weiterschreiben geht wie gewohnt."""
        if self.laeuft:
            self.hinweis.setText("Erst die laufende Antwort abwarten oder stoppen (■)."); self.liste.aktualisieren(self.gid); return
        g = verlauf.laden(gid)
        if not g:
            self.hinweis.setText("Chat nicht gefunden."); self.liste.aktualisieren(); return
        self.vorlesen_anhalten()
        self.gid = gid; self.nachrichten = list(g.get("nachrichten") or []); self.anhang = None; self.hinweis.setText("")
        self.titel_zeigen(g.get("titel") or "Chat")
        self.verlauf_zeigen()
        self.liste.aktualisieren(gid); self.eingabe.setFocus()

    def titel_zeigen(self, t: str):
        self.titel.setText(t); self.titel.setToolTip(t)

    def ablegen(self):
        """Gespräch auf diesem Mac speichern (nach der Frage und nach jeder Antwort)."""
        try:
            alt = verlauf.laden(self.gid) if self.gid else None
            g = verlauf.speichern({"id": self.gid or verlauf.neue_id(), "titel": (alt or {}).get("titel"),
                                   "angelegt": (alt or {}).get("angelegt") or verlauf.jetzt(), "nachrichten": self.nachrichten})
            self.gid = g["id"]; self.titel_zeigen(g["titel"]); self.liste.aktualisieren(self.gid)
        except OSError as e:
            self.hinweis.setText(f"Gespräch konnte nicht gespeichert werden: {e}")

    def titel_von_ki(self, engine, gid: str, frage: str, antwort: str):
        """Nach der ersten Antwort: kurzer Titel von der KI (im Hintergrund; schlägt es fehl, bleibt der Anfang der Frage)."""
        def los():
            try:
                n = [{"role": "user", "content": TITEL_FRAGE.format(frage=frage[:600], antwort=antwort[:600])}]
                t, _e, _a = engine.chat(n, 30, 0.2)
                t = verlauf.titel_saeubern(t)
                if t:
                    self.bote.titel.emit(gid, t)
            except Exception:  # noqa: BLE001 — Titel ist nur Komfort
                pass
        threading.Thread(target=los, daemon=True).start()

    def titel_bekommen(self, gid: str, titel: str):
        g = verlauf.laden(gid)
        if not g or g.get("titel") != verlauf.titel_vorlaeufig(next((m["content"] for m in g.get("nachrichten", []) if m["role"] == "user"), "")):
            return                                    # inzwischen von Hand umbenannt → nicht überschreiben
        verlauf.umbenennen(gid, titel); self.liste.aktualisieren()
        if gid == self.gid:
            self.titel_zeigen(titel)

    def kai_oeffnen(self):
        """KI-Chat in KAI im Browser öffnen — bei mehreren gekoppelten KAI (Test, Produktion) zur Auswahl."""
        vs = verbindungen(self.cfg)
        ziel = lambda v: QDesktopServices.openUrl(QUrl(v["kai_url"].rstrip("/") + "/#ki_chat"))  # noqa: E731
        if len(vs) == 1:
            ziel(vs[0]); return
        m = QMenu(self)
        for v in vs:
            m.addAction(f"{bezeichnung(v['kai_url'])} – {v['kai_url']}", lambda v=v: ziel(v))
        m.exec(self.kai_knopf.mapToGlobal(self.kai_knopf.rect().bottomLeft()))

    def anhang_waehlen(self):
        pfad, _ = QFileDialog.getOpenFileName(self, "Bild oder PDF anhängen", str(Path.home()), "Bilder und PDF (*.png *.jpg *.jpeg *.webp *.pdf)")
        if not pfad:
            return
        p = Path(pfad)
        mime = "application/pdf" if p.suffix.lower() == ".pdf" else "image/png" if p.suffix.lower() == ".png" else "image/jpeg"
        self.anhang = {"name": p.name, "data": base64.b64encode(p.read_bytes()).decode(), "mime": mime}
        self.hinweis.setText(f"📎 {p.name} (bei PDF die erste Seite)"); self.hoehe_anpassen()

    def senden_oder_stopp(self):
        if self.laeuft:
            self.weiter = False
        else:
            self.senden()

    def senden(self):
        text = self.eingabe.toPlainText().strip()
        if self.laeuft or self.aufnahme or (not text and not self.anhang):
            return
        engine = self.engine_holen()
        if not engine:
            self.hinweis.setText("Kein Antwort-Modell auf dem Mac — unter „Weitere Modelle laden …“ eines laden."); return
        if not engine.bereit() and not modelle.auf_dem_mac(f"llm:{engine.modell_key}"):
            self.hinweis.setText(f"{engine.modell_name} liegt noch nicht auf dem Mac — es lädt unter Einstellungen → Modelle "
                                 "(Stand in der Aktivität)."); return
        frage = {"role": "user", "content": text or "Was steht in diesem Anhang? Fasse das Wichtigste zusammen."}
        if self.anhang:
            frage["anhang"] = self.anhang["name"]; frage["seiten"] = [{"data": self.anhang["data"], "mime": self.anhang["mime"]}]
        self.nachrichten.append(frage); self.ablegen()
        self.anhang = None; self.eingabe.clear(); self.hinweis.setText("")
        self.laeuft, self.weiter = True, True
        self.senden_knopf.setText("■"); self.senden_knopf.setToolTip("Antwort stoppen"); self.senden_knopf.setEnabled(True)
        self.plus.setEnabled(False); self.mikro.setEnabled(False)
        self.zeigen_laufend("")
        self._nr += 1; self._schluessel = f"mac:{self._nr}"; self._beginn = time.time(); self._modell = getattr(engine, "modell_key", None)
        self._modell_name = str(getattr(engine, "modell_name", "") or "").replace(" (empfohlen)", "") or None
        if self.protokoll:
            self.protokoll.begonnen(self._schluessel, "Chat (Mac)", "chat_mac", frage["content"][:80], getattr(engine, "modell_key", None))
        threading.Thread(target=self._rechnen, args=(engine,), daemon=True).start()

    def _rechnen(self, engine):
        letzt = [0.0]

        def beim_schreiben(t: str) -> bool:
            if time.time() - letzt[0] > 0.08:
                letzt[0] = time.time(); self.bote.text.emit(t)
            return self.weiter
        try:
            if not engine.bereit():                   # erstes Senden: Modell starten (Stand im Hinweis)
                self.bote.hinweis.emit(f"{engine.modell_name} wird gestartet …")
                engine.starten(fortschritt=lambda t, _p: self.bote.hinweis.emit(t))
                self.bote.hinweis.emit("")
            # Anhänge nur an der jüngsten Frage mit Anhang mitschicken (Kontext des Modells ist klein)
            verlauf = [{"role": "system", "content": system_text()}]
            letzte_mit = max((i for i, m in enumerate(self.nachrichten) if m.get("seiten")), default=-1)
            for i, m in enumerate(self.nachrichten[-12:], start=max(0, len(self.nachrichten) - 12)):
                e = {"role": m["role"], "content": m["content"]}
                if i == letzte_mit:
                    e["seiten"] = m["seiten"]
                verlauf.append(e)
            n = chat_nachrichten(verlauf, bild=lambda s: zu_png(s["data"], s.get("mime", "image/jpeg")), ocr=texterkennung)
            schluessel = self._schluessel

            def zaehler(live: dict) -> None:            # Tokens live in der Aktivität (0.1.30)
                self._live = live
                if self.protokoll and schluessel:
                    self.protokoll.zaehlen(schluessel, live)
            text, ein, aus = engine.chat(n, 1500, 0.4, beim_schreiben, zaehler=zaehler)
            self.bote.tokens.emit(int(ein or 0), int(aus or 0), time.time() - self._beginn)
            self.bote.fertig.emit(text, "")
        except Exception as e:  # noqa: BLE001
            self.bote.fertig.emit("", str(e))

    def zeigen_laufend(self, t: str):
        self.verlauf_zeigen(t)

    def tokens_merken(self, ein: int, aus: int, sek: float):
        self._tokens = (ein, aus, sek)

    def antwort_fertig(self, text: str, fehler: str):
        if self.protokoll and getattr(self, "_schluessel", None):
            ein, aus, sek = getattr(self, "_tokens", None) or (0, 0, time.time() - self._beginn)
            self.protokoll.beendet(self._schluessel, {"von": "Chat (Mac)", "art": "chat_mac", "ok": not fehler, "dauer_s": sek,
                                                      "tokens_ein": ein, "tokens_aus": aus, "fehler": fehler, "gestoppt": not self.weiter,
                                                      "je_s": (getattr(self, "_live", None) or {}).get("je_s"),
                                                      "modell": getattr(self, "_modell", None)})
            self._tokens_zuletzt = (ein, aus, sek)
            self._schluessel = None; self._tokens = None; self._live = None
        if fehler:
            self.hinweis.setText(f"Fehler: {fehler}")
        if text.strip():
            ein, aus, sek = (getattr(self, "_tokens_zuletzt", None) or getattr(self, "_tokens", None)
                             or (0, 0, time.time() - getattr(self, "_beginn", time.time())))
            self.nachrichten.append({"role": "assistant", "content": text.strip() + ("" if self.weiter else " …"),
                                     "modell": getattr(self, "_modell_name", None), "dauer_s": sek})
            erste = sum(1 for m in self.nachrichten if m["role"] == "assistant") == 1
            self.ablegen()
            engine = self.engine_holen()
            if erste and engine and self.gid:
                self.titel_von_ki(engine, self.gid, self.nachrichten[0]["content"], text.strip())
        self.laeuft = False; self._tokens_zuletzt = None; self._tokens = None
        self.senden_knopf.setText("↑"); self.senden_knopf.setToolTip("Senden"); self.plus.setEnabled(True); self.mikro.setEnabled(True)
        self.verlauf_zeigen()
        self.hoehe_anpassen(); self.eingabe.setFocus()

    # ---------- Antwort-Modell ----------
    WEITERE = "__laden"

    def auswahlen_fuellen(self):
        """Antwort-Modell: nur, was auf dem Mac liegt (Peter 2026-12-02), als letzter Eintrag „Weitere … laden“."""
        self.modell_wahl.blockSignals(True); self.modell_wahl.clear()
        for text, key, ok in self.modelle_info():
            self.modell_wahl.addItem(text, key)
            if not ok:
                self.modell_wahl.model().item(self.modell_wahl.count() - 1).setEnabled(False)
        self.modell_wahl.addItem("Weitere Modelle laden …", self.WEITERE)
        i = self.modell_wahl.findData(self.cfg.get("chat_modell") or "")
        self.modell_wahl.setCurrentIndex(i if i >= 0 and self.modell_wahl.model().item(i).isEnabled() else 0)
        self.modell_wahl.blockSignals(False)

    def modell_gewaehlt(self):
        if self.modell_wahl.currentData() == self.WEITERE:
            self.auswahlen_fuellen(); self.zu_modellen.emit(); return
        self.cfg["chat_modell"] = self.modell_wahl.currentData() or None; self.cfg_speichern(self.cfg)

    # ---------- Einstellungen → Chat (0.1.35) ----------
    def vorlesen_an(self) -> bool:
        return self.cfg.get("chat_vorlesen", True) is not False

    def mikro_an(self) -> bool:
        return self.cfg.get("chat_mikro", True) is not False

    def einstellungen_neu(self) -> None:
        """Nach dem Umschalten unter Einstellungen → Chat: Mikrofon-Knopf und „Vorlesen“ unter den Antworten."""
        if not self.mikro_an() and self.aufnahme:
            self.aufnahme_beenden()
        self.mikro.setVisible(self.mikro_an())
        if not self.vorlesen_an():
            self.vorlesen_anhalten(neu_zeigen=False)
        if not self.laeuft:
            self.verlauf_zeigen(unten=False)

    # ---------- Vorlesen (feste Stimme, unter jeder Antwort) ----------
    def verweis_geklickt(self, url: QUrl):
        """Klick im Verlauf: „vorlesen:<nr>“ liest diese Antwort vor bzw. hält an, wenn sie gerade gesprochen wird."""
        if url.scheme() != "vorlesen":
            if url.scheme() in ("http", "https"):
                QDesktopServices.openUrl(url)
            return
        try:
            nr = int(url.path())
        except ValueError:
            return
        if self.spricht == nr:
            self.vorlesen_anhalten()
        else:
            self.vorlesen_nr(nr)

    def vorlesen_nr(self, nr: int):
        if not 0 <= nr < len(self.nachrichten) or self.nachrichten[nr]["role"] != "assistant" or not self.vorlesen_an():
            return
        self.vorlesen_anhalten(neu_zeigen=False)
        from .sprecher_wahl import AUS_TEXT, vorladen_an
        if not vorladen_an(self.cfg):                   # „Stimme geladen halten“ aus → sofort die Meldung, nichts laden (Variante B)
            self.hinweis.setText(AUS_TEXT)
            if not self.laeuft:
                self.verlauf_zeigen(unten=False)
            return
        self.spricht = nr; self._vorlese_lauf += 1
        self.hinweis.setText("")
        if not self.laeuft:
            self.verlauf_zeigen(unten=False)
        threading.Thread(target=self._sprechen, args=(vorlese_text(self.nachrichten[nr]["content"]), self._vorlese_lauf), daemon=True).start()

    def _afplay(self, wav: bytes, lauf: int) -> None:
        """Ein Stück abspielen (macOS afplay) — kehrt nach dem Ende zurück; angehalten → sofort."""
        if lauf != self._vorlese_lauf:
            return
        datei = Path(tempfile.mkstemp(suffix=".wav")[1]); datei.write_bytes(wav)
        try:
            self.abspielen = subprocess.Popen(["afplay", str(datei)])
            self.abspielen.wait()
        finally:
            datei.unlink(missing_ok=True)

    def vorlesen_anhalten(self, neu_zeigen: bool = True):
        """Noch einmal geklickt (oder anderes Gespräch): Abspielen beenden, ein noch laufender Sprechauftrag wird nicht mehr abgespielt."""
        self._vorlese_lauf += 1
        if self.abspielen and self.abspielen.poll() is None:
            self.abspielen.terminate()
        war = self.spricht is not None
        self.spricht = None
        if war and neu_zeigen and not self.laeuft:
            self.verlauf_zeigen(unten=False)

    def _sprechen(self, text: str, lauf: int):
        """Satz für Satz (0.1.37): der erste Satz wird gesprochen, während der nächste schon berechnet wird — der erste Ton kommt nach
        wenigen Sekunden statt nach der ganzen Antwort. „Anhalten“ verwirft, was noch nicht gesprochen ist. In der Aktivität stehen
        Laden (falls), Zeit bis zum ersten Ton und Gesamtdauer."""
        from .vorlesen import satzweise, vorlese_stuecke
        sp = self.sprecher_holen()
        stuecke = vorlese_stuecke(text)
        weg = lambda: lauf != self._vorlese_lauf            # noqa: E731
        schluessel = f"vorlesen-mac-{lauf}"
        if self.protokoll:
            self.protokoll.begonnen(schluessel, "Chat (Mac)", "vorlesen_mac", text[:80])

        def erzeugen(stueck: str, messung: dict) -> bytes:
            wav, _sek = sp.sprechen(stueck, "de", fortschritt=lambda t: self.bote.hinweis.emit(t), zweck="vorlesen", messung=messung)
            return wav

        def abspielen(wav: bytes) -> None:
            self.bote.hinweis.emit("")
            self._afplay(wav, lauf)
        try:
            r = satzweise(stuecke, erzeugen, abspielen, abgebrochen=weg)
        except Exception as e:  # noqa: BLE001
            r = {"ok": False, "fehler": str(e), "gestoppt": False, "dauer_s": 0}
        if self.protokoll:
            self.protokoll.beendet(schluessel, {"von": "Chat (Mac)", "art": "vorlesen_mac", "ok": r["ok"], "dauer_s": r.get("dauer_s"),
                                                "fehler": r.get("fehler"), "gestoppt": r.get("gestoppt"), "laden_s": r.get("laden_s"),
                                                "erster_ton_s": r.get("erster_ton_s"), "stuecke": r.get("stuecke")})
        self.bote.vorgelesen.emit(lauf, "" if r["ok"] else r["fehler"])

    def vorgelesen(self, lauf: int, fehler: str):
        if lauf != self._vorlese_lauf:
            return
        self.spricht = None
        if fehler:
            self.hinweis.setText(f"Vorlesen fehlgeschlagen: {fehler}")
        if not self.laeuft:
            self.verlauf_zeigen(unten=False)

    # ---------- Mikrofon ----------
    def mikro_klick(self):
        if self.aufnahme:
            self.aufnahme_beenden()
        else:
            # macOS fragt einmal nach der Freigabe; ohne sie kommt nur Stille
            try:
                from PySide6.QtCore import QMicrophonePermission
                app = QApplication.instance(); erlaubnis = QMicrophonePermission()
                stand = app.checkPermission(erlaubnis)
                if stand == Qt.PermissionStatus.Undetermined:
                    app.requestPermission(erlaubnis, self, lambda *_: self.aufnahme_starten()); return
                if stand == Qt.PermissionStatus.Denied:
                    self.hinweis.setText("Das Mikrofon ist für KAI KI nicht freigegeben — Systemeinstellungen → Datenschutz & Sicherheit → Mikrofon."); return
            except Exception:  # noqa: BLE001 — ältere Qt ohne Rechte-Abfrage: einfach versuchen
                pass
            self.aufnahme_starten()

    def aufnahme_starten(self):
        from PySide6.QtMultimedia import QAudioFormat, QAudioSource, QMediaDevices
        geraet = QMediaDevices.defaultAudioInput()
        if geraet.isNull():
            self.hinweis.setText("Kein Mikrofon gefunden."); return
        fmt = QAudioFormat(); fmt.setSampleRate(16000); fmt.setChannelCount(1); fmt.setSampleFormat(QAudioFormat.SampleFormat.Int16)
        if not geraet.isFormatSupported(fmt):
            fmt = geraet.preferredFormat()
        quelle = QAudioSource(geraet, fmt, self); daten = bytearray()
        io = quelle.start()
        io.readyRead.connect(lambda: daten.extend(io.readAll().data()))
        self.aufnahme = (quelle, io, daten, fmt, time.time())
        self.mikro.setText("■"); self.mikro.setIcon(QIcon()); self.mikro.setObjectName("rot"); self.mikro.setToolTip("Aufnahme beenden"); self.stil(True)
        self.eingabe.hide(); self.aufnahme_text.show(); self.aufnahme_zeit(); self.uhr.start(250)
        self.hinweis.setText("Fertig gesprochen? Auf ■ klicken. Erkannt wird auf diesem Mac (Whisper); der Text kommt zum Prüfen ins Feld.")

    def aufnahme_zeit(self):
        if self.aufnahme:
            s = int(time.time() - self.aufnahme[4])
            self.aufnahme_text.setText(f"<span style='color:{farbe('rot')}'>●</span> Aufnahme {s} s — sprich deine Frage")
            if s >= 120:
                self.aufnahme_beenden()

    def aufnahme_beenden(self):
        quelle, io, daten, fmt, _ = self.aufnahme
        try:
            daten.extend(io.readAll().data())
        except Exception:  # noqa: BLE001
            pass
        quelle.stop(); self.uhr.stop(); self.aufnahme = None
        self.mikro.setText(""); self.mikro.setIcon(symbol("mikro", "leise", 18)); self.mikro.setObjectName(""); self.mikro.setToolTip("Frage sprechen (Mikrofon)"); self.stil(False)
        from PySide6.QtMultimedia import QAudioFormat
        gleit = fmt.sampleFormat() == QAudioFormat.SampleFormat.Float
        wav = wav_aus_pcm(bytes(daten), fmt.sampleRate(), fmt.channelCount(), gleit)
        if len(wav) < 44 + fmt.sampleRate():          # unter ~0,5 s: nichts zu erkennen
            self.eingabe.show(); self.aufnahme_text.hide(); self.hinweis.setText(""); return
        self.aufnahme_text.setText("erkenne Sprache …"); self.mikro.setEnabled(False); self.senden_knopf.setEnabled(False)
        threading.Thread(target=self._erkennen, args=(wav,), daemon=True).start()

    def _erkennen(self, wav: bytes):
        try:
            text = self.hoerer_holen().hoeren(wav, "de", fortschritt=lambda t: self.bote.hinweis.emit(t))
            self.bote.erkannt.emit(text, "")
        except Exception as e:  # noqa: BLE001
            self.bote.erkannt.emit("", str(e))

    def erkannt(self, text: str, fehler: str):
        self.aufnahme_text.hide(); self.eingabe.show(); self.mikro.setEnabled(True)
        self.hinweis.setText(f"Fehler bei der Spracherkennung: {fehler}" if fehler else "")
        if text.strip():
            alt = self.eingabe.toPlainText().strip()
            self.eingabe.setPlainText(f"{alt} {text.strip()}" if alt else text.strip())
            c = self.eingabe.textCursor(); c.movePosition(c.MoveOperation.End); self.eingabe.setTextCursor(c)
        self.hoehe_anpassen(); self.eingabe.setFocus()
