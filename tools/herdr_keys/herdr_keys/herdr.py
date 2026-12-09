"""Herdr TUI as data source and jump target (via the `herdr` CLI)."""

from __future__ import annotations

import json
import subprocess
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
SOCKET = Path.home() / ".config" / "herdr" / "herdr.sock"


class HerdrError(Exception):
    pass


def run_cli(*args: str) -> dict:
    try:
        proc = subprocess.run(
            ["herdr", *args], capture_output=True, text=True, timeout=CLI_TIMEOUT_S, check=False
        )
    except FileNotFoundError as exc:
        raise HerdrError("herdr ist nicht installiert oder nicht im PATH") from exc
    except subprocess.TimeoutExpired as exc:
        raise HerdrError(f"herdr {' '.join(args)} antwortet nicht") from exc
    try:
        data = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise HerdrError((proc.stderr or proc.stdout).strip() or "keine JSON-Antwort") from exc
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
        cwd = (entry.get("foreground_cwd") or entry.get("cwd") or "").rstrip("/").split("/")[-1]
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
        if not SOCKET.exists():  # no server: skip spawning the CLI at all
            self._frame = Frame(agents=None, note="Herdr-Server läuft nicht, Tastatur im Normalbetrieb")
            return self._frame
        try:
            agents = self._unseen.apply(parse_entries(run_cli("agent", "list")))
            note = f"Herdr: {len(agents)} Agent(en)" + (", nur die ersten 10 auf der Tastatur" if len(agents) > 10 else "")
            self._frame = Frame(agents=agents, note=note)
        except HerdrError as exc:
            self._frame = Frame(agents=None, note=f"Herdr nicht erreichbar ({exc}), Tastatur im Normalbetrieb")
        return self._frame


def focus_agent(agent: Agent, activate_window) -> None:
    """Focus the pane only if it still hosts exactly the agent that was on display."""
    pane_id = agent.id.split("#", 1)[0]
    current = run_cli("agent", "get", pane_id).get("agent")
    if not current or agent_identity(current) != agent.id:
        raise HerdrError(f"in {pane_id} läuft nicht mehr derselbe Agent, kein Sprung")
    run_cli("agent", "focus", pane_id)
    if activate_window is not None:
        activate_window()

