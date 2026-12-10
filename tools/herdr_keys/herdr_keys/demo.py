"""Test data sources that stand in for Herdr during hardware tests."""

from __future__ import annotations

from dataclasses import dataclass, field

from .protocol import State
from .slots import Agent


@dataclass
class Frame:
    agents: list[Agent | None] | None  # None frame: source unavailable; None slot: free
    hold: bool = False  # keep showing the previously published mapping
    note: str | None = None


def _agent(n: int | str, state: State) -> Agent:
    return Agent(id=f"demo-{n}", label=f"Demo {n}", state=state)


class StaticDemo:
    """Slots 1-5 show every state once, 6-0 stay empty."""

    name = "static"

    def poll(self, t: float) -> Frame:
        states = [State.WORKING, State.BLOCKED, State.DONE, State.IDLE, State.UNKNOWN]
        return Frame(
            [_agent(i + 1, s) for i, s in enumerate(states)],
            note="1 working · 2 blocked · 3 done · 4 idle · 5 unknown · 6-0 frei",
        )


@dataclass
class CycleDemo:
    """Five agents walk through realistic state sequences, staggered in time."""

    name: str = "cycle"
    sequence: list[tuple[State, float]] = field(
        default_factory=lambda: [
            (State.WORKING, 8.0),
            (State.BLOCKED, 6.0),
            (State.WORKING, 5.0),
            (State.DONE, 14.0),
            (State.IDLE, 5.0),
        ]
    )
    agents: int = 5
    stagger: float = 3.0

    def _state_at(self, t: float) -> State:
        period = sum(d for _, d in self.sequence)
        t %= period
        for state, duration in self.sequence:
            if t < duration:
                return state
            t -= duration
        return self.sequence[-1][0]

    def poll(self, t: float) -> Frame:
        return Frame([_agent(i + 1, self._state_at(t + i * self.stagger)) for i in range(self.agents)])


class ShiftDemo:
    """Agent 3 ends, agent 4 moves up, but the keyboard keeps the old view for a while.

    0-10 s:  five agents on 1-5
    10-18 s: agent 3 is gone; the helper already knows it but deliberately keeps
             sending the old mapping -> Fn+3 must be rejected as stale
    18-30 s: new mapping is shown (former agent 4 on key 3)
    then the cycle starts over
    """

    name = "shift"
    period = 30.0

    def __init__(self) -> None:
        self._full = [
            _agent(1, State.WORKING),
            _agent(2, State.BLOCKED),
            _agent(3, State.DONE),
            _agent(4, State.IDLE),
            _agent(5, State.WORKING),
        ]

    def poll(self, t: float) -> Frame:
        t %= self.period
        if t < 10:
            return Frame(list(self._full), note="Phase A: Agenten 1-5 belegt")
        shifted = [a for a in self._full if a.id != "demo-3"]
        if t < 18:
            return Frame(
                shifted,
                hold=True,
                note="Phase B: Agent 3 beendet, Tastatur zeigt absichtlich noch den alten Stand "
                "-> jetzt Fn+3 drücken, erwartet: 'veraltet, kein Sprung'",
            )
        return Frame(shifted, note="Phase C: neuer Stand, auf der 3 liegt jetzt Agent 4 (idle)")


class WorkingDemo:
    """All ten slots working (colour comparison)."""

    name = "working"

    def poll(self, t: float) -> Frame:
        return Frame([_agent(i + 1, State.WORKING) for i in range(10)], note="alle 10 Slots working")


SCENARIOS = {"static": StaticDemo, "cycle": CycleDemo, "shift": ShiftDemo, "working": WorkingDemo}
