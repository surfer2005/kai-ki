"""Reiter „Chat“ der App: Fragen direkt an das Modell auf diesem Mac — Antwort erscheint beim Schreiben. Eingabe wie in KAI:
ein abgerundetes Feld, links „+“ (Bild/PDF anhängen), rechts Mikrofon und Senden. Das Mikrofon nimmt mit Qt auf, erkannt wird
mit Whisper auf diesem Mac (derselbe Hörer wie für KAI). „Vorlesen“ spricht Antworten mit der unten gewählten Stimme (Qwen3-TTS
oder Chatterbox, dieselben Sprecher wie für KAI) und spielt sie mit afplay ab. Braucht das laufende Modell („Starten“ im Reiter
Gerät).

Ab 0.1.26 (Peter 2026-12-02): jedes Gespräch wird auf diesem Mac gespeichert (verlauf.py) und steht in der Seitenleiste
(gespraechsliste.py); oben steht ausdrücklich „Allgemeiner Chat · ohne KAI-Daten“ — Fragen mit KAI-Daten gehören in den KI-Chat
in KAI (Knopf daneben). Die Stimme für „Vorlesen“ wählt der Chat selbst; die Karte „Gerät → Sprechen“ ist die Grundeinstellung
für Sprechaufträge aus KAI."""
import base64
import subprocess
import tempfile
import threading
import time
from pathlib import Path

from PySide6.QtCore import QObject, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QIcon
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QFileDialog, QFrame, QHBoxLayout, QLabel, QMenu, QPlainTextEdit,
                               QPushButton, QStyle, QStyleOptionComboBox, QStylePainter, QTextBrowser, QToolButton, QVBoxLayout,
                               QWidget)

from . import verlauf
from .aussehen import farbe, symbol, ton
from .einstellungen import bezeichnung, verbindungen
from .engine import chat_nachrichten
from .gespraech import system_text, verlauf_markdown, vorlese_text, wav_aus_pcm
from .gespraechsliste import GespraechsListe
from .seite import texterkennung, zu_png
from . import modelle
from .sprecher_wahl import CHAT_STIMMEN, chat_stimme, chat_stimme_name, chat_stimme_vorgabe, stimme_da

LEER = ("## Wie kann ich helfen?\n\n*Allgemeiner Chat mit der KI auf diesem Mac — ohne Netz und ohne KAI-Daten. "
        "Fragen zu Meldungen, Bordbüchern, Rechnungen … stellst du im KI-Chat in KAI (Knopf oben rechts). "
        "Das Modell vorher unter „Gerät“ starten.*")
MARKIERUNG = "Allgemeiner Chat · nur auf diesem Mac · ohne KAI-Daten"
TITEL_FRAGE = ("Gib diesem Gespräch einen kurzen deutschen Titel aus höchstens sechs Wörtern. Antworte nur mit dem Titel, ohne "
               "Anführungszeichen.\n\nFrage: {frage}\n\nAntwort: {antwort}")


class ChatBote(QObject):
    text = Signal(str)
    fertig = Signal(str, str)        # Antwort, Fehler
    erkannt = Signal(str, str)       # Text, Fehler
    vorgelesen = Signal(str)         # Fehler (leer = fertig)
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


KURZ = Qt.UserRole + 1


class StimmenWahl(QComboBox):
    """Auswahl „Stimme“: aufgeklappt mit Hinweis, was noch geladen wird; zugeklappt nur der kurze Name."""

    def paintEvent(self, _e):
        p = QStylePainter(self); opt = QStyleOptionComboBox(); self.initStyleOption(opt)
        kurz = self.currentData(KURZ)
        if kurz:
            opt.currentText = kurz
        p.drawComplexControl(QStyle.CC_ComboBox, opt); p.drawControl(QStyle.CE_ComboBoxLabel, opt)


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
        self.sprecher_holen = sprecher_holen     # () → Sprecher (Chatterbox)
        self.cfg, self.cfg_speichern = cfg, speichern
        self.abspielen = None                    # laufendes afplay
        self.nachrichten: list = []
        self.anhang: dict | None = None
        self.laeuft = False
        self.weiter = True
        self.aufnahme = None                     # (QAudioSource, QIODevice, bytearray, Format, Beginn)
        self.gid: str | None = None              # gespeichertes Gespräch (verlauf.py)
        self.bote = ChatBote()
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
        self.titel = QLabel("Neues Gespräch"); self.titel.setObjectName("chattitel")
        self.markierung = QLabel(MARKIERUNG); ton(self.markierung, "leise")
        self.markierung.setToolTip("Dieser Chat kennt keine Daten aus KAI und schickt nichts an KAI. Fragen zu Meldungen, Bordbüchern, "
                                   "Rechnungen … stellst du im KI-Chat in KAI — dort fragt KAI selbst ab und zeigt die Datenquelle.")
        kt.addWidget(self.titel); kt.addWidget(self.markierung)
        self.kai_knopf = QToolButton(); self.kai_knopf.setText("KI-Chat in KAI öffnen"); self.kai_knopf.setObjectName("kaiknopf")
        self.kai_knopf.setToolButtonStyle(Qt.ToolButtonTextBesideIcon); self.kai_knopf.setCursor(Qt.PointingHandCursor)
        self.kai_knopf.setToolTip("Fragen mit KAI-Daten: öffnet den KI-Chat in KAI im Browser"); self.kai_knopf.clicked.connect(self.kai_oeffnen)
        # Antwort-Modell des Chats (0.1.27): nur Geladenes; ein eigenes nur, wenn es neben dem KAI-Modell Platz hat
        ml = QLabel("Antwort-Modell"); ton(ml, "leise")
        self.modell_wahl = QComboBox(); self.modell_wahl.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.modell_wahl.setMinimumContentsLength(22); self.modell_wahl.view().setMinimumWidth(440)
        self.modell_wahl.setToolTip("Welches Modell im Chat antwortet. „Wie KAI-Dienst“ nimmt das Modell aus Einstellungen → KAI-Dienst.")
        self.modell_wahl.activated.connect(self.modell_gewaehlt)
        # Zeile 1: Titel + KI-Chat in KAI; Zeile 2: „Allgemeiner Chat … ohne KAI-Daten“ (muss immer ganz zu lesen sein) + Antwort-Modell
        kt.removeWidget(self.markierung)
        kopf.addLayout(kt, 1); kopf.addWidget(self.kai_knopf, 0, Qt.AlignVCenter)
        lay.addLayout(kopf)
        z2 = QHBoxLayout(); z2.setSpacing(8)
        self.markierung.setWordWrap(True); self.markierung.setMinimumWidth(200)
        z2.addWidget(self.markierung, 1); z2.addWidget(ml, 0, Qt.AlignVCenter); z2.addWidget(self.modell_wahl, 0, Qt.AlignVCenter)
        lay.addLayout(z2)
        self.anzeige = QTextBrowser(); self.anzeige.setOpenExternalLinks(False); self.anzeige.setObjectName("chatverlauf")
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
        self.senden_knopf = rund("↑", "Senden"); self.senden_knopf.setObjectName("senden"); self.senden_knopf.clicked.connect(self.senden_oder_stopp)
        zeile.addWidget(self.plus, 0, Qt.AlignBottom); zeile.addWidget(self.eingabe, 1); zeile.addWidget(self.aufnahme_text, 1)
        zeile.addWidget(self.mikro, 0, Qt.AlignBottom); zeile.addWidget(self.senden_knopf, 0, Qt.AlignBottom)
        lay.addWidget(self.feld)
        self.hinweis = QLabel(""); ton(self.hinweis, "leise"); self.hinweis.setWordWrap(True)
        lay.addWidget(self.hinweis)
        # Vorlesen (Peter 2026-12-02): letzte Antwort vorlesen, jede Antwort automatisch, Stimme wählen — eigene Wahl des Chats
        vz = QHBoxLayout(); vz.setSpacing(8)
        self.vorlesen_knopf = QPushButton("Vorlesen"); self.vorlesen_knopf.setToolTip("Letzte Antwort vorlesen (noch einmal klicken hält an)")
        self.vorlesen_knopf.setIconSize(QSize(16, 16)); self.vorlesen_knopf.clicked.connect(self.vorlesen_klick)
        self.auto_vorlesen = QCheckBox("Jede Antwort vorlesen"); self.auto_vorlesen.setChecked(bool(self.cfg.get("chat_vorlesen")))
        self.auto_vorlesen.toggled.connect(lambda an: (self.cfg.__setitem__("chat_vorlesen", an), self.cfg_speichern(self.cfg)))
        sl = QLabel("Stimme"); ton(sl, "leise")
        self.stimme_wahl = StimmenWahl(); self.stimme_wahl.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.stimme_wahl.setMinimumContentsLength(24); self.stimme_wahl.view().setMinimumWidth(470)
        self.stimme_wahl.activated.connect(self.stimme_gewechselt)
        self.probe_knopf = QToolButton(); self.probe_knopf.setToolButtonStyle(Qt.ToolButtonTextBesideIcon); self.probe_knopf.setIconSize(QSize(14, 14))
        self.probe_knopf.setToolTip("Eigene Stimmprobe (WAV/MP3/M4A, 10–30 s, deutsch gesprochen) wählen"); self.probe_knopf.clicked.connect(self.probe_waehlen)
        vz.addWidget(self.vorlesen_knopf); vz.addWidget(self.auto_vorlesen); vz.addStretch()
        vz.addWidget(sl); vz.addWidget(self.stimme_wahl); vz.addWidget(self.probe_knopf)
        lay.addLayout(vz)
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
        """Nach dem Umschalten Hell/Dunkel: Eingabefeld und Symbole neu einfärben."""
        self.stil(getattr(self, "_rot", False)); self.symbole_auffrischen(); self.liste.symbole_auffrischen()

    def symbole_auffrischen(self):
        self.mikro.setIcon(QIcon() if self.aufnahme else symbol("mikro", "leise", 18))
        self.vorlesen_knopf.setIcon(symbol("lautsprecher", "text", 16))
        self.kai_knopf.setIcon(symbol("extern", "primaer", 14)); self.probe_knopf.setIcon(symbol("datei", "leise", 14))
        self.kai_knopf.setVisible(bool(verbindungen(self.cfg)))

    def hoehe_anpassen(self):
        zeilen = max(1, min(6, int(self.eingabe.document().size().height())))
        h = int(self.eingabe.fontMetrics().lineSpacing() * zeilen + 14)
        self.eingabe.setFixedHeight(max(34, h))
        self.senden_knopf.setEnabled(self.laeuft or bool(self.eingabe.toPlainText().strip() or self.anhang))

    # ---------- Gespräch ----------
    def neu(self, erzwingen: bool = False):
        if self.laeuft and not erzwingen:
            self.hinweis.setText("Erst die laufende Antwort abwarten oder stoppen (■)."); return
        self.nachrichten = []; self.anhang = None; self.hinweis.setText(""); self.gid = None
        self.anzeige.setMarkdown(LEER); self.titel_zeigen("Neues Gespräch"); self.liste.aktualisieren(None)
        self.eingabe.setFocus()

    def oeffnen(self, gid: str):
        """Gespeichertes Gespräch aus der Seitenleiste öffnen — weiterschreiben geht wie gewohnt."""
        if self.laeuft:
            self.hinweis.setText("Erst die laufende Antwort abwarten oder stoppen (■)."); self.liste.aktualisieren(self.gid); return
        g = verlauf.laden(gid)
        if not g:
            self.hinweis.setText("Gespräch nicht gefunden."); self.liste.aktualisieren(); return
        self.gid = gid; self.nachrichten = list(g.get("nachrichten") or []); self.anhang = None; self.hinweis.setText("")
        self.titel_zeigen(g.get("titel") or "Gespräch")
        self.anzeige.setMarkdown(verlauf_markdown(self.nachrichten) or LEER)
        sb = self.anzeige.verticalScrollBar(); sb.setValue(sb.maximum())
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
        self.anzeige.setMarkdown(verlauf_markdown(self.nachrichten, t))
        sb = self.anzeige.verticalScrollBar(); sb.setValue(sb.maximum())

    def tokens_merken(self, ein: int, aus: int, sek: float):
        self._tokens = (ein, aus, sek)

    def antwort_fertig(self, text: str, fehler: str):
        if self.protokoll and getattr(self, "_schluessel", None):
            ein, aus, sek = getattr(self, "_tokens", None) or (0, 0, time.time() - self._beginn)
            self.protokoll.beendet(self._schluessel, {"von": "Chat (Mac)", "art": "chat_mac", "ok": not fehler, "dauer_s": sek,
                                                      "tokens_ein": ein, "tokens_aus": aus, "fehler": fehler, "gestoppt": not self.weiter,
                                                      "je_s": (getattr(self, "_live", None) or {}).get("je_s"),
                                                      "modell": getattr(self, "_modell", None)})
            self._schluessel = None; self._tokens = None; self._live = None
        if fehler:
            self.hinweis.setText(f"Fehler: {fehler}")
        if text.strip():
            self.nachrichten.append({"role": "assistant", "content": text.strip() + ("" if self.weiter else " …")})
            erste = sum(1 for m in self.nachrichten if m["role"] == "assistant") == 1
            self.ablegen()
            engine = self.engine_holen()
            if erste and engine and self.gid:
                self.titel_von_ki(engine, self.gid, self.nachrichten[0]["content"], text.strip())
        self.laeuft = False
        self.senden_knopf.setText("↑"); self.senden_knopf.setToolTip("Senden"); self.plus.setEnabled(True); self.mikro.setEnabled(True)
        self.anzeige.setMarkdown(verlauf_markdown(self.nachrichten))
        sb = self.anzeige.verticalScrollBar(); sb.setValue(sb.maximum())
        self.hoehe_anpassen(); self.eingabe.setFocus()
        if text.strip() and self.weiter and self.auto_vorlesen.isChecked():
            self.vorlesen(text)

    # ---------- Vorlesen ----------
    WEITERE = "__laden"

    def auswahlen_fuellen(self):
        """Antwort-Modell und Stimme: nur, was auf dem Mac liegt (Peter 2026-12-02), als letzter Eintrag „Weitere … laden“."""
        self.modell_wahl.blockSignals(True); self.modell_wahl.clear()
        for text, key, ok in self.modelle_info():
            self.modell_wahl.addItem(text, key)
            if not ok:
                self.modell_wahl.model().item(self.modell_wahl.count() - 1).setEnabled(False)
        self.modell_wahl.addItem("Weitere Modelle laden …", self.WEITERE)
        i = self.modell_wahl.findData(self.cfg.get("chat_modell") or "")
        self.modell_wahl.setCurrentIndex(i if i >= 0 and self.modell_wahl.model().item(i).isEnabled() else 0)
        self.modell_wahl.blockSignals(False)
        self.stimme_wahl.blockSignals(True); self.stimme_wahl.clear()
        for e in CHAT_STIMMEN:
            if stimme_da(e):
                self.stimme_wahl.addItem(chat_stimme_name(e), e["key"])
        self.stimme_wahl.addItem("Weitere Stimmen laden …", self.WEITERE)
        i = self.stimme_wahl.findData(chat_stimme_vorgabe(self.cfg))
        self.stimme_wahl.setCurrentIndex(i if i >= 0 else 0)
        self.stimme_wahl.blockSignals(False)
        self.probe_beschriften()

    def modell_gewaehlt(self):
        if self.modell_wahl.currentData() == self.WEITERE:
            self.auswahlen_fuellen(); self.zu_modellen.emit(); return
        self.cfg["chat_modell"] = self.modell_wahl.currentData() or None; self.cfg_speichern(self.cfg)

    def stimme_gewechselt(self):
        if self.stimme_wahl.currentData() == self.WEITERE:
            self.auswahlen_fuellen(); self.zu_modellen.emit(); return
        self.cfg["chat_stimme_wahl"] = self.stimme_wahl.currentData(); self.cfg_speichern(self.cfg)
        self.probe_beschriften()
        if chat_stimme(self.cfg["chat_stimme_wahl"]).get("probe") and not self.probe_pfad():
            self.probe_waehlen()

    def probe_pfad(self) -> Path | None:
        p = self.cfg.get("chat_stimme")
        return Path(p) if p and Path(p).exists() else None

    def probe_beschriften(self):
        if self.stimme_wahl.currentData() in (None, self.WEITERE):
            self.probe_knopf.setVisible(False); return
        e = chat_stimme(self.stimme_wahl.currentData())
        self.probe_knopf.setVisible(bool(e.get("probe")))
        p = self.probe_pfad()
        self.probe_knopf.setText(p.name if p else "Stimmprobe wählen …")

    def probe_waehlen(self):
        pfad, _ = QFileDialog.getOpenFileName(self, "Stimmprobe wählen", str(Path.home()), "Ton (*.wav *.mp3 *.m4a)")
        if pfad:
            self.cfg["chat_stimme"] = pfad; self.cfg_speichern(self.cfg)
        self.probe_beschriften()

    def vorlesen_klick(self):
        if self.abspielen and self.abspielen.poll() is None:
            self.abspielen.terminate(); return
        letzte = next((m["content"] for m in reversed(self.nachrichten) if m["role"] == "assistant"), None)
        if letzte:
            self.vorlesen(letzte)
        else:
            self.hinweis.setText("Noch keine Antwort zum Vorlesen.")

    def vorlesen(self, text: str):
        if self.stimme_wahl.currentData() in (None, self.WEITERE):
            self.hinweis.setText("Noch keine Stimme auf dem Mac — unter „Weitere Stimmen laden …“ eine laden."); return
        e = chat_stimme(self.stimme_wahl.currentData())
        if e.get("probe") and not self.probe_pfad():
            self.hinweis.setText("Für „Eigene Stimmprobe“ erst eine Datei wählen (Knopf neben der Stimme)."); return
        self.vorlesen_knopf.setEnabled(False); self.vorlesen_knopf.setText("wird gesprochen …")
        threading.Thread(target=self._sprechen, args=(vorlese_text(text), e), daemon=True).start()

    def _sprechen(self, text: str, e: dict):
        try:
            stimme = None; p = self.probe_pfad() if e.get("probe") else None
            if p:
                stimme = {"data": base64.b64encode(p.read_bytes()).decode(), "mime": {".mp3": "audio/mpeg", ".m4a": "audio/mp4"}.get(p.suffix.lower(), "audio/wav")}
            wav, _sek = self.sprecher_holen().sprechen(text, "de", 0.5, 0.5, stimme, fortschritt=lambda t: self.bote.hinweis.emit(t),
                                                         modell=e["sprecher"], eingebaut=e.get("eingebaut"))
            datei = Path(tempfile.mkstemp(suffix=".wav")[1]); datei.write_bytes(wav)
            self.bote.vorgelesen.emit("")
            self.abspielen = subprocess.Popen(["afplay", str(datei)])
            self.abspielen.wait(); datei.unlink(missing_ok=True)
        except Exception as e:  # noqa: BLE001
            self.bote.vorgelesen.emit(str(e))

    def vorgelesen(self, fehler: str):
        self.vorlesen_knopf.setEnabled(True); self.vorlesen_knopf.setText("Vorlesen")
        self.hinweis.setText(f"Vorlesen fehlgeschlagen: {fehler}" if fehler else "Wird abgespielt — „Vorlesen“ noch einmal klicken hält an.")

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
