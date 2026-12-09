"""Main loop: publish slot states to the keyboard, react to Fn+digit events."""

from __future__ import annotations

import time
from typing import Callable

from .protocol import (
    CMD_STATUS,
    JumpEvent,
    Reject,
    Reply,
    State,
    encode_off,
    encode_status,
    parse_report,
    slot_key,
)
from .slots import Agent, SlotTable

HEARTBEAT_S = 0.5  # firmware times out after 3 s without a status report
POLL_S = 0.25
RECONNECT_S = 1.0
READ_TIMEOUT_MS = 50

_REJECT_TEXT = {
    Reject.VERSION: "Firmware spricht eine andere Protokollversion",
    Reject.TRANSPORT: "Tastatur ist nicht im Kabelmodus (USB)",
    Reject.COMMAND: "Firmware kennt den Befehl nicht",
}


class Runner:
    def __init__(
        self,
        device,
        source,
        focus: Callable[[Agent], None],
        log: Callable[[str], None],
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.device = device
        self.source = source
        self.focus = focus
        self.log = log
        self.clock = clock
        self.table = SlotTable()
        self.published: tuple[int, list[State]] | None = None
        self._sent: tuple[int, list[State]] | None = None
        self._last_send = 0.0
        self._last_poll = -POLL_S
        self._last_open_try = -RECONNECT_S
        self._note: str | None = None
        self._reject: Reject | None | str = "unset"
        self._missing_logged = False
        self._off_pending = False
        self._start = clock()

    # -- data source -------------------------------------------------------

    def poll_source(self, now: float) -> None:
        frame = self.source.poll(now - self._start)
        if frame.note and frame.note != self._note:
            self.log(frame.note)
        self._note = frame.note
        if frame.agents is None:
            if self.published is not None:
                self.published = None
                self._off_pending = True
            return
        self.table.update(frame.agents)
        if not frame.hold or self.published is None:
            self.published = (self.table.seq, self.table.states())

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
        self.log("Tastatur verbunden")
        self._missing_logged = False
        self._sent = None
        return True

    def _drop(self, exc: Exception) -> None:
        self.log(f"Verbindung zur Tastatur verloren: {exc}")
        self.device.close()
        self._sent = None
        self._reject = "unset"

    def send_status(self, now: float) -> None:
        if self._off_pending:
            self.device.write(encode_off())
            self._off_pending = False
            self._sent = None
            self._reject = "unset"
        if self.published is None:
            return
        due = now - self._last_send >= HEARTBEAT_S
        if self.published == self._sent and not due:
            return
        seq, states = self.published
        self.device.write(encode_status(seq, states))
        self._sent = (seq, list(states))
        self._last_send = now

    def handle_report(self, data: bytes) -> None:
        msg = parse_report(data)
        if isinstance(msg, Reply) and msg.command == CMD_STATUS:
            reject = None if msg.accepted else msg.reason
            if reject != self._reject:
                if reject is None:
                    self.log("Agentenmodus aktiv")
                else:
                    self.log("Tastatur lehnt ab: " + _REJECT_TEXT.get(reject, str(reject)))
            self._reject = reject
        elif isinstance(msg, JumpEvent):
            self.handle_jump(msg)

    def handle_jump(self, ev: JumpEvent) -> None:
        key = slot_key(ev.slot)
        res = self.table.resolve(ev.slot, ev.seq)
        if res.kind == "stale":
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
        if now - self._last_poll >= POLL_S:
            self._last_poll = now
            self.poll_source(now)
        if not self._ensure_open(now):
            time.sleep(0.1)
            return
        try:
            self.send_status(now)
            data = self.device.read(READ_TIMEOUT_MS)
            if data:
                self.handle_report(data)
        except OSError as exc:
            self._drop(exc)

    def shutdown(self) -> None:
        if self.device.is_open:
            try:
                self.device.write(encode_off())
                self.log("Agentenmodus aus, Tastatur zurück im Normalbetrieb")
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
