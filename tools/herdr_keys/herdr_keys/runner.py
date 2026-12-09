"""Main loop: publish slot states to the keyboard, react to Fn+digit and Fn+^."""

from __future__ import annotations

import time
from typing import Callable

from .protocol import (
    CMD_STATUS,
    FLAG_ENABLED,
    FLAG_SOURCE,
    SLOTS,
    JumpEvent,
    Reject,
    Reply,
    State,
    ToggleEvent,
    encode_off,
    encode_status,
    parse_report,
    slot_key,
)
from .slots import Agent, SlotTable

HEARTBEAT_S = 0.5  # firmware times out after 3 s without a status report
READ_TIMEOUT_MS = 200  # a key event ends the wait at once; this only paces the loop
RECONNECT_S = 2.0

_REJECT_TEXT = {
    Reject.VERSION: "Firmware spricht eine andere Protokollversion, bitte Firmware neu flashen",
    Reject.TRANSPORT: "Tastatur ist nicht im Kabelmodus (USB)",
    Reject.COMMAND: "Firmware kennt den Befehl nicht",
}


class MemorySwitch:
    """On/off switch kept in memory (demo mode)."""

    def __init__(self, enabled: bool = True) -> None:
        self.enabled = enabled

    def toggle(self) -> bool:
        self.enabled = not self.enabled
        return self.enabled


class Runner:
    def __init__(
        self,
        device,
        source,
        focus: Callable[[Agent], None],
        log: Callable[[str], None],
        switch=None,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.device = device
        self.source = source
        self.focus = focus
        self.log = log
        self.switch = switch or MemorySwitch()
        self.clock = clock
        self.sleep = sleep
        self.table = SlotTable()
        self.source_ok = False
        self.published: tuple[int, list[State]] = (0, [State.EMPTY] * SLOTS)
        self._sent: tuple | None = None
        self._last_send = 0.0
        self._last_open_try = -RECONNECT_S
        self._note: str | None = None
        self._reject: Reject | None | str = "unset"
        self._missing_logged = False
        self._start = clock()

    # -- data source -------------------------------------------------------

    def poll_source(self, now: float) -> None:
        frame = self.source.poll(now - self._start)
        if frame.note and frame.note != self._note:
            self.log(frame.note)
        self._note = frame.note
        if frame.agents is None:
            self.source_ok = False
            return
        self.source_ok = True
        self.table.update(frame.agents)
        if not frame.hold:
            self.published = (self.table.seq, self.table.states())

    def flags(self) -> int:
        return (FLAG_ENABLED if self.switch.enabled else 0) | (FLAG_SOURCE if self.source_ok else 0)

    # -- keyboard ------------------------------------------------------------

    def _ensure_open(self, now: float) -> bool:
        if self.device.is_open:
            return True
        if now - self._last_open_try < RECONNECT_S:
            return False
        self._last_open_try = now
        try:
            self.device.open()
        except Exception as exc:  # hidapi raises plain OSError/IOError
            if not self._missing_logged:
                self.log(f"Tastatur nicht erreichbar, versuche weiter: {exc}")
                self._missing_logged = True
            return False
        self.log("Tastatur verbunden, Agentenmodus " + ("an" if self.switch.enabled else "aus"))
        self._missing_logged = False
        self._sent = None
        return True

    def _drop(self, exc: Exception) -> None:
        self.log(f"Verbindung zur Tastatur verloren: {exc}")
        self.device.close()
        self._sent = None
        self._reject = "unset"

    def send_status(self, now: float) -> None:
        seq, states = self.published
        flags = self.flags()
        if not (flags & FLAG_ENABLED and flags & FLAG_SOURCE):
            states = [State.EMPTY] * SLOTS
        packet = (seq, list(states), flags)
        if packet == self._sent and now - self._last_send < HEARTBEAT_S:
            return
        self.device.write(encode_status(seq, states, flags))
        self._sent = packet
        self._last_send = now

    def handle_report(self, data: bytes) -> None:
        msg = parse_report(data)
        if isinstance(msg, Reply) and msg.command == CMD_STATUS:
            reject = None if msg.accepted else msg.reason
            if reject != self._reject and reject is not None:
                self.log("Tastatur lehnt ab: " + _REJECT_TEXT.get(reject, str(reject)))
            self._reject = reject
        elif isinstance(msg, ToggleEvent):
            on = self.switch.toggle()
            self.log("Fn+^: Agentenmodus " + ("an" if on else "aus"))
            self._sent = None  # answer at once, so the keyboard shows the wave now
        elif isinstance(msg, JumpEvent):
            self.handle_jump(msg)

    def handle_jump(self, ev: JumpEvent) -> None:
        key = slot_key(ev.slot)
        res = self.table.resolve(ev.slot, ev.seq)
        if not (self.switch.enabled and self.source_ok):
            self.log(f"Fn+{key}: Agentenmodus nicht aktiv, ignoriert")
        elif res.kind == "stale":
            self.log(f"Fn+{key}: veraltete Anzeige (seq {ev.seq}, aktuell {self.table.seq}), kein Sprung")
        elif res.kind == "empty":
            self.log(f"Fn+{key}: Slot frei, ignoriert")
        else:
            agent = res.agent
            self.log(f"Fn+{key}: Sprung zu {agent.label} [{agent.id}], Status {agent.state.name.lower()}")
            try:
                self.focus(agent)
            except Exception as exc:
                self.log(f"Fn+{key}: Fokussieren fehlgeschlagen: {exc}")

    # -- loop ----------------------------------------------------------------

    def step(self) -> None:
        now = self.clock()
        self.poll_source(now)
        if not self._ensure_open(now):
            self.sleep(RECONNECT_S / 2)
            return
        try:
            self.send_status(now)
            data = self.device.read(READ_TIMEOUT_MS)
            if data:
                self.handle_report(data)
                self.send_status(self.clock())
        except OSError as exc:
            self._drop(exc)

    def shutdown(self) -> None:
        if self.device.is_open:
            try:
                self.device.write(encode_off())
                self.log("Helper beendet, Tastatur zurück im Normalbetrieb")
            except OSError:
                pass
            self.device.close()

    def run(self) -> None:
        try:
            while True:
                self.step()
        except KeyboardInterrupt:
            pass
        finally:
            self.shutdown()
