"""Bring the terminal window/tab that runs the Herdr client to the front.

Supports Ghostty and Terminal.app; both expose the tty of each terminal over
AppleScript. Only apps that are already running are searched; when no Herdr
window is open at all, a new Ghostty window with `herdr` is opened.
"""

from __future__ import annotations

import re
import subprocess
import threading
import time
from pathlib import Path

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

# No Herdr window open: a new Ghostty window runs `herdr` in the login shell,
# so detaching (Ctrl+B q) leaves a normal shell behind.
_GHOSTTY_NEW = """
tell application "Ghostty"
    activate
    new window with configuration {initial input:"herdr" & linefeed}
end tell
return "ok"
"""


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


class WindowActivator:
    """Brings the Herdr window to the front in a background thread.

    osascript needs ~150 ms; rapid Fn+digit presses collapse into a single
    activation after a short quiet period, so jumps never queue up.
    """

    def __init__(self, log, settle_s: float = 0.12) -> None:
        self._log = log
        self._settle = settle_s
        self._cond = threading.Condition()
        self._pending_at: float | None = None
        threading.Thread(target=self._run, name="window-activator", daemon=True).start()

    def request(self) -> None:
        with self._cond:
            self._pending_at = time.monotonic()
            self._cond.notify()

    def _run(self) -> None:
        while True:
            with self._cond:
                while self._pending_at is None:
                    self._cond.wait()
                while (remaining := self._pending_at + self._settle - time.monotonic()) > 0:
                    self._cond.wait(remaining)
                self._pending_at = None
            try:
                self._log(f"  nach vorn geholt: {activate_herdr_terminal()}")
            except (WindowError, OSError, subprocess.SubprocessError) as exc:
                self._log(f"  Fenster nicht nach vorn geholt: {exc}")


def activate_herdr_terminal() -> str:
    """Returns "<app> <tty>" of the activated terminal."""
    ttys = herdr_client_ttys()
    if not ttys:
        return open_herdr_window()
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


def open_herdr_window() -> str:
    if not Path("/Applications/Ghostty.app").exists():
        raise WindowError("kein Herdr-Fenster offen und Ghostty nicht installiert")
    proc = subprocess.run(["osascript", "-"], input=_GHOSTTY_NEW, capture_output=True, text=True, timeout=10, check=False)
    if proc.stdout.strip() != "ok":
        raise WindowError(f"neues Ghostty-Fenster fehlgeschlagen: {proc.stderr.strip()}")
    return "neues Ghostty-Fenster mit herdr"
