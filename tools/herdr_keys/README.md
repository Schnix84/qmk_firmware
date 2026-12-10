# herdr_keys

Herdr agent status on the number row of the Keychron Q3 HE ISO (`keychron/q3_he/iso_encoder:my_led_fn`).
Keys 1–9, 0 show up to ten [Herdr](https://herdr.dev) agents; Fn+digit jumps to the agent shown on that key,
also from another app. Digits without Fn keep typing digits.

The helper runs all the time (macOS LaunchAgent or Windows Task Scheduler, see below) and costs next to nothing
while no Herdr server runs. **Fn+^** (key left of 1) is the on/off switch; the helper
remembers it across Herdr and helper restarts (`~/.config/herdr_keys/state.json`).

| Situation | Keys 1–0 | Fn+1–0 |
|---|---|---|
| switched on, Herdr running | agent slots | jump |
| switched on, no Herdr server | normal lighting | as before |
| switched off | normal lighting | as before |
| helper not running / keyboard on Bluetooth or 2.4 GHz | normal lighting | as before |

Fn+^ shows a wave over 1–0: **on** runs 1 → 0 in Telekom magenta, **off** runs 0 → 1 in amber.
Without a running helper Fn+^ blinks 1–0 three times red instead. In Bluetooth / 2.4 GHz
mode Fn+^ and Fn+1–4 keep their old function.

The firmware falls back to normal behaviour 3 s after the last status report
(helper killed, cable pulled, host asleep).

## Setup (macOS)

```sh
brew install herdr dfu-util
brew install --cask ghostty               # recommended terminal, see below
cd tools/herdr_keys
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m herdr_keys selftest
.venv/bin/python -m herdr_keys devices    # needs: Raw-HID-Schnittstellen: 1
```

## Usage

```sh
.venv/bin/python -m herdr_keys autostart install   # once: start at login, restart on crash
herdr                                               # in Ghostty: start or attach the Herdr session
```

Log: `~/Library/Logs/herdr_keys.log`. For a foreground run (debugging) use
`autostart uninstall` first, then `.venv/bin/python -m herdr_keys run`.

| Command | Purpose |
|---|---|
| `run` | mirror Herdr agents onto the keyboard (`--no-window`: focus the pane only) |
| `autostart install\|uninstall\|status` | start `run` at login: LaunchAgent (macOS), Task Scheduler (Windows) |
| `off` | switch the keyboard back to normal right now |
| `demo static\|cycle\|shift` | test data instead of Herdr (`--dry-run` without keyboard) |
| `devices` | list Keychron HID interfaces |
| `selftest` | protocol and logic tests |

### Slots

The first ten agents of `herdr agent list` fill keys 1–9, 0 in Herdr's layout order
(workspace → tab → pane). A status change never reorders slots; when an agent ends,
the ones behind it move up. Plain shell panes are not agents and take no slot.

| Colour | Herdr status | Meaning |
|---|---|---|
| Telekom magenta, slow pulse | `working` | agent is working |
| red, breathing | `blocked` | agent waits for an approval or answer |
| green, fading to a dim glow | `done` | finished while you were not looking |
| dim white | `idle` | ready for input, result already seen |
| amber | `unknown` | agent present, status not recognised |
| normal lighting | – | free slot |

Herdr itself only reports `done` for completions nobody could see; a pane sitting
visibly next to the focused one counts as seen. The helper therefore also shows green
when an agent finishes in a pane that is not focused, until you focus that pane
(click, Ctrl+B h/j/k/l, or Fn+digit) or the agent starts working again.

Holding Fn brightens the slot colours. With RGB switched off (RGB_TOG) the firmware turns
RGB on in RAM only with a black base while the helper runs, so only the slots light up;
the saved RGB setting is never changed. RGB keys and VIA/Launcher always act on the
real setting (after a VIA change this display pauses for 30 s).

### Jump (Fn+digit)

1. The helper checks that the pane still hosts exactly the agent that was on display
   (pane id + agent session); a stale or empty slot does nothing.
2. `herdr agent focus <pane>` selects the pane (and marks a `done` agent as seen).
3. The terminal tab running the Herdr client is brought to the front: Ghostty or
   Terminal.app, found by its tty. If no Herdr window is open, a new Ghostty window
   runs `herdr`. macOS asks once for Automation permission.
   Windows: see [Windows](#windows).

No key press, Enter or text ever reaches the agent or the previously active app.

### Terminal

Ghostty is recommended: it maps Cmd+←/→ (the Home/End keys in Mac mode), Cmd+Backspace
and Option+←/→ to line/word editing by default. Terminal.app does not pass Cmd
shortcuts to programs at all.

## Build and flash (macOS)

```sh
# build (same image as CI), from the repository root
docker run --rm -v "$PWD":/qmk_firmware -w /qmk_firmware ghcr.io/qmk/qmk_cli sh -c \
  'git config --global --add safe.directory "*"; /opt/uv/tools/qmk/bin/python3 -m pip install -q -r requirements.txt; make keychron/q3_he/iso_encoder:my_led_fn'

# bootloader: hold Esc while plugging in the cable (cable mode).
# Note: this also resets the EEPROM (VIA changes, RGB mode, HE settings).
dfu-util -l                                   # must list 0483:df11
dfu-util -d 0483:df11 -a 0 -s 0x08000000:0x40000 -U backup_q3he.bin   # optional backup
dfu-util -d 0483:df11 -a 0 -s 0x08000000:leave -D .build/keychron_q3_he_iso_encoder_my_led_fn.bin
```

## Windows

Cable only (USB). Set the switch on the back to **Windows** and the radio switch to
cable mode; with the radio switch on Bluetooth / 2.4 GHz the helper logs
"Tastatur lehnt ab: Tastatur ist nicht im Kabelmodus". The firmware is the same
for both systems. In Windows mode Fn+^ is the key left of 1 as well, F1–F12 sit
directly on the F row and Fn+F row gives brightness and media keys.

### Setup

Python 3.10 or newer from python.org (with the `py` launcher) and Herdr (see herdr.dev).

```powershell
cd tools\herdr_keys
py -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m herdr_keys selftest
.venv\Scripts\python -m herdr_keys devices    # needs: Raw-HID-Schnittstellen: 1
.venv\Scripts\python -m herdr_keys demo static    # colours on 1–5, Fn+1…5 log lines
```

`devices` lists nothing at all from 3434: the cable is not plugged in or the keyboard is in
Bluetooth / 2.4 GHz mode. No driver is needed; Windows serves the Raw HID interface itself.

### Autostart

```powershell
.venv\Scripts\python -m herdr_keys autostart install   # once; starts the helper right away
.venv\Scripts\python -m herdr_keys autostart status
.venv\Scripts\python -m herdr_keys autostart uninstall # stops it as well
Get-Content -Wait $env:LOCALAPPDATA\herdr_keys\herdr_keys.log
```

`install` creates the task `herdr_keys` in Task Scheduler (no admin rights needed): at logon it
runs `.venv\Scripts\pythonw.exe -m herdr_keys run --log …` without a console window. The task
repeats every minute with "do not start a new instance": while the helper runs this does nothing,
after a crash it starts again within a minute. No time limit, also on battery. The log moves to
`herdr_keys.log.1` once it exceeds 1 MB. Run `install` again after moving the repository or
recreating the venv. For a foreground run (debugging) use `autostart uninstall` first, then
`.venv\Scripts\python -m herdr_keys run`; two helpers at once would both talk to the keyboard.

The on/off switch (Fn+^) lives in `%USERPROFILE%\.config\herdr_keys\state.json`, as on the Mac.

### Herdr on Windows

The Herdr server listens on a named pipe whose name is the socket path,
`%APPDATA%\herdr\herdr.sock` (`herdr status server` shows it; `HERDR_SOCKET_PATH`
overrides it, for the helper as for the CLI). The file of the same name only holds the server's
PID and can outlive a crashed server, so the helper looks for the pipe. While no server runs,
the helper does not start the CLI at all.

`herdr agent list/get/focus` work as on the Mac (errors come as JSON on stderr). The helper calls
the binary of the running server, not the one on `PATH`: the installer puts a versioned folder on
`PATH`, which a long-running helper would keep after `herdr update`.

### Jump: which window comes to the front

The helper looks for the interactive client (`herdr`, `herdr --session x`,
`herdr session attach x`) and asks its console for the hosting window. In Windows Terminal that
is the window holding the client's tab; the classic console host and other terminals (found
through the process tree) work as well. Windows only lets the active app change the foreground
window; the helper lifts that lock with an empty mouse input (no movement, no key), as PowerToys
does, so no keystroke reaches any app. If no Herdr client runs, a new Windows Terminal window
opens with `herdr` in PowerShell (`pwsh` if installed); detaching (Ctrl+B q) leaves the shell open.

Limit: the whole window comes to the front. If Herdr runs in a background tab of Windows Terminal,
that tab is not selected: give Herdr its own window.

### WSL (optional)

Install [Herdr TUI](https://herdr.dev/tui/docs/install/) in your existing default WSL
distribution and start its default session with `herdr`. Keep the keyboard and helper
on Windows; no USB forwarding or firmware change is needed.

```powershell
# From tools\herdr_keys, stop the existing task before a foreground test:
.\.venv\Scripts\python -m herdr_keys autostart uninstall
.\.venv\Scripts\python -m herdr_keys run --wsl
# After Ctrl+C, enable the same mode at login:
.\.venv\Scripts\python -m herdr_keys autostart install --wsl
```

In WSL mode, native agents fill the keys from **1 towards 0**, WSL agents from
**0 towards 1**. When the total exceeds ten, each side gets up to five slots and
the other can take any unused slots. Fn+digit focuses the agent on that key.
For WSL it opens or reuses a dedicated Windows Terminal window titled `Herdr WSL (<distro>)`;
it does not search for Herdr started manually in arbitrary WSL tabs. `--no-window`
only focuses the pane. Fn+^ controls both sources together.

Polling does not start a stopped distribution. If the distribution is already running but Herdr
was unreachable, rediscovery can take about a minute. To return to native-only mode,
install the autostart task again without `--wsl`.

### Terminal

Windows Terminal (preinstalled on Windows 11). Home/End, Ctrl+←/→ and Ctrl+Backspace edit the
line as usual; Herdr's prefix Ctrl+B is not bound by Windows Terminal.

### Build and flash

Build with Docker Desktop, from the repository root in PowerShell (one line; `''*''` is PowerShell's
quoting for `'*'`):

```powershell
docker run --rm -v "${PWD}:/qmk_firmware" -w /qmk_firmware ghcr.io/qmk/qmk_cli sh -c 'git config --global --add safe.directory ''*''; /opt/uv/tools/qmk/bin/python3 -m pip install -q -r requirements.txt; make keychron/q3_he/iso_encoder:my_led_fn'
```

To flash, hold Esc while plugging in the cable (bootloader `0483:df11`; this resets the EEPROM as on
the Mac), then either

- [QMK Toolbox](https://github.com/qmk/qmk_toolbox): installs the driver itself; open the `.bin`, Flash, or
- `dfu-util` after switching the device "STM32 BOOTLOADER" to the **WinUSB** driver once with
  [Zadig](https://zadig.akeo.ie/), then the same `dfu-util` commands as on the Mac.

A helper that logs "Firmware spricht eine andere Protokollversion" still talks to an old test
firmware: build and flash again.

## Demo scenarios (no Herdr needed)

| Command | Shows |
|---|---|
| `demo static` | 1 working, 2 blocked, 3 done, 4 idle, 5 unknown, 6–0 empty |
| `demo cycle` | five agents moving through working → blocked → working → done → idle |
| `demo shift` | agent 3 ends, keyboard keeps the old view for 8 s: Fn+3 must log "veraltet" |
| `demo working` | all ten slots working (colour check) |

## Hardware test checklist

1. Without helper: keyboard behaves as before (digits, Fn layer, Fn+1–3 Bluetooth hosts, Caps/Fn indicators, RGB modes).
2. `demo static`: colours and animations on 1–5, 6–0 unchanged.
3. `demo cycle`: smooth cross-fades, slow Telekom magenta pulse, red breathing, green fading to a dim glow.
4. In a text field with demo running: 1–0 type normally and without delay.
5. Fn+1…5: one log line each, nothing typed. Fn+6…0: "Slot frei, ignoriert". Hold Fn: slot colours get brighter.
6. `demo shift`: Fn+3 in phase B → "veraltet, kein Sprung"; phase C → jump to Demo 4.
7. Ctrl+C, `kill -9 <pid>` (Windows: `Stop-Process -Force`), cable pulled: after at most 3 s normal lighting and normal Fn+digit again.
8. Repeat 2 and 7 in ALL_WHITE and in an animated RGB effect; check Fn and Caps Lock indicators.
9. RGB off: slots visible, rest dark; RGB_TOG turns RGB on normally; after Ctrl+C RGB is off again
   and stays off after replugging.
10. `run` with Herdr: Fn+digit from another app selects the right pane and brings the window to the front;
    with the Herdr window closed it opens a new Ghostty window (Windows: Windows Terminal).
11. Fn+^: Telekom magenta wave + slots / amber wave + normal keys; state survives a helper restart.
    Helper stopped: Fn+^ blinks 1–0 three times red, nothing is typed.

## Protocol

32-byte Raw HID reports, documented in
`keyboards/keychron/q3_he/iso_encoder/keymaps/my_led_fn/herdr_keys.h` and `herdr_keys/protocol.py`.
