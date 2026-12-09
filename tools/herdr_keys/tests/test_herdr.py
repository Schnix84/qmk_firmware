import unittest

from herdr_keys.demo import Frame
from herdr_keys.herdr import agent_identity, parse_agents
from herdr_keys.protocol import State
from herdr_keys.window_macos import _CLIENT

from .test_runner import make_runner

# Trimmed real output of `herdr agent list` (herdr 0.9.5)
REAL_RESULT = {
    "agents": [
        {
            "agent": "claude",
            "agent_session": {"agent": "claude", "kind": "id", "value": "513a3dae"},
            "agent_status": "idle",
            "cwd": "/Users/schnix",
            "foreground_cwd": "/Users/schnix",
            "pane_id": "w1:p1",
            "tab_id": "w1:t1",
            "terminal_id": "term_66237d965d6e11",
            "workspace_id": "w1",
        },
        {
            "agent": "claude",
            "agent_session": {"agent": "claude", "kind": "id", "value": "05b89bcf"},
            "agent_status": "blocked",
            "foreground_cwd": "/Users/schnix/dev/github/homeassistant-config",
            "pane_id": "w1:p2",
            "terminal_id": "term_66237e87a6aaf2",
        },
        {"agent": "codex", "agent_status": "something-new", "pane_id": "w2:p7", "terminal_id": "term_x"},
    ],
    "type": "agent_list",
}


class ParseTest(unittest.TestCase):
    def test_order_states_and_identity(self):
        agents = parse_agents(REAL_RESULT)
        self.assertEqual([a.id for a in agents], ["w1:p1#513a3dae", "w1:p2#05b89bcf", "w2:p7#term_x"])
        self.assertEqual([a.state for a in agents], [State.IDLE, State.BLOCKED, State.UNKNOWN])
        self.assertEqual(agents[1].label, "claude w1:p2 (homeassistant-config)")

    def test_new_agent_in_same_pane_is_new_identity(self):
        a = dict(REAL_RESULT["agents"][0])
        b = dict(a, agent_session={"value": "other"})
        self.assertNotEqual(agent_identity(a), agent_identity(b))

    def test_client_process_match(self):
        for cmd in ["herdr", "/opt/homebrew/bin/herdr", "herdr --session work", "herdr session attach work"]:
            self.assertTrue(_CLIENT.match(cmd), cmd)
        for cmd in ["herdr server", "herdr agent list", "herdr-other", "vim herdr"]:
            self.assertFalse(_CLIENT.match(cmd), cmd)


class FlakySource:
    def __init__(self):
        self.available = True

    def poll(self, t):
        if not self.available:
            return Frame(agents=None, note="weg")
        return Frame(parse_agents(REAL_RESULT))


def toggle_report():
    from herdr_keys.protocol import EVENT_MAGIC, PROTOCOL_VERSION, REPORT_SIZE

    r = bytearray(REPORT_SIZE)
    r[:5] = EVENT_MAGIC + bytes([PROTOCOL_VERSION, 0x02])
    return bytes(r)


class OutageTest(unittest.TestCase):
    def test_outage_keeps_heartbeat_without_source(self):
        source = FlakySource()
        runner, dev, clock, _, _ = make_runner(source)
        runner.step()
        self.assertEqual(dev.sent[-1][17], 0x03)  # enabled + source
        self.assertEqual(dev.sent[-1][6], State.BLOCKED)

        source.available = False
        clock.t = 1.0
        runner.step()
        self.assertEqual(dev.sent[-1][17], 0x01, "source flag cleared")
        self.assertEqual(dev.sent[-1][5:15], bytes(10), "no slot states without Herdr")
        count = len(dev.sent)
        clock.t = 2.0
        runner.step()
        self.assertGreater(len(dev.sent), count, "heartbeat continues, so Fn+^ keeps working")

        source.available = True
        clock.t = 3.0
        runner.step()
        self.assertEqual(dev.sent[-1][17], 0x03)


class SwitchTest(unittest.TestCase):
    def test_toggle_answers_at_once_and_blocks_jumps(self):
        runner, dev, clock, focused, logs = make_runner(FlakySource())
        runner.step()
        count = len(dev.sent)
        dev.incoming.append(toggle_report())
        clock.t = 0.1  # before the next heartbeat would be due
        runner.step()
        self.assertGreater(len(dev.sent), count, "status sent right after the toggle")
        self.assertEqual(dev.sent[-1][17], 0x02, "switched off, source still ok")
        self.assertEqual(dev.sent[-1][5:15], bytes(10))

        from .test_runner import jump

        dev.incoming.append(jump(0, runner.table.seq))
        runner.step()
        self.assertEqual(focused, [])

        dev.incoming.append(toggle_report())
        runner.step()
        self.assertEqual(dev.sent[-1][17], 0x03)

    def test_file_switch_persists(self):
        import tempfile
        from pathlib import Path

        from herdr_keys.settings import FileSwitch

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sub" / "state.json"
            self.assertTrue(FileSwitch(path).enabled, "default on")
            FileSwitch(path).toggle()
            self.assertFalse(FileSwitch(path).enabled)


class UnseenTest(unittest.TestCase):
    def run_states(self, steps):
        from herdr_keys.herdr import UnseenTracker
        from herdr_keys.slots import Agent

        tracker = UnseenTracker()
        shown = []
        for state, focused in steps:
            shown.append(tracker.apply([(Agent("w1:p1#s", "a", state), focused)])[0].state)
        return shown

    def test_finish_in_unfocused_pane_is_done_until_focused(self):
        shown = self.run_states(
            [(State.WORKING, False), (State.IDLE, False), (State.IDLE, False), (State.IDLE, True), (State.IDLE, False)]
        )
        self.assertEqual(shown, [State.WORKING, State.DONE, State.DONE, State.IDLE, State.IDLE])

    def test_finish_in_focused_pane_stays_idle(self):
        self.assertEqual(self.run_states([(State.WORKING, True), (State.IDLE, True)]), [State.WORKING, State.IDLE])

    def test_new_work_clears_done(self):
        shown = self.run_states([(State.BLOCKED, False), (State.IDLE, False), (State.WORKING, False)])
        self.assertEqual(shown, [State.BLOCKED, State.DONE, State.WORKING])

    def test_herdr_done_passes_through(self):
        self.assertEqual(self.run_states([(State.DONE, False)]), [State.DONE])


class ActivatorTest(unittest.TestCase):
    def test_rapid_requests_collapse(self):
        import time
        from unittest import mock

        from herdr_keys import window_macos

        calls = []
        with mock.patch.object(window_macos, "activate_herdr_terminal", lambda: calls.append(1) or "x"):
            act = window_macos.WindowActivator(lambda m: None, settle_s=0.05)
            for _ in range(5):
                act.request()
                time.sleep(0.01)
            time.sleep(0.2)
        self.assertEqual(len(calls), 1)


if __name__ == "__main__":
    unittest.main()
