import subprocess
import unittest
from concurrent.futures import Future
from dataclasses import replace
from unittest import mock

from herdr_keys import window_windows, wsl
from herdr_keys.demo import Frame
from herdr_keys.herdr import HerdrError
from herdr_keys.protocol import State
from herdr_keys.slots import Agent, SlotTable
from herdr_keys.winapi import Window

NATIVE = Agent("w1:p1#term", "Windows agent", State.WORKING)
LINUX = replace(NATIVE, label="WSL agent", state=State.BLOCKED, wsl_distro="Ubuntu")


class MixedSlotsTest(unittest.TestCase):
    def test_fill_from_both_ends_and_share_excess_capacity(self):
        windows = [replace(NATIVE, id=f"win{i}") for i in range(10)]
        linux = [replace(LINUX, id=f"wsl{i}") for i in range(10)]
        for nw, nl, shown_windows, shown_linux in [(3, 2, 3, 2), (8, 8, 5, 5), (9, 2, 8, 2), (1, 10, 1, 9), (0, 10, 0, 10)]:
            with self.subTest(windows=nw, linux=nl):
                actual = wsl.split_slots(windows[:nw], linux[:nl])
                self.assertEqual(actual, windows[:shown_windows] + [None] * (10 - shown_windows - shown_linux)
                                 + linux[:shown_linux][::-1])

    def test_backend_change_invalidates_same_pane_identity_but_status_does_not(self):
        table = SlotTable()
        table.update([NATIVE, None])
        seq = table.seq
        self.assertFalse(table.update([replace(NATIVE, state=State.DONE), None]))
        self.assertTrue(table.update([LINUX, None]))
        self.assertEqual(table.resolve(0, seq).kind, "stale")


class WslSourceTest(unittest.TestCase):
    def test_decodes_windows_listing_and_only_uses_running_default(self):
        listing = "* Ubuntu Dev     Stopped     2\r\n  Other     Running     2\r\n".encode("utf-16-le")
        running = "Other\r\n".encode("utf-16-le")
        with mock.patch.object(wsl.subprocess, "run", side_effect=[
            subprocess.CompletedProcess([], 0, running), subprocess.CompletedProcess([], 0, listing),
        ]) as run, mock.patch.object(wsl, "run_command") as cli:
            frame, _ = wsl.MixedSource()._poll_wsl()
        self.assertIsNone(frame.agents)
        cli.assert_not_called()
        self.assertEqual([call.args[0] for call in run.call_args_list], [
            ["wsl.exe", "--list", "--running", "--quiet"], ["wsl.exe", "--list", "--verbose"],
        ])

    def test_pending_or_unavailable_wsl_keeps_native_slots_and_later_recovers(self):
        source = wsl.MixedSource()
        pending, next_poll = Future(), Future()
        with mock.patch.object(source._native, "poll", return_value=Frame([NATIVE])), mock.patch.object(
            source._pool, "submit", side_effect=[pending, next_poll],
        ):
            self.assertEqual(source.poll(0).agents, [NATIVE] + [None] * 9)
            self.assertEqual(source.poll(1).agents, [NATIVE] + [None] * 9)
            pending.set_result((Frame(None), 2))
            self.assertEqual(source.poll(2).agents, [NATIVE] + [None] * 9)
            source.poll(4)
            next_poll.set_result((Frame([LINUX]), 1))
            self.assertEqual(source.poll(5).agents, [NATIVE] + [None] * 8 + [LINUX])

    def test_focus_rechecks_agent_via_same_distro_and_refuses_stale_agent(self):
        pane = {"pane_id": "w1:p1", "terminal_id": "term"}
        with mock.patch.object(wsl, "running_distros", return_value={"Ubuntu"}), mock.patch.object(
            wsl, "run_command", side_effect=[{"agent": pane}, {}, {"agent": dict(pane, terminal_id="new")}],
        ) as cli:
            wsl.focus_wsl(LINUX, "Ubuntu")
            with self.assertRaises(HerdrError):
                wsl.focus_wsl(LINUX, "Ubuntu")
        self.assertEqual([call.args[0] for call in cli.call_args_list], [
            wsl.command("Ubuntu", "agent", "get", "w1:p1"),
            wsl.command("Ubuntu", "agent", "focus", "w1:p1"),
            wsl.command("Ubuntu", "agent", "get", "w1:p1"),
        ])


class WslWindowTest(unittest.TestCase):
    def test_routes_focus_and_window_to_each_agents_own_backend(self):
        with mock.patch.object(window_windows, "BackgroundActivator", side_effect=lambda log, fn: mock.Mock(
            request=fn,
        )), mock.patch("herdr_keys.herdr.focus_agent") as native, mock.patch.object(
            wsl, "focus_wsl",
        ) as linux, mock.patch.object(window_windows, "activate_herdr_terminal") as native_window, mock.patch.object(
            window_windows, "activate_wsl_terminal",
        ) as linux_window:
            focus = window_windows.make_mixed_focus(lambda msg: None, window=True)
            focus(NATIVE)
            focus(LINUX)
        native.assert_called_once_with(NATIVE, None)
        linux.assert_called_once_with(LINUX, "Ubuntu")
        native_window.assert_called_once_with()
        linux_window.assert_called_once_with("Ubuntu")

    def test_ignores_stale_window_and_reuses_only_window_with_live_client(self):
        title = "Herdr WSL (Ubuntu)"
        cls = window_windows.TERMINAL_CLASSES[0]
        stale = Window(1, 1, cls, title, True, None)
        live = Window(2, 1, cls, title, True, None)
        unrelated = {3: (1, "wsl.exe")}
        with_client = {**unrelated, 4: (1, "wsl.exe")}
        api = mock.Mock()
        api.top_windows.side_effect = [[stale], [stale, live], [stale, live]]
        api.processes.side_effect = [unrelated, with_client, with_client]
        api.command_line.side_effect = {3: "wsl.exe --distribution Ubuntu", 4: subprocess.list2cmdline(wsl.command("Ubuntu"))}.get
        with mock.patch.object(window_windows, "winapi", api), mock.patch.object(
            wsl, "running_distros", return_value={"Ubuntu"},
        ), mock.patch.object(window_windows.shutil, "which", return_value="wt.exe"), mock.patch.object(
            window_windows.subprocess, "Popen",
        ) as start, mock.patch.object(window_windows, "_activate") as activate, mock.patch.object(
            window_windows, "console_root_window", side_effect={3: stale.hwnd, 4: live.hwnd}.get,
        ):
            window_windows.activate_wsl_terminal("Ubuntu")
            window_windows.activate_wsl_terminal("Ubuntu")
        start.assert_called_once()
        self.assertEqual(start.call_args.args[0], [
            "wt.exe", "-w", "new", "new-tab", "--title", title, "--suppressApplicationTitle", *wsl.command("Ubuntu"),
        ])
        self.assertEqual([call.args[0] for call in activate.call_args_list], [live.hwnd, live.hwnd])
