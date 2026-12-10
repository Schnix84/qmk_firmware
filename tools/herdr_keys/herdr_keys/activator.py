"""Run window activation in a background thread, so the HID loop never waits."""

from __future__ import annotations

import threading
import time
from typing import Callable


class BackgroundActivator:
    """Calls `activate()` in a background thread.

    Rapid Fn+digit presses collapse into a single activation after a short
    quiet period, so jumps never queue up. `activate` returns a description of
    what came to the front; any exception is logged, never raised.
    """

    def __init__(self, log: Callable[[str], None], activate: Callable[..., str | None], settle_s: float = 0.12) -> None:
        self._log = log
        self._activate = activate
        self._settle = settle_s
        self._cond = threading.Condition()
        self._pending_at: float | None = None
        self._args: tuple = ()
        threading.Thread(target=self._run, name="window-activator", daemon=True).start()

    def request(self, *args) -> None:
        with self._cond:
            self._pending_at = time.monotonic()
            self._args = args
            self._cond.notify()

    def _run(self) -> None:
        while True:
            with self._cond:
                while self._pending_at is None:
                    self._cond.wait()
                while (remaining := self._pending_at + self._settle - time.monotonic()) > 0:
                    self._cond.wait(remaining)
                args = self._args
                self._pending_at = None
            try:
                if desc := self._activate(*args):
                    self._log(f"  nach vorn geholt: {desc}")
            except Exception as exc:  # keep the thread alive whatever the platform code raises
                self._log(f"  Fenster nicht nach vorn geholt: {exc}")
