"""Herdr TUI as data source and jump target (via the `herdr` CLI)."""

from __future__ import annotations

import json
import ntpath
import os
import re
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

from .demo import Frame
from .protocol import State
from .slots import Agent

_STATES = {
    "idle": State.IDLE,
    "working": State.WORKING,
    "blocked": State.BLOCKED,
    "done": State.DONE,
    "unknown": State.UNKNOWN,
}

CLI_TIMEOUT_S = 2.0
PIPE_DIR = "\\\\.\\pipe\\"
CREATE_NO_WINDOW = 0x08000000  # subprocess.CREATE_NO_WINDOW, which only exists on Windows


class HerdrError(Exception):
    pass


def socket_path(platform: str = sys.platform, environ=os.environ) -> Path:
    """Where the Herdr server listens; HERDR_SOCKET_PATH overrides it (as for the CLI)."""
    if environ.get("HERDR_SOCKET_PATH"):
        return Path(environ["HERDR_SOCKET_PATH"])
    if platform == "win32":
        return Path(environ.get("APPDATA") or Path.home() / "AppData" / "Roaming") / "herdr" / "herdr.sock"
    return Path.home() / ".config" / "herdr" / "herdr.sock"


def server_running(path: Path | None = None, platform: str = sys.platform, listdir=os.listdir) -> bool:
    """Cheap check before spawning the CLI.

    Unix: the socket file. Windows: Herdr serves a named pipe whose name is the
    socket path (pipe "C:/Users/<you>/AppData/Roaming/herdr/herdr.sock"); the file
    at that path only holds "pid:time" and can outlive a crashed server.
    """
    path = path or socket_path(platform)
    if platform != "win32":
        return path.exists()
    want = ntpath.normcase(str(path))
    try:
        return any(ntpath.normcase(name) == want for name in listdir(PIPE_DIR))
    except OSError:
        return False


def server_pid(path: Path | None = None) -> int | None:
    """Server PID from the Windows marker file ("pid:time")."""
    try:
        head = (path or socket_path()).read_text(encoding="ascii", errors="replace").split(":", 1)[0]
        return int(head)
    except (OSError, ValueError):
        return None


_image_cache: dict[int, str | None] = {}


def herdr_command(platform: str = sys.platform, pid_of=server_pid, image_of=None) -> str:
    """The `herdr` binary to call.

    Windows: the binary of the running server. The installer puts a versioned
    release folder on PATH, so a long-running helper would keep an outdated
    path after `herdr update`; the server's own binary always matches it.
    """
    if platform != "win32":
        return "herdr"
    pid = pid_of()
    if pid is None:
        return "herdr"
    if pid not in _image_cache:
        if image_of is None:
            from .winapi import image_path as image_of
        try:
            _image_cache.clear()
            _image_cache[pid] = image_of(pid)
        except OSError:
            _image_cache[pid] = None
    exe = _image_cache[pid]
    return exe if exe and ntpath.basename(exe).lower() == "herdr.exe" else "herdr"


def spawn_kwargs(platform: str = sys.platform) -> dict:
    # Without CREATE_NO_WINDOW every poll would flash a console window under pythonw.
    return {"creationflags": CREATE_NO_WINDOW} if platform == "win32" else {}


def _json(text: str | None) -> dict | None:
    try:
        data = json.loads(text or "")
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def run_cli(*args: str) -> dict:
    return run_command([herdr_command(), *args], " ".join(("herdr", *args)))


def run_command(command: list[str], description: str = "WSL-Herdr") -> dict:
    try:
        proc = subprocess.run(
            command,
            capture_output=True,
            encoding="utf-8",  # Herdr writes UTF-8; Windows would decode with the ANSI code page
            errors="replace",
            timeout=CLI_TIMEOUT_S,
            check=False,
            **spawn_kwargs(),
        )
    except FileNotFoundError as exc:
        name = "herdr" if ntpath.basename(command[0]).lower() == "herdr.exe" else command[0]
        raise HerdrError(f"{name} ist nicht installiert oder nicht im PATH") from exc
    except subprocess.TimeoutExpired as exc:
        raise HerdrError(f"{description} antwortet nicht") from exc
    data = _json(proc.stdout) or _json(proc.stderr)  # errors arrive on stderr
    if data is None:
        raise HerdrError((proc.stderr or proc.stdout).strip() or "keine JSON-Antwort")
    if "error" in data:
        err = data["error"]
        raise HerdrError(f"{err.get('code')}: {err.get('message')}")
    return data.get("result", {})


def agent_identity(entry: dict) -> str:
    """Pane plus agent session: a new agent in the same pane is a new identity."""
    session = (entry.get("agent_session") or {}).get("value") or entry.get("terminal_id", "")
    return f"{entry['pane_id']}#{session}"


def parse_entries(result: dict) -> list[tuple[Agent, bool]]:
    """(agent, pane focused) in server order (workspace -> tab -> pane), as `herdr agent list` returns them."""
    entries = []
    for entry in result.get("agents", []):
        if "pane_id" not in entry:
            continue
        state = _STATES.get(entry.get("agent_status", ""), State.UNKNOWN)
        cwd = re.split(r"[\\/]", (entry.get("foreground_cwd") or entry.get("cwd") or "").rstrip("/\\"))[-1]
        label = f"{entry.get('agent', 'agent')} {entry['pane_id']}" + (f" ({cwd})" if cwd else "")
        entries.append((Agent(id=agent_identity(entry), label=label, state=state), bool(entry.get("focused"))))
    return entries


def parse_agents(result: dict) -> list[Agent]:
    return [agent for agent, _ in parse_entries(result)]


class UnseenTracker:
    """Show completions in panes you were not focused on as `done`.

    Herdr only reports `done` for completions nobody could see; a pane that sits
    visibly next to the focused one counts as seen. This marks a working/blocked ->
    idle transition in an unfocused pane as unseen until that pane gets focus
    (click, prefix keys or Fn+digit) or the agent starts working again.
    """

    _BUSY = (State.WORKING, State.BLOCKED)

    def __init__(self) -> None:
        self._prev: dict[str, State] = {}
        self._unseen: set[str] = set()

    def apply(self, entries: list[tuple[Agent, bool]]) -> list[Agent]:
        out = []
        for agent, focused in entries:
            prev = self._prev.get(agent.id)
            if focused or agent.state in self._BUSY:
                self._unseen.discard(agent.id)
            elif agent.state == State.IDLE and prev in self._BUSY:
                self._unseen.add(agent.id)
            self._prev[agent.id] = agent.state
            if agent.id in self._unseen and agent.state == State.IDLE:
                agent = replace(agent, state=State.DONE)
            out.append(agent)
        live = {a.id for a, _ in entries}
        self._prev = {k: v for k, v in self._prev.items() if k in live}
        self._unseen &= live
        return out


class HerdrSource:
    name = "herdr"
    min_interval = 1.0

    def __init__(self) -> None:
        self._last_t = -self.min_interval
        self._frame = Frame(agents=None)
        self._unseen = UnseenTracker()

    def poll(self, t: float) -> Frame:
        if t - self._last_t < self.min_interval:
            return self._frame
        self._last_t = t
        if not server_running():  # no server: skip spawning the CLI at all
            self._frame = Frame(agents=None, note="Herdr-Server läuft nicht, Tastatur im Normalbetrieb")
            return self._frame
        try:
            agents = self._unseen.apply(parse_entries(run_cli("agent", "list")))
            note = f"Herdr: {len(agents)} Agent(en)" + (", nur die ersten 10 auf der Tastatur" if len(agents) > 10 else "")
            self._frame = Frame(agents=agents, note=note)
        except HerdrError as exc:
            self._frame = Frame(agents=None, note=f"Herdr nicht erreichbar ({exc}), Tastatur im Normalbetrieb")
        return self._frame


def focus_agent(agent: Agent, activate_window, cli=None) -> None:
    """Focus the pane only if it still hosts exactly the agent that was on display."""
    cli = cli or run_cli
    pane_id = agent.id.split("#", 1)[0]
    current = cli("agent", "get", pane_id).get("agent")
    if not current or agent_identity(current) != agent.id:
        raise HerdrError(f"in {pane_id} läuft nicht mehr derselbe Agent, kein Sprung")
    cli("agent", "focus", pane_id)
    if activate_window is not None:
        activate_window()

