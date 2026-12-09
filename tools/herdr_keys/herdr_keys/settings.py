"""Persistent on/off switch (Fn+^), survives Herdr and helper restarts."""

from __future__ import annotations

import json
from pathlib import Path

STATE_FILE = Path.home() / ".config" / "herdr_keys" / "state.json"


class FileSwitch:
    def __init__(self, path: Path = STATE_FILE) -> None:
        self.path = path
        try:
            self.enabled = bool(json.loads(path.read_text()).get("enabled", True))
        except (OSError, ValueError):
            self.enabled = True

    def toggle(self) -> bool:
        self.enabled = not self.enabled
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps({"enabled": self.enabled}) + "\n")
        except OSError:
            pass  # the switch still works for this run
        return self.enabled
