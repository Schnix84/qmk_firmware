"""macOS LaunchAgent: run the helper at login and restart it if it exits (Windows: autostart_windows)."""

from __future__ import annotations

import os
import plistlib
import subprocess
import sys
from pathlib import Path

LABEL = "local.herdr-keys"
PLIST = Path.home() / "Library" / "LaunchAgents" / f"{LABEL}.plist"
LOG = Path.home() / "Library" / "Logs" / "herdr_keys.log"
ROOT = Path(__file__).resolve().parent.parent


def _domain() -> str:
    return f"gui/{os.getuid()}"


def _plist() -> dict:
    return {
        "Label": LABEL,
        "ProgramArguments": [sys.executable, "-u", "-m", "herdr_keys", "run"],
        "WorkingDirectory": str(ROOT),
        "EnvironmentVariables": {"PATH": "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"},
        "RunAtLoad": True,
        "KeepAlive": True,
        "ThrottleInterval": 10,
        "ProcessType": "Background",
        "StandardOutPath": str(LOG),
        "StandardErrorPath": str(LOG),
    }


def _launchctl(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["launchctl", *args], capture_output=True, text=True, check=False)


def install(log) -> int:
    if sys.platform != "darwin":
        log("Autostart gibt es nur für macOS und Windows")
        return 1
    if PLIST.exists():
        _launchctl("bootout", _domain(), str(PLIST))
    PLIST.parent.mkdir(parents=True, exist_ok=True)
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with PLIST.open("wb") as fh:
        plistlib.dump(_plist(), fh)
    res = _launchctl("bootstrap", _domain(), str(PLIST))
    if res.returncode != 0:
        log(f"launchctl bootstrap fehlgeschlagen: {res.stderr.strip()}")
        return 1
    log(f"Autostart eingerichtet ({PLIST}), Log: {LOG}")
    return 0


def uninstall(log) -> int:
    if PLIST.exists():
        _launchctl("bootout", _domain(), str(PLIST))
        PLIST.unlink()
        log("Autostart entfernt, Helper gestoppt")
    else:
        log("Autostart war nicht eingerichtet")
    return 0


def status(log) -> int:
    res = _launchctl("print", f"{_domain()}/{LABEL}")
    if res.returncode != 0:
        log("Autostart nicht aktiv")
        return 1
    state = next((line.strip() for line in res.stdout.splitlines() if line.strip().startswith("state =")), "")
    pid = next((line.strip() for line in res.stdout.splitlines() if line.strip().startswith("pid =")), "")
    log(f"Autostart aktiv: {state} {pid}".strip() + f", Log: {LOG}")
    return 0
