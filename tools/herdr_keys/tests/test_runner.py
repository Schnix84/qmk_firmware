import unittest

from herdr_keys.demo import ShiftDemo, StaticDemo
from herdr_keys.protocol import EVENT_MAGIC, PROTOCOL_VERSION, REPORT_SIZE, State, encode_off
from herdr_keys.runner import Runner
from herdr_keys.slots import Agent, SlotTable


class FakeDevice:
    def __init__(self):
        self.is_open = False
        self.sent: list[bytes] = []
        self.incoming: list[bytes] = []

    def open(self):
        self.is_open = True

    def close(self):
        self.is_open = False

    def write(self, report):
        self.sent.append(report)

    def read(self, timeout_ms):
        return self.incoming.pop(0) if self.incoming else None


def jump(slot, seq):
    r = bytearray(REPORT_SIZE)
    r[:7] = EVENT_MAGIC + bytes([PROTOCOL_VERSION, 0x01, slot, seq])
    return bytes(r)


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def make_runner(source):
    clock = Clock()
    dev = FakeDevice()
    focused, logs = [], []
    runner = Runner(dev, source, focused.append, logs.append, clock=clock, sleep=lambda s: None)
    return runner, dev, clock, focused, logs


class SlotTableTest(unittest.TestCase):
    def test_status_change_keeps_sequence(self):
        t = SlotTable()
        t.update([Agent("a", "A", State.WORKING)])
        seq = t.seq
        self.assertFalse(t.update([Agent("a", "A", State.BLOCKED)]))
        self.assertEqual(t.seq, seq)
        self.assertEqual(t.states()[0], State.BLOCKED)

    def test_identity_change_bumps_sequence(self):
        t = SlotTable()
        t.update([Agent("a", "A", State.IDLE), Agent("b", "B", State.IDLE)])
        seq = t.seq
        self.assertTrue(t.update([Agent("b", "B", State.IDLE)]))
        self.assertNotEqual(t.seq, seq)
        self.assertEqual(t.resolve(0, seq).kind, "stale")
        self.assertEqual(t.resolve(0, t.seq).agent.id, "b")
        self.assertEqual(t.resolve(5, t.seq).kind, "empty")

    def test_more_than_ten_agents_are_cut(self):
        t = SlotTable()
        t.update([Agent(str(i), str(i), State.IDLE) for i in range(12)])
        self.assertEqual([a.id for a in t.slots], [str(i) for i in range(10)])


class RunnerTest(unittest.TestCase):
    def test_heartbeat_and_jump(self):
        runner, dev, clock, focused, _ = make_runner(StaticDemo())
        runner.step()
        self.assertEqual(len(dev.sent), 1)
        clock.t = 0.2
        runner.step()
        self.assertEqual(len(dev.sent), 1, "unchanged state is not resent before the heartbeat")
        clock.t = 0.6
        runner.step()
        self.assertEqual(len(dev.sent), 2, "heartbeat")
        dev.incoming.append(jump(2, runner.table.seq))
        runner.step()
        self.assertEqual([a.id for a in focused], ["demo-3"])

    def test_empty_slot_does_nothing(self):
        runner, dev, clock, focused, logs = make_runner(StaticDemo())
        runner.step()
        dev.incoming.append(jump(7, runner.table.seq))
        runner.step()
        self.assertEqual(focused, [])
        self.assertTrue(any("frei" in line for line in logs))

    def test_shift_scenario_rejects_stale_slot(self):
        """Agent 3 ends, agent 4 moves up, the keyboard still shows the old 3."""
        runner, dev, clock, focused, logs = make_runner(ShiftDemo())
        runner.step()
        shown_seq = dev.sent[-1][4]
        self.assertEqual(dev.sent[-1][5 + 2], State.DONE)  # key 3 shows agent 3

        clock.t = 12.0  # phase B: helper knows the new mapping, keyboard does not
        runner.step()
        self.assertEqual(dev.sent[-1][4], shown_seq, "old mapping is still published")
        self.assertEqual(dev.sent[-1][5 + 2], State.DONE)
        dev.incoming.append(jump(2, shown_seq))
        runner.step()
        self.assertEqual(focused, [], "must not jump to agent 4")
        self.assertTrue(any("veraltet" in line for line in logs))

        clock.t = 20.0  # phase C: new mapping published
        runner.step()
        new_seq = dev.sent[-1][4]
        self.assertNotEqual(new_seq, shown_seq)
        self.assertEqual(dev.sent[-1][5 + 2], State.IDLE)  # agent 4 on key 3
        dev.incoming.append(jump(2, new_seq))
        runner.step()
        self.assertEqual([a.id for a in focused], ["demo-4"])

    def test_shutdown_sends_off(self):
        runner, dev, clock, _, _ = make_runner(StaticDemo())
        runner.step()
        runner.shutdown()
        self.assertEqual(dev.sent[-1], encode_off())
        self.assertFalse(dev.is_open)

    def test_lost_device_reconnects(self):
        runner, dev, clock, _, logs = make_runner(StaticDemo())
        runner.step()

        def broken(_):
            raise OSError("unplugged")

        dev.write = broken
        clock.t = 1.0
        runner.step()
        self.assertFalse(dev.is_open)
        del dev.write  # back to the class method
        clock.t = 2.5
        runner.step()
        self.assertTrue(dev.is_open)
        self.assertTrue(any("verloren" in line for line in logs))


if __name__ == "__main__":
    unittest.main()
