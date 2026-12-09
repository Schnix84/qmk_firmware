"""Raw HID protocol between the helper and the Q3 HE firmware.

Must match keyboards/keychron/q3_he/iso_encoder/keymaps/my_led_fn/herdr_keys.h.
All reports are 32 bytes; the HID report ID is handled in device.py.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum
from typing import Sequence

REPORT_SIZE = 32

VENDOR_ID = 0x3434
PRODUCT_ID = 0x0B31
RAW_USAGE_PAGE = 0xFF60
RAW_USAGE = 0x61

PROTOCOL_VERSION = 2
VIA_CUSTOM_SET_VALUE = 0x07
CHANNEL = 0x48  # 'H'
CMD_STATUS = 0x01
CMD_OFF = 0x02

EVENT_MAGIC = bytes([0xE8, ord("H"), ord("K")])
EVENT_JUMP = 0x01
EVENT_TOGGLE = 0x02

FLAG_ENABLED = 0x01  # on/off switch (Fn+^)
FLAG_SOURCE = 0x02  # Herdr reachable, slot states are valid

SLOTS = 10


class State(IntEnum):
    EMPTY = 0
    IDLE = 1
    WORKING = 2
    BLOCKED = 3
    DONE = 4
    UNKNOWN = 5


class Reject(IntEnum):
    OK = 0
    VERSION = 1
    TRANSPORT = 2
    COMMAND = 3


def slot_key(slot: int) -> str:
    """Key label of a slot: 0 -> "1" ... 8 -> "9", 9 -> "0"."""
    return str((slot + 1) % 10)


def encode_status(seq: int, states: Sequence[State], flags: int = FLAG_ENABLED | FLAG_SOURCE) -> bytes:
    if len(states) != SLOTS:
        raise ValueError(f"need {SLOTS} slot states, got {len(states)}")
    report = bytearray(REPORT_SIZE)
    report[0] = VIA_CUSTOM_SET_VALUE
    report[1] = CHANNEL
    report[2] = CMD_STATUS
    report[3] = PROTOCOL_VERSION
    report[4] = seq & 0xFF
    for i, state in enumerate(states):
        report[5 + i] = int(state)
    report[17] = flags & 0xFF
    return bytes(report)


def encode_off() -> bytes:
    report = bytearray(REPORT_SIZE)
    report[0] = VIA_CUSTOM_SET_VALUE
    report[1] = CHANNEL
    report[2] = CMD_OFF
    return bytes(report)


@dataclass(frozen=True)
class Reply:
    command: int
    accepted: bool
    reason: Reject


@dataclass(frozen=True)
class JumpEvent:
    slot: int
    seq: int


@dataclass(frozen=True)
class ToggleEvent:
    pass


def parse_report(data: bytes) -> Reply | JumpEvent | ToggleEvent | None:
    """Classify an incoming report; anything that is not ours returns None."""
    if len(data) < 17:
        return None
    if data[:3] == EVENT_MAGIC:
        if data[3] != PROTOCOL_VERSION:
            return None
        if data[4] == EVENT_TOGGLE:
            return ToggleEvent()
        if data[4] == EVENT_JUMP and data[5] < SLOTS:
            return JumpEvent(slot=data[5], seq=data[6])
        return None
    if data[0] == VIA_CUSTOM_SET_VALUE and data[1] == CHANNEL:
        try:
            reason = Reject(data[16])
        except ValueError:
            reason = Reject.COMMAND
        return Reply(command=data[2], accepted=data[15] == 1, reason=reason)
    return None
