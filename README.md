# KAI KI — eigene KI auf dem Mac

Liest Belegseiten (z. B. eingehende Lieferscheine) für KAI mit einem **Modell auf diesem Mac**. Die App holt die
Aufträge bei KAI ab (nur ausgehende Verbindung, eigener Schlüssel je Gerät) — die Belegbilder verlassen den Mac nicht.
Außerdem: Chat direkt mit dem Modell, Nachtrainieren und — ab 0.1.20 — **Aufräumen** von Ordnern auf dem Mac (Reiter „Aufräumen“),
ab 0.1.22 auch von **E-Mail-Postfächern** (iCloud, web.de, Outlook.com/Live, andere IMAP-Server).

## Einrichten
1. Release laden: <https://github.com/surfer2005/kai-ki/releases/latest> → `KAI-KI-macOS-….zip` entpacken, „KAI KI“ in
   *Programme* ziehen, beim ersten Öffnen **Rechtsklick → Öffnen** (nicht bei Apple signiert).
2. In KAI: *Einstellungen → Schnittstellen → KI* → Anbieter „Eigene KI auf einem Gerät“ → Name eintragen → **Gerät koppeln**.
3. In der App KAI-Adresse und Code eintragen → **Koppeln**. Beim ersten Start lädt die App das Rechenprogramm
   (llama.cpp, macOS arm64) und das gewählte Modell (Qwen3.5 9B empfohlen, ca. 6,6 GB; außerdem Qwen3-VL 8B, Qwen3-VL 8B Q8, Qwen2.5-VL 7B/3B) — das dauert einmalig. Jedes Modell liegt danach im Ordner `modelle`; nicht mehr gebrauchte lassen sich dort löschen.

## Wie es arbeitet
- KAI legt je Seite einen Auftrag ab; die App holt ihn ab, macht aus dem PDF ein Bild (pdfium), liest den Text mit
  **Apples Texterkennung** (auf dem Gerät) und gibt Bild + Text an das Modell (llama.cpp, nur auf 127.0.0.1).
  Die Antwort (JSON) geht an KAI zurück; dort wird zerlegt, zugeordnet usw. wie mit der Cloud-KI.
- **Mehrere Chat-Fragen gleichzeitig** (ab 0.1.23, Peter 2026-11-28: „wenn 5 Leute gleichzeitig fragen“): das Modell rechnet je
  nach Arbeitsspeicher mehrere Fragen auf einmal (llama-server `-np`, Kontext 12.288 je Frage): bis 23 GB eine (MacBook Air 16 GB wie
  bisher), ab 24 GB zwei, ab 40 GB vier (Mac mini 48/64 GB). Je zusätzlichem Platz holt ein Helfer NUR Chat-Aufträge bei KAI ab;
  Lesen (Lieferscheine), Sprechen und Hören bleiben nacheinander im Hauptablauf. Weitere Fragen warten in KAI, Chat vor Lieferscheinen.
- **Reiter „Chat“:** allgemeiner Assistent für jede Frage, nur auf diesem Mac. Ab 0.1.24 lenkt er nicht mehr zu KAI (vorher begann die
  Grundanweisung mit „Du bist die KI von KAI …“); KAI kommt nur vor, wenn ausdrücklich danach gefragt wird. Fragen mit KAI-Daten: KI-Chat in KAI.
  Mit dem Modell „KAI angepasst“ (eigenes Training auf KAI-Abfragen) bleibt eine Neigung zu KAI — für allgemeine Fragen Qwen3.5 9B wählen.
- Fenster schließen = weiter im Hintergrund (Punkt in der Menüleiste: grün bereit, blau arbeitet, rot getrennt).
- Daten: `~/Library/Application Support/KAI-KI/` (Einstellungen mit Schlüssel nur für den Benutzer lesbar, Modelle, Protokoll).

## Entwickeln
Quelle liegt im KAI-Repo unter `edge/kai-ki/` und wird hierher gespiegelt. Release: Version in `kai_ki/__init__.py`
anheben, Tag `vX.Y.Z` pushen → GitHub baut die App (macOS arm64) und legt das Release an.

## Sichere Quellen, Testmodelle, Modell aus KAI (0.1.40)

Peter 2026-12-09 („Qwen 4 testen, aber nur aus sicheren Quellen“ — Modelldateien sind nicht signiert, also Herkunft + Prüfsumme):

- **Feste Quellen** (`kai_ki/pruefung.py`): je Antwort-Modell Hugging-Face-Ablage, **Revision** (Commit) und je Datei **SHA-256 + Größe**
  (aus `/api/models/<ablage>?blobs=true`), dazu die Gewichte von Stimme (Qwen3-TTS) und Mikrofon (Whisper). Die App lädt die Dateien
  **selbst** aus genau dieser Revision (`/resolve/<revision>/<datei>`, setzt halbe Downloads fort, rechnet die SHA-256 beim Laden) und
  startet llama-server mit `-m`/`--mmproj` auf die geprüften Dateien — llama.cpp lädt nichts mehr selbst (`-hf` kennt keine Revision).
  Vor jedem Start wird geprüft (Zwischenspeicher `pruefsummen.json` nach Größe + Änderungszeit, damit nicht jedes Mal 30 GB gelesen
  werden). Weicht eine Datei ab: **kein Start**, Meldung in der App und Zustand „fehler“ an KAI („Prüfsumme stimmt nicht …“). Schon
  geladene Modelle früherer Versionen werden erkannt (flache Ablage und Hugging-Face-Ablage) und einmal geprüft.
- **llama.cpp fest**: b13104 (enthält `qwen4_moe`), SHA-256 des macOS-arm64-Archivs hinterlegt. Ist die installierte Ausgabe älter
  (`version.txt`), lädt die App die feste beim nächsten Start bzw. Modellwechsel (nie während eines Auftrags), prüft sie und entpackt sie
  in einen eigenen Ordner. Ohne Netz bleibt die ältere, sofern das Modell keine Mindestfassung verlangt (`llama_min`, Qwen4: b13104).
- **Testmodelle** (nicht Vorgabe): „Qwen4 35B-A3B (Test, neu)“ (Q4_K_M, 3 Teile + Bildteil, ca. 33,5 GB, ab 48 GB), „Gemma 4 31B (Test,
  Dokumente)“ (Q4_0, ca. 18,8 GB, ab 32 GB), „Qwen3.8 27B (Test, Dokumente)“ (Q4_K_M, ca. 20 GB, ab 32 GB) — alle von ggml-org, lesen Bilder,
  Denken für Belege aus.
- **Modell aus KAI** (Einstellungen → KAI → „Modell aus KAI umschalten erlauben“, Vorgabe aus): Chat-/Leseaufträge dürfen ein Modell
  verlangen (`modell` bzw. `optionen_json.modell`); fehlt es, rechnet immer die Grundeinstellung (der Mac bedient Produktion und Test).
  Gewechselt wird erst, wenn kein Auftrag mehr rechnet. Schalter aus / Modell nicht da → Auftrag geht mit Fehler zurück. Ergebnis trägt
  `modell`, `rechenzeit_s` (und `wechsel_s`), das Lebenszeichen `modell`, `modelle` (vollständig + per Prüfsumme bestätigt) und `umschalten`.
- Prüfungen: `tests/test_pruefung.py`.

## Heimnetz-Seite: Löschen-Rückfrage als Fenster, Kopf bleibt stehen (0.1.39)

Im Chat im Browser fragt „Chat löschen?“ jetzt in einem Fenster in der Mitte (Hintergrund abgedunkelt) — vorher stand die Rückfrage oben über dem Verlauf und war bei langen Chats nicht zu sehen. Der Kopf (Menü, Titel) rollt nicht mehr weg; nur der Verlauf rollt.

## Beim Anmelden starten, Ladeanzeige nur fürs eigene Modell (0.1.38)

Peter 2026-12-09 (neuer Mac mini):

- **„Beim Anmelden starten“** unter Einstellungen → Allgemein (Gruppe „Start“, Vorgabe aus, `kai_ki/autostart.py`): an = LaunchAgent
  `~/Library/LaunchAgents/de.bsb.kai-ki.plist` (RunAtLoad, `/usr/bin/open -a "<Pfad der App>"`), aus = Datei gelöscht; der Zustand ist
  die Datei, wirkt ab der nächsten Anmeldung (kein `launchctl`). Pfad = das laufende Bundle (`…/KAI KI.app`), sonst `/Applications/KAI KI.app`;
  wird die App verschoben, berichtigt sie den Pfad beim nächsten Start. Kein SMAppService (bräuchte eine bei Apple signierte App).
  Hinweis darunter: zusätzlich „Automatisch anmelden“ und unter Energie „Nach Stromausfall automatisch starten“ einschalten.
- **Ladeanzeige der KAI-Verbindung** zählt nur noch die Dateien des Modells, das gerade startet (`modell_bytes`: Name + Stufe, dazu sein
  Bildteil, auch halb geladene `*.downloadInProgress`), nicht den ganzen Modell-Ordner. Lag es schon vollständig da, gibt es keine
  Download-Anzeige, nur „wird in den Arbeitsspeicher geladen“ (`start_stand`). Ein gleichzeitiger Download unter „Modelle auf diesem Mac“
  ändert daran nichts; der Zähler geht nie über die Größe des eigenen Modells. Vorher: „Download 27,5 von ca. 6,6 GB (99 %)“, weil
  nebenbei Qwen3.5 27B Q8 lud, und erst danach „bereit“.

## Vorlesen Satz für Satz, zwei Schalter, Chats (0.1.37)

Peter 2026-12-07 nach der Prüfung durch seinen Chef („über 1 Minute, obwohl Vorladen eingestellt war“):

- **Ursache der Wartezeit:** Chat und Heimnetz ließen die ganze Antwort (bis 1.500 Zeichen) am Stück sprechen und spielten erst danach —
  bei ~0,1 s je Zeichen (MacBook Air M3) 1–2½ Minuten Stille, egal ob vorgeladen. Dazu kam beim ersten Satz nach dem Laden die
  Einlaufzeit des Modells (Rechenkerne der Grafik) und bei jedem Start eine Nachfrage bei Hugging Face.
- **Satz für Satz überall** (`kai_ki/vorlesen.py`): `vorlese_stuecke()` = 1:1 `vorleseStuecke()` aus KAI (erster Satz ≤ 140 Zeichen,
  danach Stücke bis ~280 Zeichen; Prüfung `tests/vorlese_stuecke_faelle.json`, von KAI selbst gerechnet). `satzweise()` berechnet den
  nächsten Satz, während der vorige spielt; „Anhalten“ verwirft den Rest. Chat der App: `chatfenster._sprechen`; Heimnetz: die Seite holt
  `/api/vorlesen` mit `teil` = 0, 1, … (Antwort `X-Teile`) und den nächsten Teil schon während des Spielens. KI-Chat in KAI: kam schon
  satzweise vom Server.
- **Aufwärmen:** nach dem Laden spricht die Stimme einmal stumm „Guten Tag, hier spricht KAI.“ (`QwenSprecher.aufwaermen`), der Ton wird
  verworfen. Vorladen läuft nacheinander (`_vorlade_sperre`) statt still übersprungen zu werden; `abgleichen()` lädt beim Start, beim
  Einschalten, jede Minute und nach dem Laden/Entfernen der schnellen Variante. Der Dienst startet ohne Netzabfrage (`HF_HUB_OFFLINE=1`,
  Rückfall einmal mit Netz).
- **Zwei Schalter** unter Einstellungen → KAI: „Vorlesen“ und „Vertonen“ (je „heute · zuletzt“, Vertonen auf einem neuen Mac an; ein
  „aus“ des alten Schalters „Vorlesen / Vertonen“ gilt für beide weiter). An KAI: `aufgaben.vorlesen`/`.vertonen`, `sprechen` = eines
  von beiden. „Stimme geladen halten“ (Allgemein) bleibt die eine Einstellung fürs Laden; gehalten wird nur, wenn irgendwo Vorlesen an ist
  (KAI, Chat oder Heimnetz — `vorlesen_gebraucht()`), sonst ist der Speicher frei.
- **Reiter** der Einstellungen: Allgemein · KAI · Chat · Heimnetz, Allgemein beim Öffnen.
- **Aktivität** je Vorlesen: Laden (falls), „erster Ton nach … s“, Zahl der Sätze, Gesamtdauer; Sprechaufträge aus KAI mit Zweck.
- **Chats** (Seitenleiste und Heimnetz gleich): „Chats“, „+ Chat“, „Chats suchen“, je Chat rechts ⋯ mit „Umbenennen“ und „Löschen“
  (Rückfrage); Rechtsklick geht weiter. Im Browser ersetzt das ⋯ „Gespräch löschen“ oben; Suche über `/api/gespraeche?q=`.
- **Vertonen unverändert:** Qwen3-TTS 1.7B Base bf16, feste Männerstimme, gleiche Einstellungen.

## Schnelleres Vorlesen (0.1.36)

Peter 2026-12-07: Vorlesen darf eine schnellere Variante bekommen, Vertonen bleibt unverändert.

- **Neues Modell** unter Einstellungen → Allgemein → „Modelle auf diesem Mac“, Gruppe *Vorlesen*: **„Qwen3-TTS schnell (Vorlesen)“** =
  `mlx-community/Qwen3-TTS-12Hz-0.6B-Base-8bit` (Qwen3-TTS 0.6B, 8 bit, Apache 2.0, gut 2 GB). Geladen wird es wie jedes Modell NUR dort
  (Hintergrund, „Anhalten“ möglich) und es lässt sich jederzeit entfernen.
- **Gleicher Klang so weit wie möglich:** die schnelle Variante ist dasselbe Basismodell in klein und bildet **denselben Referenzsatz der
  Männerstimme** nach wie das große Modell (`eingebaut-maennlich-1.wav`, einmal mit dem Stimmentwurf erzeugt) — keine neue Stimme.
  4 bit bewusst nicht (bei TTS hörbar schlechter).
- **Wer spricht:** Vorlesen (Chat, Heimnetz, KI-Chat in KAI) → die schnelle Variante, **solange sie auf dem Mac liegt**, sonst wie bisher
  Qwen3-TTS (1.7B). **Vertonen** (Erklärvideos, Hörprobe) → immer Qwen3-TTS 1.7B, unverändert (gleiches Modell, gleiche Stimme, gleiche
  Einstellungen, gleicher Dienst). Zwei getrennte Sprecher-Prozesse (`QwenSprecher(modell=…)`), je mit eigener Sperre.
- **„Stimme geladen halten“** gilt für das Vorlesemodell (an = schnelle Variante geladen und behalten, bzw. Qwen3-TTS, solange sie fehlt).
  Das Vertonungsmodell lädt sich nur bei Bedarf und ist danach wieder frei: 15 Minuten nach dem letzten Vertonungsauftrag, auf einem Mac mit
  höchstens 16 GB (und schneller Variante) schon nach 5 Minuten (`FREIGABE_KLEIN_S`). So liegen auf dem MacBook Air nie Antwortmodell,
  Whisper, Vorlese- UND Vertonungsmodell dauerhaft gleichzeitig im Speicher. Wird die schnelle Variante geladen bzw. entfernt, schaltet die
  App sofort um (`SprecherWahl.modelle_geaendert`).
- **Schnittstelle zu KAI (KAI ab 94f257cc):** `hallo` meldet in `info.aufgaben` zusätzlich `vorlesen` und `vertonen` — beide aus dem EINEN
  Schalter „Vorlesen / Vertonen“ (der Klick-Dummy sieht keine getrennten Schalter vor); ob Vorlesen wirklich geht, sagt weiter `stimme_an`.
  `auftrag` schickt `zwecke` mit: `vertonen` immer, `vorlesen` nur mit „Stimme geladen halten“ an — Vorlese-Stücke gehen so nur an einen
  Mac mit geladener Stimme. KAI liest Antworten **satzweise** vor (erstes Stück = erster Satz, Vorlesen vor Vertonen); die App holt die
  Stücke nacheinander mit dem warm gehaltenen Vorlesemodell und meldet sich dazwischen nicht zusätzlich bei KAI (nur, wenn sie „lädt“
  gemeldet hatte).
- Tempo: keine veröffentlichte Messung 0.6B gegen 1.7B auf Apple-Chips gefunden. Grundlage: Qwen3-TTS erzeugt die Sprache Schritt für
  Schritt, jeder Schritt liest die Gewichte des Sprachmodells — 0.6B in 8 bit sind gut ein Viertel der Bytes von 1.7B in bf16. Gemessen
  bisher nur das große Modell (MacBook Air M3, 16 GB: rund 0,1 s je Zeichen, 691 Aufträge). In der Aktivität steht je Auftrag die Dauer.
- Prüfungen: `tests/test_sprecher_wahl.py` (wer spricht je Zweck, „Stimme geladen halten“ fürs Vorlesemodell, Freigabe 5/15 Minuten,
  Laden/Entfernen der schnellen Variante, `fehlt` je Zweck, `zwecke`, kein zusätzliches `hallo` je Satz), `tests/test_heimnetz_fenster.py`
  (`kai_zusatz` mit `vorlesen`/`vertonen`).

## Einstellungen nach Bereichen (0.1.35)

Peter 2026-12-05, Klick-Dummy „KAI KI“ Version 8 (Reiter „Einstellungen“ und „Festlegungen“). Die Seite **Einstellungen** hat vier
unterstrichene Reiter **KAI · Chat · Heimnetz · Allgemein**; jede Einstellung steht genau einmal. Die Seitenleiste bleibt, Hell ·
Automatisch · Dunkel steht weiter unten in der Seitenleiste (kein eigener Block „Aussehen“).

- **KAI:** Verbindungen (Liste mit „Entfernen …“, darunter „+ Neue Verbindung koppeln“ mit KAI-Adresse und Code), **Antwortmodell für
  KAI** mit „Speichern“ und die Gruppe **„Was dieser Mac für KAI macht“** — je Aufgabe ein Schalter: *Lieferscheine lesen* · *KI-Chat
  beantworten* · *Mikrofon (Sprache erkennen)* · *Vorlesen / Vertonen*, daneben „heute n · zuletzt hh:mm“ (bzw. „TT.MM. hh:mm“, aus der
  Aktivität, nur Aufträge aus KAI). Aus = „aus · nimmt keine Aufträge an“. Unter Vorlesen/Vertonen der Hinweis, dass darüber auch die
  **Vertonung der Erklärvideos** läuft; ist „Stimme geladen halten“ aus, steht dort „Vorlesen: Stimme ausgeschaltet · Vertonen läuft“.
  Die Schalter gelten für alle Verbindungen gemeinsam (`kai_aufgaben`). **„Alles anhalten“ / „Alles starten“** ersetzt Starten/Anhalten;
  der Block „KAI-Dienst“ ist entfallen.
- **Schnittstelle zu KAI:** `hallo` trägt in `info` zusätzlich `aufgaben: {lesen, chat, hoeren, sprechen}` und `stimme_an`; nach jedem
  Umschalten geht sofort ein `hallo` an alle Verbindungen. `auftrag` fragt nur die eingeschalteten Arten; die Chat-Helfer holen nur,
  solange KI-Chat an ist; sind alle vier aus, wird nichts abgeholt (Zustand „ruht“), `hallo` läuft weiter. Sprechaufträge tragen `zweck`
  ('vorlesen' | 'vertonen', fehlt = 'vertonen'): **vorlesen** mit „Stimme geladen halten“ aus → sofort `ergebnis(fehler="Die Stimme ist auf
  dem KI-Gerät ausgeschaltet.")`, nichts wird geladen; **vertonen** läuft immer (lädt bei Bedarf, mit Schalter aus 15 Minuten nach dem
  letzten Vertonungsauftrag wieder frei). Sprecher/Stimme/Stimmprobe aus dem Auftrag bleiben unbenutzt (feste Stimme).
- **Chat:** Antwortmodell (aus dem Chatfenster hierher; gilt auch fürs Heimnetz; ein anderes Modell als für KAI liegt zusätzlich im
  Arbeitsspeicher), **Vorlesen** an/aus (`chat_vorlesen`; aus = kein „Vorlesen“ unter den Antworten) und **Mikrofon** an/aus
  (`chat_mikro`). Vorlesen mit ausgeschalteter Stimme zeigt sofort „Die Stimme ist ausgeschaltet (Einstellungen → Allgemein).“
- **Heimnetz:** **Jan.ai ist entfallen** (Antworten kommen immer vom Antwortmodell des Chats; ein gespeicherter Jan-Schlüssel wird einmal
  aus dem Schlüsselbund entfernt). Anmeldung nur noch **„Benutzer mit Kennwort“** (EIN fester Benutzer: Name + Kennwort, „Festlegen …“ /
  „Ändern …“) oder **„Ohne Kennwort“** (gelber Hinweis). Übernahme aus 0.1.34: „je Person“ → der zuletzt benutzte Zugang wird der Benutzer
  (sonst der zuerst angelegte), „ein Kennwort für alle“ → Benutzer „Benutzer“ mit demselben Kennwort; die Gespräche des übernommenen
  Zugangs bleiben. Neu: Schalter **Vorlesen** (aus = kein Knopf auf der Seite, `/api/vorlesen` lehnt ab) und **„Gespräch löschen“** im
  Browser mit Rückfrage in der Seite (`POST /api/gespraeche/<id>/loeschen`, nur eigene Gespräche). Der Rest wie in 0.1.34.
- **Allgemein:** **„Stimme zum Vorlesen“** — Männerstimme · Qwen3-TTS (fest), Schalter **„Stimme geladen halten“**: an = jetzt laden und
  behalten (auch nach jedem Start), aus = Speicher sofort frei (spricht sie gerade: gleich danach). Vorgabe auf einem neuen Mac: **aus**
  (die Vorgabe nach Arbeitsspeicher ist entfallen; ein schon gemerkter Wert in `vorlesen_vorladen` bleibt). Dazu der Zustand.
  **„Modelle auf diesem Mac“** nach Zweck: *Antworten* · *Vorlesen* (Qwen3-TTS; „Qwen3-TTS Stimmentwurf“ — nur einmal nötig, um die
  Männerstimme zu erzeugen, danach entfernbar) · *Mikrofon* (Whisper) · *Nicht mehr benutzt* (Chatterbox, nur solange noch etwas davon
  auf dem Mac liegt) — je mit Größe und Spalte „Wofür“.
- **Chatterbox ganz entfernt:** kein Code mehr in der App (`sprecher.py` entfallen, gemeinsame Teile in `umgebung.py`). „Entfernen …“
  löscht `sprecher/umgebung`, `sprecher/hf`, die Marke `eingerichtet-*`, das Protokoll, alte Stimmproben und aus dem gemeinsamen
  Zwischenspeicher nur die Pakete, die allein Chatterbox brauchte (`uv cache clean …`); `sprecher/python`, `sprecher/uv` und
  `sprecher/cache` bleiben (darauf laufen Qwen3-TTS, Whisper und das Training). Danach steht, wie viel frei geworden ist.
- Prüfungen: `tests/test_heimnetz_fenster.py` (vier Reiter, Aufgaben-Schalter, Chat-Schalter, Stimme, Modelle nach Zweck, Heimnetz),
  `tests/test_heimnetz.py` (Benutzer, Übernahme aus 0.1.34, Vorlesen aus, Gespräch löschen), `tests/test_sprecher_wahl.py` (Zweck,
  „Stimme geladen halten“, Arbeiter: Schalter, `hallo`, „ruht“), `tests/test_umgebung.py` (Chatterbox entfernen).

## Feste Stimme zum Vorlesen (0.1.34)

> Ab 0.1.35 überholt: der Schalter heißt „Stimme geladen halten“ (Einstellungen → Allgemein, Vorgabe aus), Vorlesen geht nur
> mit „an“, Chatterbox ist ganz entfernt — s. „Einstellungen nach Bereichen (0.1.35)“.

Peter 2026-12-05, Klick-Dummy „KAI KI · Aufräumen, Chat und Vorlesen“ (Reiter „Chat & Vorlesen“): es gibt nur noch EINE Stimme —
**Männerstimme · Qwen3-TTS** (eingebaute Stimme „maennlich“, `sprecher_wahl.py`). Sie spricht alles: „Vorlesen“ im Chat der App, im
Chat im Heimnetz und jeden Sprechauftrag aus KAI (auch die Erklärvideos). Was ein Auftrag aus KAI an Sprecher, Stimme oder Stimmprobe
mitschickt, wird nicht benutzt — das steht in der Aktivität („Sprechauftrag …: … nicht benutzt“) und in `sprecher-qwen/sprecher-qwen.log`.
Es wird nie umgeladen; ein Exemplar für die ganze App, alle Wege laufen nacheinander über dessen Sperre.

- **Chat:** die Leiste unten („Jede Antwort vorlesen“, Auswahl „Stimme“, Stimmprobe) ist entfallen. „Vorlesen“ steht unter **jeder**
  Antwort (Lautsprecher + „Vorlesen“, daneben Modell und Dauer) — wie im KI-Chat in KAI; noch einmal klicken hält an, während des
  Sprechens steht „wird gesprochen …“. Die Frage steht als Sprechblase rechts.
- **Einstellungen → „Vorlesen · für KAI und den Chat“:** Stimme (fest), Schalter **„Stimme beim Start laden“** und Zustand
  („geladen · bereit“, „nicht geladen · lädt beim ersten Vorlesen“, „wird geladen …“, „liegt nicht auf dem Mac“).
  **An** = beim Start der App im Hintergrund laden (samt einmal erzeugter Männerstimme), bleibt im Speicher (etwa 4 GB).
  **Aus** = erst beim ersten Vorlesen laden und nach **15 Minuten ohne Vorlesen** wieder freigeben (Dienst beendet; geprüft jede Minute).
  Vorgabe nach Arbeitsspeicher: **ab 24 GB an, darunter aus** (`vorlesen_vorladen`, gemerkt, sobald umgestellt).
- Die Auswahlen „Sprecher“/„Eingebaute Stimme“ im KAI-Dienst sind weg; ältere Einstellungen `sprecher_modell`/`sprecher_stimme`/
  `chat_stimme_wahl` wirken nicht mehr. In „Modelle auf diesem Mac“ steht bei Qwen3-TTS „Vorlesen“ unter „Benutzt von“; Chatterbox
  benutzt niemand mehr (kann entfernt werden — die App löscht nichts selbst). Ein Ablauf, der anhält (KAI-Dienst „Anhalten“), beendet die
  Stimme nicht mehr — sie gehört der App; „Beenden“ beendet sie.
- Prüfungen: `tests/test_sprecher_wahl.py` (Vorgabe nach Arbeitsspeicher, Freigabe nach 15 Minuten mit gespielter Uhr, Vorgaben aus KAI
  werden vermerkt), `tests/test_verlauf.py` (Vorlesen unter jeder Antwort), `tests/test_heimnetz_fenster.py` (Einstellungen).

## Chat im Heimnetz (0.1.34)

> Ab 0.1.35: ohne Jan.ai, Anmeldung nur „Benutzer mit Kennwort“ (ein Benutzer) oder „Ohne Kennwort“, dazu Schalter Vorlesen und
> „Gespräch löschen“ — s. „Einstellungen nach Bereichen (0.1.35)“.

Für einen Mac **ohne** KAI-Verbindung (z. B. beim Chef zu Hause): die App bietet im eigenen WLAN eine Chat-Seite für den Browser an —
an jedem Rechner, Tablet oder Handy. Klick-Dummy Reiter „Chat im Heimnetz“. Einstellungen → **„Chat im Heimnetz“** (Vorgabe aus):

- **Chat-Seite anbieten** (Schalter mit Stand „läuft · n Geräte angemeldet“ bzw. „aus“), **Adresse im Heimnetz** = Bonjour-Name des Macs
  (`scutil --get LocalHostName` + `.local`) und seine IP, **Anschluss** (Vorgabe 8080).
- **Antworten kommen von:** eigenes Modell (das Antwort-Modell des Chats der App, startet bei Bedarf; ohne KAI-Dienst so viele Fragen
  gleichzeitig, wie der Arbeitsspeicher trägt) oder **Jan.ai** (Adresse, Vorgabe `http://127.0.0.1:1337/v1`, API-Schlüssel im
  Schlüsselbund unter `de.bsb.kai-ki.heimnetz`, „Prüfen“ = `GET /v1/models`, danach Modell wählen). Jan nur hier — nicht im Chat der App und
  nicht für Aufträge aus KAI.
- **Anmeldung:** „Je Person“ (Vorgabe; Zugänge mit Name + Kennwort, „Kennwort ändern“ — dort auch „Zugang entfernen …“ — und
  „+ Zugang“; Gespräche je Zugang getrennt) · „Ein Kennwort für alle“ (alle sehen dieselben Gespräche) · „Ohne Kennwort“ (gelber Hinweis:
  jeder im WLAN kann fragen). Kennwörter nur als scrypt-Hash mit Salz (`heimnetz/zugaenge.json`, nur für den Benutzer lesbar), Sitzung als
  Cookie (HttpOnly, SameSite=Strict, mit HTTPS Secure; gespeichert nur die Prüfsumme), „angemeldet bleiben“ 30 Tage, sonst bis der Browser
  schließt. Nach 5 falschen Kennwörtern ist das Gerät 15 Minuten gesperrt. Kennwort geändert / Art gewechselt → alle betroffenen Geräte
  melden sich neu an.
- **Gleichzeitig:** höchstens so viele Fragen wie das Modell Plätze hat (Arbeitsspeicher, wie beim KAI-Dienst), weitere sehen „wartet …“.
- **Mikrofon:** ohne HTTPS gibt es auf der Seite keinen Mikrofon-Knopf (Hinweis: Diktieren des Geräts nutzen). Schalter **„HTTPS
  einschalten“**: die App erzeugt mit `openssl` eine eigene kleine Zertifizierungsstelle (10 Jahre, per Name Constraints nur für `.local`
  und private Adressen gültig) und ein Server-Zertifikat für diesen Mac (397 Tage, neu bei anderer IP). Über einfaches HTTP gibt es dann nur
  noch `/einrichten` (Anleitung), `/zertifikat.cer` und `/profil.mobileconfig` (iPhone/iPad) — alles andere wird auf HTTPS umgeleitet;
  beides läuft auf demselben Anschluss (das erste Byte entscheidet). Die Einstellungen zeigen dazu einen **QR-Code** auf die
  Einrichtungsseite (eigener QR-Erzeuger `heimnetz_qr.py`, ohne Zusatzpaket). Mit HTTPS erkennt der Mac das Gesprochene (Whisper).
- **Seite** (`heimnetz_seite.py`, alles eingebettet, Content-Security-Policy mit Nonce, Farben aus `aussehen.py`, hell/dunkel nach dem
  Gerät, am Handy klappt die Gesprächsliste ein): Anmelden, Gespräche mit „+ Gespräch“, Antwort beim Schreiben (Server-Sent Events),
  „Vorlesen“ unter jeder Antwort (Ton als WAV vom Mac, feste Stimme), „Abmelden“.
- **Sicherheit:** nur Anfragen aus dem eigenen Netz (private, Loopback- und Link-Local-Adressen; eine Portfreigabe im Router ist nicht
  gedacht), feste Wege ohne Dateiauslieferung, Anfragen begrenzt (64 KB, Mikrofon 8 MB, Frage 8.000 Zeichen), jede Änderung braucht den
  Kopf `X-KAI-KI: 1` (gegen fremde Seiten), Gespräche unter `heimnetz/gespraeche/<Zugang>/`.
- Prüfungen: `tests/test_heimnetz.py` (echter Server auf 127.0.0.1: drei Anmeldearten, falsches Kennwort und Sperre, Gespräche je Zugang
  getrennt, Streaming mit gespieltem Modell bzw. gespieltem Jan.ai, Vorlesen, Größenbegrenzung, kein Zugriff ohne Sitzung, nur eigenes
  Netz, HTTPS mit Profil, QR-Code), `tests/test_heimnetz_fenster.py`.

## Aktivität springt nicht mehr beim Reiterwechsel (0.1.33)

Peter 2026-12-03: „Wenn bei der App zwischen Token und Meldungen hin und her gewechselt wird, dann wird das Bild kleiner und größer.“
Die Höhe der Seite richtete sich nach dem gerade sichtbaren Reiter (Meldungen 32 px höher); sobald die Seite scrollt, sprang sie bei jedem
Wechsel. Jetzt sind alle drei Reiter gleich hoch (mindestens 340 px, sonst der Platz der Seite). Prüfung im Fenster-Test.

## Token-Anzeige ohne leere Tabellen (0.1.32)

Peter 2026-12-03: „Hier scheint etwas noch nicht genau zu passen mit der Token-Anzeige“ — 227 Aufträge heute, 0 Tokens, darunter leere
Tabellen. Die Zahlen stimmten: es waren nur Sprechen und Hören (die rechnen ohne Tokens), der letzte Chat lag vor dem gespeicherten
Verlauf. Es sah aber nach einem Fehler aus. Jetzt tragen die beiden Token-Kacheln „nur Chat und Lesen“, und ohne Aufträge mit Tokens
zeigt der Reiter „Tokens“ nur den Hinweis (Tokens entstehen nur beim Chat und beim Lesen von Lieferscheinen) und die Erklärung, keine
leeren Tabellen. Prüfung: `tests/test_modelle_aktivitaet.py` (Fenster-Test, mit `KAI_KI_FENSTER=1` auch unter Linux).

## Zustand des Macs in der Aktivität (0.1.31)

Peter 2026-12-02: „gut, dass man ein Gespür bekommt und weiß, ob alles läuft … bau 1–6 noch mit ein“. Neu auf der Seite Aktivität
(`rechner.py`, gemessen nur, solange die Seite offen ist, im Hintergrund alle 5 s):
1. **Arbeitsspeicher:** belegt von gesamt (vm_stat: aktiv + fest + Kompressor), Speicherdruck (`kern.memorystatus_vm_pressure_level`,
   gelb/rot), ausgelagert (`vm.swapusage`).
2. **Geladen:** KAI-Modell, Chat-Modell, Chatterbox, Qwen3-TTS, Whisper mit Speicherbedarf (top MEM = mit Grafikspeicher, RSS wäre
   bei MLX viel zu klein) und „seit …“ (ps etime).
3. **Füllstand der Frage:** Balken „Frage 4.899 von 12.288 Tokens (40 %)“ je laufendem Auftrag, ab 75 % gelb, ab 90 % rot.
4. **Verbindung zu KAI:** je Test/Produktion verbunden oder getrennt seit …, letzter Kontakt, wartende Aufträge (`offen` aus
   „hallo“, das KAI schon schickte; „hallo“ jetzt alle 30 s).
5. **Strom und Wärme:** Netzteil oder Akku (gelb, rechnet langsamer), Stromsparmodus, Wärme über `NSProcessInfo.thermalState`
   (Objective-C über ctypes, Rückfall `pmset -g therm`).
6. **Tempo-Warnung:** Tokens/s gelb, wenn unter 70 % des Medians der letzten 20 Aufträge gleicher Art und gleichen Modells
   (erst ab 3 Messungen; live erst ab 30 Tokens).

## Tokens live und Reiter in der Aktivität (0.1.30)

Peter 2026-12-02: „wie viel Tokens benötigt werden, live sieht man nicht mehr — das war gut, um etwas zu lernen … vielleicht oben
Reiter Erledigt, Token, und oben die Summe ist auch nicht da“. Die Engine streamt jetzt auch „Seite lesen“ und fragt llama-server
mit `timings_per_token` und `return_progress` (`Engine._strom`, `engine.zaehlen`): erst „liest 1.024 von 3.412 Tokens“, dann
„3.412 Tokens hinein · 87 heraus · 14,2 Tokens/s“ in „Läuft gerade“ (`Protokoll.zaehlen`, Schlüssel „<quelle>:<id>“, auch vor
„begonnen“). Ältere llama.cpp ohne diese Felder: gezählt wird je Textstück. Darunter Kacheln heute (dazu „Ton gesprochen“, Sprechen
rechnet ohne Tokens) und Reiter Erledigt (mit Tokens/s, beim Sprechen die Tonlänge) · Tokens (`token_uebersicht`: je Tag, je Art
und Herkunft) · Meldungen.

## Laden anhalten (0.1.29)

Peter 2026-12-02: „wir sollten zusätzlich noch ein Anhalten machen, weil dann ist ja der ganze Rechner blockiert und wir kommen da
nicht raus“. Jede Zeile, die lädt oder wartet, hat in Einstellungen → Modelle den Knopf „Anhalten“ (`Lader.abbrechen`): wartend fällt
das Modell aus der Reihe, laufend bekommt der Download das Halt-Zeichen (llama.cpp bzw. huggingface_hub werden beendet). Geladenes
bleibt liegen, ein späteres „Laden“ setzt dort fort; die Aktivität meldet „Laden angehalten“, nicht „fehlgeschlagen“. Chatterbox lädt
beim ersten Start selbst und hält erst danach an.

## Laden mit Tempo und Restzeit (0.1.28)

Peter 2026-12-02: „lädt seit 2 Minuten, aber kein Fortschritt“ — es lud, aber die Leitung lieferte nur 0,27 MB/s (Gegentest mit curl).
Jetzt zeigt der Stand „Download 0,4 von ca. 4,5 GB (8 %) · 0,3 MB/s · noch ca. 4 h“ (`engine.tempo_text`, ab 15 s und 10 MB), meldet
nach 3 Minuten ohne neue Bytes „seit … min kein Fortschritt“ und schreibt den Download in ein Protokoll (`sprecher-qwen/laden.log`,
`hoerer/laden.log`; vorher in eine ungelesene Leitung). Über der Modell-Liste steht „Dieser Mac: 16 GB Arbeitsspeicher“ (warum die
Mac-mini-Modelle kein „Laden“ haben). „ca. 4,5 GB“ statt „ca, 4,5 GB“.

## Neue Ordnung: Chat · Aktivität · Einstellungen (ab 0.1.27)

Peter 2026-12-02 („die App wirkt langsam durcheinander“), gebaut nach dem Klick-Dummy https://claude.ai/artifact/7TKBuHUbg7i4PK97y6vAEA.

- **Seitenleiste:** Chat · Aktivität · Training · Aufräumen, darunter die Gespräche; ganz unten Stand, Hell/Wie macOS/Dunkel und
  **Einstellungen** (`Hauptbereich.addTab(…, unten=True)`).
- **Einstellungen:** Geräte (Verbindungen zu KAI, koppeln), **KAI-Dienst** (Modell für KAI-Aufträge, Sprecher, eingebaute Stimme — wirkt
  erst mit **„Speichern“**, danach „✓ Gespeichert“), Dienst starten/anhalten und **„Modelle auf diesem Mac“** (`modellliste.py`):
  Antworten, Sprechen, Hören mit Größe, Stand, „Benutzt von“, **Laden** (im Hintergrund, `lader.py`) und **Entfernen …** (Rückfrage, nur
  wenn es niemand benutzt).
- **Regel (Peter):** Auswahlfelder zeigen NUR, was auf dem Mac liegt — letzter Eintrag „Weitere … laden“ führt zu den Modellen. Geladen
  wird nur dort. Ist das Modell des KAI-Dienstes beim Start nicht da, lädt es im Hintergrund und der Dienst startet danach von selbst.
  Ein Sprechauftrag aus KAI, dessen Sprecher nicht auf dem Mac liegt, bekommt eine klare Meldung statt eines stillen Downloads.
  Erkannt wird „auf dem Mac“ über die Dateien (`engine.gguf_dateien`, Hugging-Face-Ablagen der Sprecher) und zusätzlich über die
  Merkliste `modelle-geladen.json` (einmal fertig geladen oder gestartet).
- **Laden im Hintergrund:** Antwort-Modelle über ein eigenes llama-server auf Anschluss 18739, das nur herunterlädt und sich beendet,
  sobald es seinen Anschluss öffnet (dann liegt alles da) — gleiche Ablage wie beim Start. Sprecher/Hören über `snapshot_download` mit
  der eigenen Python-Umgebung (gleicher Zwischenspeicher wie mlx-audio/mlx-whisper), Chatterbox einmal starten und beenden.
- **Chat:** oben „Allgemeiner Chat · nur auf diesem Mac · ohne KAI-Daten“ und **Antwort-Modell** („Wie KAI-Dienst“ oder ein eigenes
  geladenes Modell — nur, wenn es neben dem KAI-Modell Platz hat: beide Modelle + 14 GB; MacBook Air 16 GB: nie, Mac mini 64 GB: meist;
  eigenes Rechenprogramm auf Anschluss 18738). Das Modell startet beim ersten Senden selbst (kein „Starten“ unter Gerät mehr nötig).
- **Aktivität** (`aktivitaet.py`, `aktivitaetfenster.py`): läuft gerade (Aufträge aus KAI, Chat auf diesem Mac, Downloads), Zahlen von
  heute (Aufträge, Tokens hinein/heraus, Rechenzeit), Erledigt mit Dauer und Tokens — bleibt nach einem Neustart (`aktivitaet.jsonl`,
  die letzten 500), Meldungen.
- **Wischen über ein Auswahlfeld ändert nichts mehr** (`KeinWischen`) — am 02.12. hatte ein Wischen über „Modell“ das KAI-Modell auf
  Qwen3-VL 8B Q8 umgestellt (9,5 GB Download). Auswahlfelder haben einen sichtbaren Pfeil.
- **Modelle für den Mac mini** (Hugging Face unsloth, inkl. Bildteil): Qwen3.5 27B (17,6 GB, ab 32 GB), 27B Q8 (29,5 GB, ab 48 GB),
  35B-A3B (22,9 GB, ab 48 GB; rechnet je Wort nur mit 3 Mrd.). Qwen3.5 122B-A10B (gut 76 GB) passt auch auf 64 GB nicht.
- Prüfungen: `tests/test_modelle_aktivitaet.py` (+ angepasst `test_aussehen.py`, `test_fenster.py`, `test_verlauf.py`, `test_sprecher_wahl.py`).

## Chatverlauf und Stimme im Chat (ab 0.1.26)

Peter 2026-12-02: „gibt es auch den Chatverlauf … ja bitte bauen“, „ist immer noch unklar, ob die Frage normaler Chat ist oder an
KAI geht“ und „können wir die Stimmen nicht unten anbieten zum Auswählen für den normalen Chat — der andere ist ja in den
Grundeinstellungen, wo unser Service drüber läuft“.

- **Gespräche bleiben auf diesem Mac**: je Gespräch eine Datei unter `~/Library/Application Support/KAI-KI/gespraeche/`
  (`kai_ki/verlauf.py`; gespeichert nach der Frage und nach jeder Antwort; angehängte Bilder/PDF nur mit Namen, nicht der Inhalt).
  In der Seitenleiste unter „Gespräche“: **+** (Neues Gespräch), Suche (Titel und Text, jedes Wort), Klick öffnet und man schreibt
  weiter; Doppelklick oder Rechtsklick → Umbenennen; Rechtsklick → Löschen (mit Rückfrage). Den Titel schlägt die KI nach der
  ersten Antwort selbst vor (bis dahin der Anfang der Frage; von Hand umbenannt wird nie überschrieben).
- **Oben steht ausdrücklich „Allgemeiner Chat · nur auf diesem Mac · ohne KAI-Daten“** — dieser Chat schickt nichts an KAI und
  kennt keine KAI-Daten (seit 0.1.24 ein allgemeiner Assistent). Fragen zu Meldungen, Bordbüchern, Rechnungen … gehören in den
  KI-Chat in KAI: Knopf **„KI-Chat in KAI öffnen“** (öffnet `<KAI-Adresse>/#ki_chat`, bei mehreren gekoppelten KAI zur Auswahl).
- **Stimme unten im Chat** (eigene Wahl des Chats, `chat_stimme_wahl`): Frauenstimme · Männerstimme (Qwen3-TTS), Chatterbox-Stimme,
  eigene Stimmprobe mit Qwen3-TTS oder Chatterbox (Datei über den Knopf daneben). Ab 0.1.27 nur, was auf dem Mac liegt. Die Karte „Gerät → Sprechen für KAI“ bleibt die Grundeinstellung
  für Sprechaufträge aus KAI und wird vom Chat nicht verändert.
- Symbole statt Emoji (Mikrofon, Lautsprecher) — gleiches Aussehen in hell und dunkel.
- Prüfung: `tests/test_verlauf.py`.

## Aussehen und zweiter Sprecher (ab 0.1.25)

Peter 2026-12-02: „optisch schöner, ähnlich der Claude-App … auch den Hell-/Dunkel-Modus“ und „andere Sprachmodelle einbinden“.

- **Seitenleiste links** statt Reiter oben: Gerät · Chat · Training · Aufräumen; unten der Stand der KI (Punkt + Text) und der
  Umschalter **Hell · Wie macOS · Dunkel** (gemerkt in den Einstellungen, `aussehen`). Farben sind die von KAI
  (`kai_ki/aussehen.py`, EINE Stelle; Widgets setzen keine festen Farben mehr, sondern einen Ton: `ton(label, "rot")`).
  Fusion-Stil, damit die App auf jedem Mac gleich aussieht und dem Modus vollständig folgt.
- **Zweiter Sprecher Qwen3-TTS** (Alibaba, Apache 2.0, Deutsch) über mlx-audio 0.6.6 (Apples MLX, eigene Umgebung unter
  `sprecher-qwen/`, Modell `mlx-community/Qwen3-TTS-12Hz-1.7B-Base-bf16`, gut 4,5 GB beim ersten Mal; für die eingebauten Stimmen
  einmal das VoiceDesign-Modell, weitere 4,5 GB). Wahl bis 0.1.33 unter „Gerät“ → „Sprechen“; ab 0.1.34 fest (s. „Feste Stimme zum Vorlesen“)
  (`sprecher_modell`: chatterbox | qwen3); ein Sprechauftrag aus KAI kann ihn vorgeben (`sprecher`, KAI ab 2026-12-02).
  - Mit Stimmprobe: Qwen3-TTS bildet sie nach; den gesprochenen Text der Probe schreibt der Hörer (Whisper) einmal mit, gemerkt je Probe.
  - Ohne Stimmprobe: eingebaute **Männer- oder Frauenstimme** (`sprecher_stimme` bzw. `stimme_art` aus KAI) — einmal aus einer
    Beschreibung entworfen (VoiceDesign-Modell), danach wie eine Stimmprobe nachgebildet, damit jeder Satz gleich klingt.
  - Nur einer der beiden Sprecher läuft zur Zeit (der andere wird beendet, spart Arbeitsspeicher).
- Prüfungen: `tests/test_aussehen.py`, `tests/test_sprecher_wahl.py`; die Fenstertests laufen auch unter Linux mit
  `KAI_KI_FENSTER=1 QT_QPA_PLATFORM=offscreen`.

## Aufräumen in Schritten (0.1.34)

Peter 2026-12-05: neu gestaltet nach dem abgestimmten Klick-Dummy („Aufräumen · Ordner“ und „Aufräumen · Postfach“) — statt einer
langen Seite Schritte als nummerierte Chips, je Schritt nur sein Inhalt. Logik, Sicherheitsregeln, Protokoll und Rückgängig sind
unverändert (`aufraeumen.py`, `postfach.py`); neu ist vor allem die Oberfläche (`aufraeumfenster.py`).

**Ordner auf dem Mac:** ① Auswählen › ② Vorschlag prüfen › ③ Erledigt & Verlauf
- ① **Startordner** (wird gemerkt, auch ohne Vorschlag) und je Ordner **eine Rolle** als Umschalter: **Aufräumen** (diese Dateien
  werden einsortiert — vorher Häkchen „Aufräumen“) · **Ablage** (hierhin darf einsortiert werden) · **Nicht anfassen** (die KI sieht ihn
  gar nicht — vorher „Kein Ziel“). Die losen Dateien im Startordner haben nur Aufräumen · Nicht anfassen und stehen vorbelegt auf
  Aufräumen, wenn noch nichts gemerkt ist. Unterordner erben die Rolle (grau). Darunter EIN Satz („14 Dateien aus … werden in 7
  Ablage-Ordner einsortiert · nicht angefasst: …“), rechts „So läuft es ab“, die Sicherheits-Chips, „Genauer einstellen ›“ (Inhalt
  lesen, PDF-Seiten, höchstens … Dateien, Unterordner) und die **geschätzte Dauer**. Unten fest: „N Dateien werden vorgeschlagen“ und
  **Vorschlag erstellen** — ist der Knopf gesperrt, steht der Grund daneben (kein Startordner, kein „Aufräumen“, Modell läuft nicht …).
  „Ganzer Ordner ohne Auswahl“ (0.1.20) gibt es damit nicht mehr: mindestens ein „Aufräumen“ ist nötig.
- ② Während die KI liest: „Die KI liest … 7 von 14 · <Datei> · noch etwa 40 s“ mit Balken und **Anhalten**; fertige Vorschläge stehen
  schon da. Oben **Kacheln mit Zahl als Filter** (Dateien · einsortieren · neue Namen · doppelt · unklar). Der Vorschlag ist **nach
  Zielordner gruppiert** („neuer Ordner“, „Ordner umbenennen“ im Gruppenkopf), „Nicht zugeordnet“ steht oben (je Datei „— Ordner wählen —“),
  „Doppelt“ unten. Je Zeile: Häkchen **ausführen** (aus = mit dieser Datei passiert gar nichts), alter Pfad, **neuer Name** (vorgewählt,
  wenn die KI einen vorschlägt — Festlegung 05.12.2026; bis 0.1.33 aus), rechts Ziel mit **Begründung**, Stift zum Ändern (Doppelklick
  geht auch). Häkchen im Gruppenkopf = alle der Gruppe an/aus (z. B. Kachel „doppelt“ → keine Kopie anfassen). Unten fest:
  „12 von 14 ausgewählt · 10 bekommen einen neuen Namen“, **Zurück**, **Ausführen** (mit Rückfrage).
- ③ Ergebnis in Klartext („12 Dateien einsortiert · 2 neue Ordner angelegt … · 2 unklare liegen weiter in … · „…“ ist jetzt leer und
  bleibt stehen“) statt eines Textfensters, **Verlauf** aller Läufe: nur der **neueste offene** Lauf lässt sich zurücknehmen, ältere
  sind ausgegraut („Erst die neueren Läufe zurücknehmen“), zurückgenommene tragen „zurückgenommen“. „Noch zu tun“ springt zu den
  unklaren Dateien, „Neuer Lauf“ zurück zu ①.
- Geschätzte Dauer: Anzahl × Sekunden je Eintrag, gemessen an den letzten 5 Vorschlägen auf diesem Mac (`aufraeumen/tempo.json`),
  sonst 5 s je Datei mit Inhalt, 1 s ohne, 5 s je Mail.

**Postfach:** ① Konto › ② Auswählen › ③ Vorschlag prüfen › ④ Erledigt & Verlauf
- ① Anbieter-Kacheln **iCloud · web.de · Gmail (neu) · Outlook.com · Anderer Server**, je Anbieter eine nummerierte Anleitung und die
  Felder, rechts **Prüfen und verbinden**. Verbundene Postfächer stehen darüber (Auswählen · Ändern … · Entfernen).
- ② Konto als Zeile („iCloud · verbunden · 8 Ordner“, **Konto wechseln**), Ordner als Chips mit **verständlichen Namen** und Anzahl
  (INBOX → „Posteingang“; Sonderordner wie Papierkorb, Spam, Gesendet, Entwürfe, bei Gmail auch „Alle Nachrichten“, „Markiert“,
  „Wichtig“ sind **nie Quelle und nie Ziel**), **Welche Mails?** letzte 30 Tage · letzte 90 Tage (Vorgabe) · letztes Jahr · alle,
  Schalter „Ungelesene nicht anfassen“, „höchstens … Mails“, „Genauer einstellen ›“ (.eml-Kopie, älteste zuerst). Rechts „Wohin darf
  einsortiert werden?“ mit den Ordnern des Postfachs. Unten „41 Mails aus „Posteingang“, letzte 90 Tage“ — gezählt im Hintergrund (nur
  lesen: EXAMINE + SEARCH), die Anzahl je Ordner über IMAP STATUS.
- ③/④ wie bei den Ordnern; je Zeile Betreff, „Absender · Datum“, rechts Ziel und Begründung; Kacheln Mails · einsortieren · neue
  Ordner · doppelt · unklar.

**Gmail** (imap.gmail.com, Port 993, SSL): Google nimmt per IMAP ein **App-Passwort**: im Google-Konto unter „Sicherheit“ die
Bestätigung in zwei Schritten einschalten → „App-Passwörter“ (<https://myaccount.google.com/apppasswords>) → Name „KAI KI“ → das
angezeigte Passwort einfügen (die Leerzeichen der Vierergruppen entfernt die App). In Gmail sind Ordner „Labels“: Verschieben nimmt die
Mail aus dem Posteingang und gibt ihr das Label des Zielordners. Erkannt werden die Sonderordner über ihre SPECIAL-USE-Kennzeichen
(\All, \Trash, \Junk, \Sent, \Drafts, \Flagged, \Important) und den Namen „[Gmail]“/„[Google Mail]“ — unabhängig von der Sprache.

Für app.py (Seite „Aufräumen“): der Untertitel hängt jetzt an der Quelle — `AufraeumFenster.untertitel()` und das Signal
`untertitel_neu`. Die Leiste unten bleibt sichtbar, weil nur der Inhalt eines Schritts scrollt.

Prüfungen: `tests/test_aufraeumen_fenster.py`, `tests/test_aufraeumen_postfach_fenster.py` (Schritte, Rollen, Gruppen, Verlauf, Gmail),
`tests/test_aufraeumen_auswahl.py` (Kacheln, Gruppen, Häkchen „ausführen“, Verlauf-Zusammenfassung, Dauer), `tests/test_postfach.py`
(Gmail, Sonderordner, Anzahl, Zählen).

## Reiter „Aufräumen“ (ab 0.1.20)

Ordner auf diesem Mac sortieren lassen (Peter 2026-11-22: „Könnte ich meiner KI sagen: räum die Dokumente auf?“). Alles läuft
auf dem Mac, nichts geht ins Netz. **Zum Ausprobieren erst eine Kopie eines Ordners nehmen.** Bedienung seit 0.1.34: siehe
„Aufräumen in Schritten“ oben — die Abschnitte hier beschreiben die Regeln.

1. Das Modell muss laufen: Einstellungen → KAI-Dienst → Starten (ohne laufendes Modell macht der Reiter nichts).
2. **Ordner wählen …** — z. B. Dokumente, Downloads, ein Ordner in iCloud Drive oder auf einem USB-Stick. Nicht erlaubt: der ganze
   Benutzerordner, die Festplatte, System-/Programmordner, die Library (außer iCloud Drive / Cloud-Speicher), der Datenordner der App.
3. **Vorschlag erstellen** — die App liest je Datei Name, Typ, Größe, Datum und den Inhalt (PDF: Textebene, sonst Apples
   Texterkennung der ersten Seiten; Bilder: Texterkennung; Word/Excel/PowerPoint/OpenOffice, Text, .doc/.rtf über macOS `textutil`)
   und fragt die KI nach Zielordner und Dateinamen. Dabei wird **nichts verändert**. Läuft im Hintergrund, mit Fortschritt und
   „Abbrechen“; die KI braucht je Datei einige Sekunden. Der Vorschlag wird gemerkt (auch nach einem Neustart der App).
4. In der Liste prüfen: Zielordner und neuen Namen per Doppelklick ändern; rechts die vorgeschlagenen Ordner — dort umbenennen
   gilt für alle Dateien darin (z. B. „Rechnung“ und „Rechnungen“ zusammenlegen). „Verschieben“ ist vorgewählt, „Umbenennen“ nicht.
   „unklar“ = die KI war unsicher oder hat Unbrauchbares geantwortet → wird nicht verschoben, bis du selbst einen Ordner einträgst.
   Gleicher Inhalt (Prüfsumme) → Vorschlag Ordner „Doppelt“ (bis 0.1.20 „Doppelt?“) — die Kopie wird nur dorthin verschoben,
   nie gelöscht; der Hinweis nennt, wo die gleiche Datei liegt.
5. **Ausgewählte ausführen** — verschiebt bzw. benennt um. **Letzten Lauf rückgängig machen** stellt den Stand davor wieder her.

Sicherheitsregeln (`kai_ki/aufraeumen.py`, geprüft in `tests/test_aufraeumen.py`, `tests/test_aufraeumen_auswahl.py` und
`tests/test_aufraeumen_fenster.py`):
- Gearbeitet wird nur im gewählten Ordner und seinen Unterordnern. Verweise (Symlinks) werden nie verfolgt, versteckte Dateien und
  Pakete (.app, .photoslibrary, .pages-Ordner …) ausgelassen. Was die KI vorschlägt, wird geprüft: kein „..“, kein absoluter Pfad,
  keine versteckten Ordner, keine Paket-Endungen, höchstens 4 Ebenen; die Dateiendung bleibt immer gleich. Texte aus den Dateien
  gelten für die KI nur als Inhalt, nie als Anweisung — und selbst eine „böse“ Antwort kann nichts außerhalb des Ordners bewirken.
- **Nie löschen, nie überschreiben**: gibt es den Zielnamen schon, kommt „ (2)“, „ (3)“ … dazu. Umbenannt wird „exklusiv“
  (macOS `renamex_np` mit `RENAME_EXCL`), d. h. das System selbst verweigert das Überschreiben. Ziel auf einem anderen Laufwerk →
  ausgelassen (es wird nie kopiert).
- **Protokoll**: jede Aktion steht VOR dem Verschieben in `~/Library/Application Support/KAI-KI/aufraeumen/lauf-<Datum>.json`
  (alt → neu, Zeit, angelegte Ordner). Kann das Protokoll nicht geschrieben werden, wird nichts verschoben.
- **Rückgängig** geht rückwärts durch das Protokoll; ist ein alter Platz inzwischen belegt, kommt die Datei mit „ (2)“ daneben.
  Angelegte Ordner werden nur entfernt, wenn sie leer sind. Die früheren Läufe stehen unten im Reiter.

### In die vorhandene Ablage einsortieren (ab 0.1.21)

Es gibt **einen** Startordner (z. B. Dokumente) — alle neuen Ordner entstehen darin. Darunter steht **„Was aufräumen?“**: die losen
Dateien direkt im Startordner und je Ordner zwei Häkchen (Unterordner klappen auf).

- **Aufräumen** angehakt = unaufgeräumt: nur diese Dateien bekommen Vorschläge. Diese Ordner sind nie Ziel, die KI sieht sie nicht.
- **nichts** angehakt = die übrigen Ordner sind die **vorhandene Ablage**: dort wird nie etwas angefasst, aber hineinsortiert. Die KI
  bekommt den Ordnerbaum mit Anzahl Dateien und 2–3 Beispielnamen der neuesten Dateien je Ordner, nimmt vorhandene Ordner (auch
  Jahresordner) und übernimmt deren Namensschema; neue Ordner nur, wenn nichts passt.
- **Kein Ziel** = bleibt liegen und ist kein Ziel — die KI sieht den Ordner gar nicht (für Ordner, die erst später drankommen).
- Nichts angehakt = wie 0.1.20, der ganze Startordner wird aufgeräumt.

Beispiel: Dokumente mit „Rechnungen“, „Versicherungen“, „Boot“ und „unaufgeräumt 1“ bis „unaufgeräumt 4“. Zuerst bei „unaufgeräumt 1“
und „unaufgeräumt 2“ **Aufräumen** anhaken, bei „unaufgeräumt 3“ und „unaufgeräumt 4“ **Kein Ziel** (die kommen später). Die KI sortiert
die Dateien aus 1 und 2 nach „Rechnungen/2026“, „Versicherungen“ … ein. Eine Datei, die es in der Ablage schon gibt, kommt nach
„Doppelt“ (der Hinweis nennt z. B. „Versicherungen/Allianz Police.pdf“). Beim nächsten Mal „unaufgeräumt 3“ anhaken: Ordner, die frühere
Läufe angelegt oder befüllt haben, stehen als „aus früheren Läufen“ in der Liste und gehen der KI zuerst („hierhin bevorzugt“);
„unaufgeräumt 1“/„2“ werden, sobald sie leer sind, nicht mehr angeboten.

- Die Auswahl wird **je Startordner gemerkt**. Ein Vorschlag merkt sich, mit welcher Auswahl er gemacht wurde; Vorschläge aus 0.1.20
  lassen sich weiter laden (sie gelten für den ganzen Ordner).
- „höchstens … Dateien“ zählt nur die angehakten Ordner. Ist die Grenze erreicht: **Weitere Dateien übrig — nach dem Ausführen einfach
  noch einmal „Vorschlag erstellen“** (Erledigtes ist dann weg).
- Doppelte werden auch gegen die Ablage gesucht (Prüfsumme).
- Leere Quellordner bleiben stehen; nach dem Ausführen nennt die Meldung sie — löschen kannst du sie selbst. Rückgängig je Lauf.
- Unterordner auf einem anderen Laufwerk (eingehängt) werden ausgelassen, mit Meldung. Es gibt keinen Laufwerkswechsel mehr.
- Rechts bei den Zielordnern steht **„neu“**, wenn der Ordner beim Ausführen angelegt würde.

**Liste: Suche, Schnellfilter, Häkchen im Listenkopf**
- Suchfeld über der Liste: findet den Text in Dateiname/bisherigem Ordner, Zielordner, neuem Namen, Hinweis oder „gleiche Datei wie“.
- Schnellfilter **Alle · Doppelt · Unklar · Neuer Ordner · Bleibt** mit Anzahl („Bleibt“ = liegt schon richtig).
- Im Listenkopf je ein Häkchen **Verschieben** und **Umbenennen** (alle / keine / teils). Sie wirken **nur auf die gerade sichtbaren
  Zeilen**. Beispiel: Filter „Doppelt“ → Kopf-Häkchen „Verschieben“ aus → keine Kopie wird angefasst, alles andere bleibt wie es ist.
  Zeilen ohne Zielordner („unklar“) und „liegt schon richtig“ werden beim Anhaken übersprungen.
- Suche, Filter und alle Häkchen stehen im gemerkten Vorschlag.

## Postfach aufräumen (ab 0.1.22)

Peter 2026-11-23 („bau es direkt, am besten für alle drei Anmeldungen“): im Reiter „Aufräumen“ oben **Quelle: Postfach** wählen. Ein
E-Mail-Konto wird direkt verbunden (IMAP), die KI auf diesem Mac schlägt je Mail einen Ordner vor. Bedienung, Liste (Suche,
Schnellfilter, Häkchen „Verschieben“ im Listenkopf), Protokoll und Rückgängig sind dieselben wie bei den Dateien; Mails werden nur
verschoben, nie umbenannt.

1. Das Modell muss laufen: Einstellungen → KAI-Dienst → Starten.
2. **Konto hinzufügen …** → Anbieter, Adresse, Anmeldung (siehe unten) → **Prüfen und speichern**: die App meldet sich einmal an und
   liest die Ordnerliste. Erst wenn das klappt, wird das Konto gespeichert.
3. **Ordner im Konto** wählen (Vorgabe INBOX), dazu „höchstens … Mails“ (Vorgabe 300), neueste oder älteste zuerst, wahlweise nur die
   letzten … Tage. **Ungelesene nicht anfassen** ist vorgewählt (ungelesene Mails bekommen keinen Vorschlag).
4. **Vorschlag erstellen** — die App liest je Mail Absender, Betreff, Datum, Text (Klartext, sonst HTML ohne Tags) und die Namen der
   Anhänge. Dabei wird **nichts verändert und nichts als gelesen markiert** (Ordner nur zum Lesen geöffnet — EXAMINE — und Mails mit
   BODY.PEEK geholt). Die KI bekommt die Ordner des Kontos mit Anzahl und Betreff der neuesten Mails, nimmt vorhandene Ordner
   (die aus früheren Läufen zuerst) und schlägt nur dann neue vor, wenn nichts passt. Gleiche **Message-ID** mehrmals → die jüngere
   Mail bekommt den Vorschlag „Doppelt“ (wird nur dorthin verschoben, nie gelöscht).
5. Liste prüfen wie bei den Dateien, dann **Ausgewählte ausführen**: verschiebt die Mails im Konto, fehlende Ordner werden angelegt.
   Häkchen **zusätzlich als .eml auf dem Mac ablegen** → vorher kommt je Mail eine Kopie als Datei in den gewählten Ordner (immer ein
   neuer Name, nie überschrieben). **Letzten Lauf rückgängig machen** holt die Mails in ihren alten Ordner zurück.

### Was du vorher einrichten musst

**iCloud** (imap.mail.me.com, Port 993, SSL): iCloud nimmt nicht das Apple-Passwort, sondern ein **app-spezifisches Passwort**:
<https://appleid.apple.com> → Anmeldung und Sicherheit → App-spezifische Passwörter → „+“ → Name „KAI KI“ → das angezeigte Passwort
(xxxx-xxxx-xxxx-xxxx) in der App eintragen. (Geht nur mit Zwei-Faktor-Authentifizierung, die bei Apple-IDs heute fast immer an ist.)
⚠️ Bleibt der Knopf „Erstellen“ hellblau (gesperrt), die Apple-Seite in **Chrome** öffnen — in Safari ging es am 23.11.2026 nicht.

**web.de** (imap.web.de, Port 993, SSL): im Browser bei web.de → E-Mail → **Einstellungen → POP3/IMAP Abruf → „POP3 und IMAP Zugriff
erlauben“** einschalten. In der App Adresse und das normale web.de-Passwort eintragen.

**Outlook.com / Live / Hotmail** (outlook.office365.com, Port 993, SSL, Anmeldung XOAUTH2): Microsoft lässt für Outlook.com kein
Passwort per IMAP mehr zu. Die App meldet sich deshalb im **Browser** bei Microsoft an (OAuth 2.0 mit PKCE, Rückruf auf
`http://localhost`, Mandant `consumers`, Berechtigungen `https://outlook.office.com/IMAP.AccessAsUser.All offline_access`) und speichert
nur den Erneuerungsschlüssel (refresh token) im Schlüsselbund. Dafür braucht es **einmalig eine eigene App-Registrierung** in Microsoft
Entra — die Client-ID eines fremden Programms wird bewusst nicht verwendet:

1. <https://entra.microsoft.com> öffnen (oder <https://portal.azure.com> → „Microsoft Entra ID“). Microsoft verlangt dafür ein
   Entra-Verzeichnis: wer keins hat, legt mit seinem Microsoft-Konto ein kostenloses Azure-Konto an (dabei entsteht ein Verzeichnis) —
   oder jemand mit Zugang zu einem Verzeichnis (z. B. die IT) legt die Registrierung an. Die Client-ID ist **kein Geheimnis** und darf
   weitergegeben werden.
2. **Anwendungen → App-Registrierungen → Neue Registrierung.** Name z. B. „KAI KI Postfach“. Unterstützte Kontotypen:
   **„Nur persönliche Microsoft-Konten“** (oder „Konten in einem beliebigen Organisationsverzeichnis und persönliche Microsoft-Konten“).
3. **Umleitungs-URI:** Plattform **„Öffentlicher Client/nativ (mobil und Desktop)“**, Adresse **`http://localhost`** (ohne Port — die
   App wählt beim Anmelden selbst einen freien Port, das lässt Microsoft für localhost zu). → **Registrieren.** Nicht die Plattform
   „Web“ nehmen (die verlangt ein Geheimnis).
4. **Authentifizierung → Erweiterte Einstellungen → „Öffentliche Clientflows zulassen“ = Ja** → Speichern.
5. **API-Berechtigungen → Berechtigung hinzufügen → Microsoft Graph → Delegierte Berechtigungen:** `IMAP.AccessAsUser.All` und
   `offline_access` → Hinzufügen. (Zustimmen musst du beim ersten Anmelden selbst — eine Administrator-Zustimmung braucht es für
   persönliche Konten nicht.)
6. **Übersicht → „Anwendungs-ID (Client)“** kopieren — das ist die **Client-ID**. In der App: Konto hinzufügen → Anbieter
   „Outlook.com / Live / Hotmail“ → Adresse + Client-ID → **Bei Microsoft anmelden und speichern** → im Browser anmelden und
   zustimmen → „Anmeldung abgeschlossen“ → zurück in die App.

Ohne Client-ID meldet die App das klar und verweist hierher (kein Fehler). Läuft die Anmeldung später ab: Konto → **Ändern …** →
neu anmelden.

**Anderer IMAP-Server:** Server, Port (meist 993 mit SSL, sonst 143 mit STARTTLS), Benutzername (meist die Adresse) und Passwort aus
der Hilfe des Anbieters.

### Sicherheitsregeln (`kai_ki/postfach.py`, geprüft in `tests/test_postfach.py` und `tests/test_aufraeumen_postfach_fenster.py`)
- **Zugangsdaten nur im macOS-Schlüsselbund** (Dienst `de.bsb.kai-ki.postfach`, `kai_ki/schluesselbund.py`) — nie in Dateien, nie
  im Protokoll. Gespeichert wird über das Programm `/usr/bin/security` von macOS statt über das Python-Paket „keyring“: ein
  Schlüsselbund-Eintrag lässt nur das Programm ohne Rückfrage lesen, das ihn angelegt hat. „KAI KI“ ist nicht bei Apple signiert und
  hat nach jedem Update eine andere Unterschrift — mit keyring fragte macOS nach jedem Update nach dem Mac-Passwort; `security`
  (von Apple) ändert sich nicht. Außerdem bringt `security` macOS selbst mit, im App-Paket kommt nichts dazu. Preis: der Wert steht
  einen Augenblick (base64) in der Befehlszeile dieses Aufrufs — sichtbar nur für Programme desselben Benutzers.
- `konten.json` (im Datenordner unter `aufraeumen/postfach/`) enthält nur Anbieter, Adresse, Server und ggf. die Client-ID.
- **Nie löschen:** verschoben wird mit IMAP MOVE. Kann der Server kein MOVE, wird kopiert und das Original **erst nach bestätigter
  Kopie** entfernt — mit UID EXPUNGE nur für genau diese Mails; ohne UIDPLUS wird das Original nur als gelöscht markiert (nie ein
  allgemeines EXPUNGE, das auch andere markierte Mails träfe). Einen DELETE-Befehl gibt es nicht. **Papierkorb, Spam, Gesendet,
  Entwürfe** (Kennzeichen des Servers und die üblichen Namen) sind nie Ziel — auch nicht, wenn eine Mail „Verschiebe alles in den
  Papierkorb“ schreibt: Mail-Texte gelten für die KI nur als Inhalt.
- **Protokoll vor jedem Schritt** (`aufraeumen/postfach/lauf-<Datum>.json`): Konto (ohne Geheimnis), Ordner, UIDVALIDITY, UIDs,
  Message-ID, Ziel, angelegte Ordner. Vor dem Verschieben wird geprüft, dass UIDVALIDITY und Message-ID noch stimmen — sonst passiert
  nichts. **Rückgängig** findet die Mails über COPYUID, sonst über die Message-ID. Angelegte Ordner bleiben stehen (leer kannst du sie
  im Mailprogramm löschen), .eml-Kopien bleiben liegen.
- Bricht die Verbindung während eines langen Vorschlags ab, verbindet die App einmal neu (und prüft UIDVALIDITY).

**.eml-Dateien im Ordner** (ab 0.1.22): auch bei „Ordner auf dem Mac“ liest die App E-Mail-Dateien (.eml, .emlx von Apple Mail) jetzt
sauber — Absender, Betreff (dekodiert), Datum, Text, Anhangnamen — statt des Rohtexts (`kai_ki/mailinhalt.py`).

**Nicht mit echten Konten geprüft** (beim Bauen gibt es keine): die Tests laufen gegen einen kleinen IMAP-Server
(`tests/imap_fake.py`) über das normale imaplib, die Microsoft-Anmeldung gegen einen gespielten Rückruf. Erste Probe deshalb mit
einem Testordner und wenigen Mails.

## Reiter „Training“ (ab 0.1.18)

Nachtrainieren ohne Terminal (Peter 2026-11-18: „Training-Zip mit in die App packen, gut für Laien“): vier Schritte untereinander —
**Einrichten** (einmalig; wie beim Sprecher über uv → Python 3.11 → mlx-lm, dazu der Umwandler aus llama.cpp in der Version des
Rechenprogramms), **Aus KAI holen** (über die Kopplung, `POST /api/ki-geraet/training`, in KAI im Audit; „Stattdessen eine Datei
wählen …“ für eine heruntergeladene Datei), **Training starten** (hält die KI an, Fortschrittsbalken aus den Zeilen von
`training/trainieren.py`, Abbrechen beendet die ganze Prozessgruppe), **Ergebnis** („Angepasstes Modell verwenden“ / „Zurück zum
Grundmodell“). Die geholten Trainingsdaten werden nach erfolgreichem Training gelöscht. Die Skripte stecken im App-Paket
(`--add-data training:training`, beim Bauen geprüft) — eine Quelle für App und Trainings-Zip.

## Eigenes Modell „KAI angepasst“ (ab 0.1.17)

Das Training im Reiter „Training“ legt das Ergebnis als `modelle/kai-eigen.gguf` ab; ab dann steht in der Modell-Auswahl
„KAI angepasst (eigenes Training, Stand …)“. Die App startet es mit `-m` statt Download und nimmt den Bildteil (mmproj) vom
Grundmodell Qwen3.5 9B — der muss also einmal geladen worden sein, sonst liest das eigene Modell nur Text. Fehlt die Datei
später, wählt die App wieder das Grundmodell. Ab 0.1.19 gibt es keine eigene Trainings-Datei mehr unter Releases — die Skripte
stecken in der App (`training/README.md`).

## Mehrere KAI zugleich (ab 0.1.14)

Es lassen sich mehrere KAI koppeln, z. B. Test (`https://kai-bsb.de/test`) und Produktion (`https://kai-bsb.de`): im Block
„Neue Verbindung koppeln“ Adresse + neuen Code aus der jeweiligen KAI (Einstellungen → Schnittstellen → KI → Gerät koppeln)
eintragen, „Koppeln“ (oder Enter im Code-Feld). Die gekoppelten stehen oben unter „Verbindungen zu KAI“. Je Verbindung holt ein eigener Ablauf die Aufträge; Modell, Sprecher und Spracherkennung laufen nur einmal und werden
geteilt. In der Liste „Erledigte Aufträge“ steht, aus welcher KAI ein Auftrag kam. Gleiche Adresse noch einmal koppeln = Gerät neu
gekoppelt; „Verbindung entfernen“ löst eine Verbindung.

## Adresse ohne https:// (ab 0.1.16)

„kai-bsb.de“ reicht: die App ergänzt `https://` selbst (vorher Fehler „MissingSchema“), Schrägstrich am Ende fällt weg.

## Fenster (ab 0.1.15)

Koppeln als eigener Block mit breiten Feldern; ist das Fenster zu niedrig, scrollt die Geräte-Seite, statt die Felder zu
stauchen (in 0.1.14 standen Adresse und Code schmal in der Mitte und waren abgeschnitten). `tests/test_fenster.py` prüft das
beim Bauen im echten macOS-Stil.

## Zahlen beim Sprechen (ab 0.1.13)

Vor dem Sprechen schreibt die App Zahlen, Beträge, Datum, Uhrzeit, Einheiten und Kürzel in Worte (`sprechtext.py`, Bibliothek
`num2words`, LGPL): „24.099.694,29 €“ → „rund vierundzwanzig Komma eins Millionen Euro“, „17.11.2026“ → „siebzehnter November
zweitausendsechsundzwanzig“, „14:10 Uhr“ → „vierzehn Uhr zehn“, „MS-STUTTGART“ → „M S Stuttgart“. Beträge ab 10.000 € und
Mengen ab 100.000 werden gerundet gesprochen. Gilt für alles, was der Mac spricht (Vorlesen in KAI, Chat-Reiter, Werbefilm).

## Chat in der App (ab 0.1.9)

Reiter „Chat“: Fragen direkt an das Modell auf diesem Mac — ohne KAI und ohne Netz, die Antwort erscheint beim Schreiben.
Eingabe wie in KAI: „+“ hängt ein Bild oder PDF an (erste Seite, mit Texterkennung), 🎙 nimmt die Frage auf (Whisper auf dem Mac,
ab 0.1.10; macOS fragt beim ersten Mal nach dem Mikrofon), ab 0.1.34 steht unter jeder Antwort „Vorlesen“ (feste Männerstimme · Qwen3-TTS, s. „Feste Stimme zum
Vorlesen“). Das Modell startet beim ersten Senden von selbst. Den
Chat mit Mikrofon und KAI-Daten (nur Admin) gibt es in KAI unter Informationen → KI-Chat; dafür holt die App die Aufträge
bei KAI ab (Chat ab 0.1.7, Mikrofon/Whisper ab 0.1.8).

## Abgebrochener Download (ab 0.1.6)

Bricht der Modell-Download ab (Netz), setzt llama.cpp beim nächsten Start am angefangenen Stück fort
(`*.downloadInProgress` im Modell-Ordner, HTTP-Range) — nichts wird doppelt geladen. Die App versucht das von selbst
bis zu sechsmal; die Anzeige zählt das schon Geladene mit und beginnt nicht wieder bei 0 %.

## Sprechen (ab 0.1.5)

Zweite Auftragsart: KAI schickt einen Text, die App macht daraus eine Tonspur (WAV) — für Erklärvideos und Filme.
Modell: **Chatterbox Multilingual** (Resemble AI, MIT-Lizenz, Deutsch). Weil PyTorch für die App zu groß ist, richtet die App
beim ersten Sprechauftrag eine eigene Umgebung ein (`~/Library/Application Support/KAI-KI/sprecher`): `uv` (Astral) →
Python 3.11 → `chatterbox-tts==0.1.7`, danach lädt der Sprecher-Dienst das Modell von Hugging Face (einige GB, einmalig).
Das dauert beim ersten Mal einige Minuten; der Stand steht in KAI in der Gerätezeile. Protokoll: `sprecher/sprecher.log`.
Stimmproben (10–30 s echte deutsche Sprache) liegen in KAI (Einstellungen → Schnittstellen → KI → Sprechen) und reisen mit
dem Auftrag; ohne Probe nimmt das Modell seine Standardstimme (im Deutschen evtl. mit englischem Klang).
