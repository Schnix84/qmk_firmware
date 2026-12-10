"""Slot table: which agent is shown on which digit key.

Agents fill the slots in the order the source delivers them (layout order).
The sequence number changes whenever the identity on any slot changes, never
for a pure status change. A jump is only allowed if the keyboard reports the
same sequence number, i.e. it displayed exactly the current mapping.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

from .protocol import SLOTS, State


@dataclass(frozen=True)
class Agent:
    id: str  # stable identity used for focusing (pane id later)
    label: str
    state: State
    wsl_distro: str | None = None


@dataclass(frozen=True)
class Resolution:
    kind: str  # "agent", "empty" or "stale"
    agent: Agent | None = None


class SlotTable:
    def __init__(self) -> None:
        self.seq = 0
        self.slots: list[Agent | None] = [None] * SLOTS

    @staticmethod
    def _fit(agents: Sequence[Agent | None]) -> list[Agent | None]:
        slots: list[Agent | None] = list(agents[:SLOTS])
        return slots + [None] * (SLOTS - len(slots))

    def update(self, agents: Sequence[Agent | None]) -> bool:
        """Apply a new agent list. Returns True if the mapping changed."""
        new = self._fit(agents)
        old_ids = [(a.wsl_distro, a.id) if a else None for a in self.slots]
        new_ids = [(a.wsl_distro, a.id) if a else None for a in new]
        self.slots = new
        if old_ids != new_ids:
            self.seq = (self.seq + 1) & 0xFF
            return True
        return False

    def states(self) -> list[State]:
        return [a.state if a else State.EMPTY for a in self.slots]

    def resolve(self, slot: int, seq: int) -> Resolution:
        if seq != self.seq:
            return Resolution("stale")
        agent = self.slots[slot]
        if agent is None:
            return Resolution("empty")
        return Resolution("agent", agent)
