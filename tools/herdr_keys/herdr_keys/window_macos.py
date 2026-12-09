"""Bring the terminal window/tab that runs the Herdr client to the front.

Supports Ghostty and Terminal.app; both expose the tty of each terminal over
AppleScript. Only apps that are already running are asked, so no terminal app
gets launched by accident.
"""

from __future__ import annotations

import re
import subprocess

# Matches the interactive client: `herdr`, `herdr --session x`, `herdr session attach x`.
_CLIENT = re.compile(r"^(\S*/)?herdr(\s+--session\s+\S+|\s+session\s+attach\s+\S+)?\s*$")

_GHOSTTY = """
on run argv
    set wanted to item 1 of argv
    if application "Ghostty" is not running then return "notrunning"
    tell application "Ghostty"
        repeat with t in terminals
            if tty of t is wanted then
                focus t
                activate
                return "ok"
            end if
        end repeat
    end tell
    return "notfound"
end run
"""

_TERMINAL_APP = """
on run argv
    set wanted to item 1 of argv
    if application "Terminal" is not running then return "notrunning"
    tell application "Terminal"
        repeat with w in windows
            repeat with t in tabs of w
                if tty of t is wanted then
                    set selected of t to true
                    set index of w to 1
                    activate
                    return "ok"
                end if
            end repeat
        end repeat
    end tell
    return "notfound"
end run
"""

APPS = (("Ghostty", _GHOSTTY), ("Terminal.app", _TERMINAL_APP))


class WindowError(Exception):
    pass


def herdr_client_ttys() -> list[str]:
    out = subprocess.run(["ps", "-axo", "tty=,command="], capture_output=True, text=True, check=True).stdout
    ttys = []
    for line in out.splitlines():
        parts = line.strip().split(None, 1)
        if len(parts) == 2 and parts[0] != "??" and _CLIENT.match(parts[1]):
            ttys.append("/dev/" + parts[0])
    return ttys


def activate_herdr_terminal() -> str:
    """Returns "<app> <tty>" of the activated terminal."""
    ttys = herdr_client_ttys()
    if not ttys:
        raise WindowError("kein laufender Herdr-Client in einem Terminal gefunden")
    for tty in ttys:
        for app, script in APPS:
            proc = subprocess.run(
                ["osascript", "-", tty], input=script, capture_output=True, text=True, timeout=5, check=False
            )
            if proc.stdout.strip() == "ok":
                return f"{app} {tty}"
            if proc.returncode != 0:
                raise WindowError(f"AppleScript-Fehler ({app}): {proc.stderr.strip()}")
    raise WindowError(f"Herdr läuft auf {', '.join(ttys)}, aber weder in Ghostty noch in Terminal.app gefunden")
