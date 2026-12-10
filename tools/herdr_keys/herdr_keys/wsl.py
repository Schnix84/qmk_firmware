"""Use the default WSL distro as a second, independent Herdr source."""

from __future__ import annotations

import re
import subprocess
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

from .demo import Frame
from .herdr import (
    CLI_TIMEOUT_S, HerdrError, HerdrSource, UnseenTracker, focus_agent, parse_entries, run_command, spawn_kwargs,
)
from .protocol import SLOTS
from .slots import Agent

CLIENT_MARKER = "herdr_keys_wsl_client"


def _list_distros(*args: str) -> str:
    proc = subprocess.run(
        ["wsl.exe", "--list", *args], capture_output=True, timeout=CLI_TIMEOUT_S, **spawn_kwargs()
    )
    if proc.returncode:
        return ""
    encoding = "utf-16-le" if b"\x00" in proc.stdout else "utf-8-sig"
    return proc.stdout.decode(encoding, errors="replace").lstrip("\ufeff")


def running_distros() -> set[str]:
    return {line.strip() for line in _list_distros("--running", "--quiet").splitlines() if line.strip()}


def default_distro() -> str | None:
    for line in _list_distros("--verbose").splitlines():
        if line.startswith("* "):
            return re.split(r" {2,}", line[2:].strip(), maxsplit=1)[0]
    return None


def command(distro: str, *args: str) -> list[str]:
    # Windows Terminal treats ';' as a separator. A shell assignment preserves spaces in PATH.
    script = 'unset HERDR_SOCKET_PATH && PATH=$HOME/.local/bin:$PATH exec herdr "$@"'
    marker = "herdr_keys" if args else CLIENT_MARKER
    return ["wsl.exe", "--distribution", distro, "--cd", "~", "--exec", "sh", "-c", script, marker, *args]


def focus_wsl(agent: Agent, distro: str) -> None:
    def cli(*args):
        try:
            if distro not in running_distros():
                raise HerdrError(f"WSL ({distro}) läuft nicht")
            return run_command(command(distro, *args))
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise HerdrError(f"WSL ({distro}) nicht erreichbar: {exc}") from exc

    focus_agent(agent, None, cli)


def split_slots(windows: list[Agent | None], wsl: list[Agent | None]) -> list[Agent | None]:
    left = min(len(windows), SLOTS - min(len(wsl), SLOTS // 2))
    right = min(len(wsl), SLOTS - left)
    return windows[:left] + [None] * (SLOTS - left - right) + wsl[:right][::-1]


class MixedSource:
    def __init__(self) -> None:
        self._native = HerdrSource()
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="herdr-wsl")
        self._pending = None
        self._next_poll = 0.0
        self._wsl = Frame(None, note="WSL: warte auf Herdr")
        self._distro = None
        self._unseen = UnseenTracker()

    def _poll_wsl(self) -> tuple[Frame, float]:
        try:
            running = running_distros()
            distro = default_distro() if running else None
            if distro is None or distro not in running:
                self._unseen.apply([])
                return Frame(None, note="WSL: Standarddistribution läuft nicht"), 2.0
            if distro != self._distro:
                self._distro = distro
                self._unseen = UnseenTracker()
            entries = parse_entries(run_command(command(distro, "agent", "list")))
            agents = [replace(agent, wsl_distro=distro) for agent in self._unseen.apply(entries)]
            return Frame(agents, note=f"WSL ({distro}): {len(agents)} Agent(en)"), 1.0
        except (HerdrError, OSError, subprocess.TimeoutExpired) as exc:
            self._unseen.apply([])
            # shortcut: while Herdr is absent, wait out WSL's default VM idle timeout;
            # use an event-driven check if faster rediscovery is needed.
            return Frame(None, note=f"WSL: Herdr nicht erreichbar ({exc})"), 65.0

    def poll(self, t: float) -> Frame:
        native = self._native.poll(t)
        if self._pending is not None and self._pending.done():
            self._wsl, interval = self._pending.result()
            self._next_poll = t + interval
            self._pending = None
        if self._pending is None and t >= self._next_poll:
            self._pending = self._pool.submit(self._poll_wsl)

        agents = None
        if native.agents is not None or self._wsl.agents is not None:
            agents = split_slots(native.agents or [], self._wsl.agents or [])
        return Frame(agents, note=f"{native.note} | {self._wsl.note}")
