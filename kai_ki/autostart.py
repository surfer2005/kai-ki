"""„Beim Anmelden starten“ (0.1.38, Peter 2026-12-09: auf dem neuen Mac mini soll KAI KI nach einem Neustart von selbst starten).

Weg: ein LaunchAgent des Benutzers `~/Library/LaunchAgents/de.bsb.kai-ki.plist` mit RunAtLoad, der `open -a "<Pfad der App>"` ruft.
macOS liest die Datei bei jeder Anmeldung — Schalter an = Datei schreiben, aus = Datei löschen; der Zustand IST die Datei (wirkt ab
der nächsten Anmeldung, kein launchctl nötig). Der saubere Apple-Weg (SMAppService / Anmeldeobjekte) braucht eine bei Apple signierte
App — unsere ist nur ad hoc signiert (`codesign --sign -`), deshalb der LaunchAgent.

`open -a` statt der ausführbaren Datei: so startet die App wie mit Doppelklick (eine Instanz, richtiges Dock-/Menüleisten-Verhalten);
läuft sie schon, passiert nichts."""
import os
import plistlib
import sys
from pathlib import Path

KENNUNG = "de.bsb.kai-ki"
STANDARD_APP = Path("/Applications/KAI KI.app")
HINWEIS = ("Damit der Mac nach einem Neustart ohne Kennwort weiterarbeitet, zusätzlich in den Systemeinstellungen ‚Automatisch "
           "anmelden‘ und unter Energie ‚Nach Stromausfall automatisch starten‘ einschalten.")


def plist_pfad(heim: Path | None = None) -> Path:
    """Tests setzen KAI_KI_HEIM, damit nie die echte ~/Library angefasst wird."""
    heim = heim or (Path(os.environ["KAI_KI_HEIM"]) if os.environ.get("KAI_KI_HEIM") else Path.home())
    return heim / "Library" / "LaunchAgents" / f"{KENNUNG}.plist"


def app_pfad(executable: str | None = None, gefroren: bool | None = None) -> Path:
    """Pfad der laufenden App (PyInstaller-Bundle: …/KAI KI.app/Contents/MacOS/KAI KI → …/KAI KI.app); aus der Quelle gestartet
    oder unbekannt: /Applications/KAI KI.app."""
    gefroren = getattr(sys, "frozen", False) if gefroren is None else gefroren
    exe = Path(executable or sys.executable)
    if gefroren:
        for p in exe.parents:
            if p.suffix == ".app":
                return p
    return STANDARD_APP


def inhalt(app: Path) -> dict:
    return {
        "Label": KENNUNG,
        "ProgramArguments": ["/usr/bin/open", "-a", str(app)],
        "RunAtLoad": True,
        "ProcessType": "Interactive",
    }


def ist_an(heim: Path | None = None) -> bool:
    return plist_pfad(heim).is_file()


def setzen(an: bool, heim: Path | None = None, app: Path | None = None) -> None:
    """an = Datei schreiben (Ordner anlegen), aus = Datei löschen."""
    datei = plist_pfad(heim)
    if not an:
        datei.unlink(missing_ok=True)
        return
    datei.parent.mkdir(parents=True, exist_ok=True)
    tmp = datei.with_suffix(".plist.tmp")
    with open(tmp, "wb") as f:
        plistlib.dump(inhalt(app or app_pfad()), f)
    os.replace(tmp, datei)


def nachziehen(heim: Path | None = None, app: Path | None = None) -> bool:
    """Beim Start: ist der Schalter an, aber die App liegt woanders (verschoben, neue Fassung an anderem Ort), den Pfad in der Datei
    berichtigen. → True, wenn neu geschrieben."""
    datei = plist_pfad(heim)
    if not datei.is_file():
        return False
    ziel = app or app_pfad()
    try:
        with open(datei, "rb") as f:
            alt = plistlib.load(f)
    except Exception:
        alt = {}
    if alt == inhalt(ziel):
        return False
    setzen(True, heim, ziel)
    return True
