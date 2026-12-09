import unittest

from herdr_keys.protocol import (
    CHANNEL,
    CMD_OFF,
    CMD_STATUS,
    EVENT_MAGIC,
    PROTOCOL_VERSION,
    REPORT_SIZE,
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


def firmware_reply(request: bytes, accepted: bool, reason: Reject = Reject.OK) -> bytes:
    """What VIA echoes back after herdr_keys_via_command() ran."""
    r = bytearray(request)
    r[15] = 1 if accepted else 0
    r[16] = int(reason)
    return bytes(r)


class ProtocolTest(unittest.TestCase):
    def test_status_layout(self):
        states = [State.WORKING, State.BLOCKED] + [State.EMPTY] * 7 + [State.DONE]
        r = encode_status(0x1FF, states)
        self.assertEqual(len(r), REPORT_SIZE)
        self.assertEqual(r[:5], bytes([0x07, CHANNEL, CMD_STATUS, PROTOCOL_VERSION, 0xFF]))
        self.assertEqual(list(r[5:15]), [2, 3, 0, 0, 0, 0, 0, 0, 0, 4])
        self.assertEqual(r[17], 0x03, "enabled + source")
        self.assertEqual(r[15:17] + r[18:], bytes(REPORT_SIZE - 16))

    def test_status_needs_ten_slots(self):
        with self.assertRaises(ValueError):
            encode_status(1, [State.IDLE] * 9)

    def test_toggle_event(self):
        r = bytearray(REPORT_SIZE)
        r[:5] = EVENT_MAGIC + bytes([PROTOCOL_VERSION, 0x02])
        self.assertEqual(parse_report(bytes(r)), ToggleEvent())

    def test_off(self):
        r = encode_off()
        self.assertEqual(r[:3], bytes([0x07, CHANNEL, CMD_OFF]))
        self.assertEqual(len(r), REPORT_SIZE)

    def test_reply_parsing(self):
        req = encode_status(3, [State.IDLE] * 10)
        self.assertEqual(parse_report(firmware_reply(req, True)), Reply(CMD_STATUS, True, Reject.OK))
        self.assertEqual(
            parse_report(firmware_reply(req, False, Reject.TRANSPORT)), Reply(CMD_STATUS, False, Reject.TRANSPORT)
        )

    def test_jump_event(self):
        r = bytearray(REPORT_SIZE)
        r[:7] = EVENT_MAGIC + bytes([PROTOCOL_VERSION, 0x01, 2, 41])
        self.assertEqual(parse_report(bytes(r)), JumpEvent(slot=2, seq=41))

    def test_foreign_reports_ignored(self):
        unhandled = bytearray(REPORT_SIZE)
        unhandled[0] = 0xFF  # VIA id_unhandled
        self.assertIsNone(parse_report(bytes(unhandled)))
        other_channel = bytearray(REPORT_SIZE)
        other_channel[:2] = bytes([0x07, 0x03])  # VIA rgb matrix channel
        self.assertIsNone(parse_report(bytes(other_channel)))
        bad_slot = bytearray(REPORT_SIZE)
        bad_slot[:7] = EVENT_MAGIC + bytes([PROTOCOL_VERSION, 0x01, 10, 0])
        self.assertIsNone(parse_report(bytes(bad_slot)))

    def test_slot_keys(self):
        self.assertEqual([slot_key(i) for i in range(10)], list("1234567890"))


if __name__ == "__main__":
    unittest.main()
