# Cheat Sheet: Q3 HE · Herdr · Ghostty

## Tastatur: Agentenmodus (Kabel, Mac und Windows)

| Taste | Wirkung |
|---|---|
| **Fn+^** | Agentenmodus an/aus |
| **Fn+1 … Fn+0** | zum Agenten auf dieser Taste springen (Pane + Fenster) |
| 1 … 0 ohne Fn | normale Ziffern |
| Fn halten | Slots leuchten heller |

| Rückmeldung | Bedeutung |
|---|---|
| <span class="sw magenta"></span> Welle 1 → 0, Magenta | Modus an |
| <span class="sw amber"></span> Welle 0 → 1, Bernstein | Modus aus |
| <span class="sw red"></span> 1–0 blinken 3× rot | kein Helper erreichbar |

| Farbe | Status | Bedeutung |
|---|---|---|
| <span class="sw magenta"></span> Telekom-Magenta, pulsiert langsam | `working` | arbeitet |
| <span class="sw red"></span> Rot, atmet | `blocked` | braucht dich (Freigabe, Frage) |
| <span class="sw green"></span> Grün, dimmt ab | `done` | fertig, noch nicht angesehen |
| <span class="sw white"></span> gedimmtes Weiß | `idle` | bereit, Ergebnis gesehen |
| <span class="sw amber"></span> Bernstein | `unknown` | Status unklar |
| normale Beleuchtung | – | Slot frei |

Slots folgen Herdrs Reihenfolge Workspace → Tab → Pane, nur Panes mit Agent zählen.
Grün endet, sobald du die Pane fokussierst (Klick, Ctrl+B H/J/K/L oder Fn+Ziffer).

## Tastatur: Fn-Ebene

| Taste | Wirkung |
|---|---|
| Fn+Tab · Fn+Knopf drücken · Fn+Licht-Taste | RGB an/aus |
| Fn+Q / Fn+A | Lichteffekt vor / zurück |
| Fn+W / Fn+S · Fn+Knopf drehen | Helligkeit + / − |
| Fn+E / D · Fn+R / F · Fn+T / G | Farbton · Sättigung · Tempo + / − |
| Fn+F1 … F12 | Mac: F-Tasten · Windows: Medien |
| Fn+ß / Fn+´ | ( ) |
| Fn+Ü / Fn++ | { } |
| Fn+Ä / Fn+# | [ ] |
| Fn+- | \| |
| Fn+1 / 2 / 3 · Fn+4 | Bluetooth-Host · 2,4 GHz (Funkmodus) |
| Fn+B · Fn+N | Akkustand · NKRO |

## Herdr: Präfix Ctrl+B, loslassen, dann Taste

| Taste | Wirkung |
|---|---|
| V / - | Pane rechts / unten teilen |
| H J K L | Pane links / unten / oben / rechts |
| Tab / Shift+Tab | nächste / vorige Pane |
| Z | Pane zoomen an/aus |
| X | Pane schließen |
| C · Shift+T | neuer Tab · Tab umbenennen |
| N / P · 1–9 | nächster / vorheriger Tab · Tab direkt |
| W · Shift+N | Workspaces · neuer Workspace |
| G | Agenten-Suche (b/w/i/d filtert blocked/working/idle/done) |
| Alt+G | geänderte Dateien (lazygit, siehe unten) |
| B | Seitenleiste ein/aus |
| R | Größe ändern |
| [ | Kopiermodus |
| Q | trennen, Agenten laufen weiter |
| ? | Hilfe |

| Befehl | Wirkung |
|---|---|
| `herdr` | starten oder wieder anhängen |
| `herdr status` | Client/Server-Status |
| `herdr agent list` | Agenten mit Status (JSON) |
| `herdr server stop` | alles beenden; Layout und Claude-Sessions kommen beim nächsten `herdr` zurück, laufende Arbeit nicht |
| `herdr integration status` | Agenten-Integrationen |
| `brew upgrade herdr` · `herdr update` | Update (Mac · Windows) |

## lazygit: geänderte Dateien (Ctrl+B, Alt+G)

| Taste | Wirkung |
|---|---|
| ↑ ↓ | Datei wählen, rechts der Diff |
| Enter · Esc | Datei zeilenweise ansehen · zurück |
| Leertaste | Datei stagen / unstagen |
| c | committen |
| d | Änderungen der Datei verwerfen (fragt nach) |
| q | schließen |

## Ghostty

| Taste | Wirkung |
|---|---|
| Home / End (Cmd+← / →) | Zeilenanfang / -ende |
| Alt+← / Alt+→ | Wort zurück / vor |
| Cmd+Backspace | Zeile löschen |
| Cmd+↑ / Cmd+↓ | zum vorigen / nächsten Prompt |
| Cmd+F · Cmd+K | suchen · Bildschirm leeren |
| Cmd+T · Cmd+N · Cmd+W | neuer Tab · neues Fenster · schließen |
| Cmd+1 … 9 · Ctrl+Tab | Tab wählen · nächster Tab |
| Cmd+D / Cmd+Shift+D | Split rechts / unten |
| Cmd+Alt+Pfeile · Cmd+Shift+Enter | Split wechseln · Split zoomen |
| Cmd++ / Cmd+- / Cmd+0 | Schrift größer / kleiner / normal |
| Cmd+, · Cmd+Shift+, | Konfiguration öffnen · neu laden |

Für Agenten Herdr-Panes statt Ghostty-Splits nutzen: nur Herdr-Panes erscheinen auf der Tastatur.

## Helper (im Ordner `tools/herdr_keys`, Präfix `.venv/bin/python -m herdr_keys`, Windows `.venv\Scripts\python …`)

| Befehl | Wirkung |
|---|---|
| `autostart status` | läuft der Helper? |
| `autostart install` / `uninstall` | Autostart an / aus (stoppt bzw. startet den Helper) |
| `off` | Tastatur sofort in den Normalbetrieb |
| `devices` | Tastatur gefunden? (`Raw-HID-Schnittstellen: 1`) |
| `selftest` | Protokoll- und Logiktests |
| `demo static` · `cycle` · `shift` · `working` | Testanzeige ohne Herdr (vorher `autostart uninstall`) |
| `tail -f ~/Library/Logs/herdr_keys.log` | Log mitlesen |

Windows-Log: `%LOCALAPPDATA%\herdr_keys\herdr_keys.log`. Schalterzustand: `~/.config/herdr_keys/state.json`.

## Bauen und flashen (im Repo-Ordner)

```sh
docker run --rm -v "$PWD":/qmk_firmware -w /qmk_firmware ghcr.io/qmk/qmk_cli sh -c \
  'git config --global --add safe.directory "*"; /opt/uv/tools/qmk/bin/python3 -m pip install -q -r requirements.txt; make keychron/q3_he/iso_encoder:my_led_fn'
dfu-util -l    # Esc halten + Kabel einstecken → 0483:df11 muss erscheinen
dfu-util -d 0483:df11 -a 0 -s 0x08000000:leave -D .build/keychron_q3_he_iso_encoder_my_led_fn.bin
```

Esc beim Einstecken setzt das EEPROM zurück (RGB-Modus, HE-Einstellungen). Der Helper verbindet sich nach dem Flash von selbst neu.
Windows: Befehle siehe README, `dfu-util` braucht den WinUSB-Treiber (Zadig).
