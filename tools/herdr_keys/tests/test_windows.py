"""Windows-specific parts, with Win32 replaced by fakes: runs on macOS too."""

import subprocess
import tempfile
import time
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

from herdr_keys import herdr, window_windows
from herdr_keys.winapi import Window

PIPE = r"C:\Users\me\AppData\Roaming\herdr\herdr.sock"


class SocketPathTest(unittest.TestCase):
    def test_windows_uses_appdata(self):
        path = herdr.socket_path("win32", {"APPDATA": r"C:\Users\me\AppData\Roaming"})
        self.assertEqual(str(path).replace("/", "\\"), PIPE)

    def test_macos_unchanged(self):
        self.assertEqual(herdr.socket_path("darwin", {}), Path.home() / ".config" / "herdr" / "herdr.sock")

    def test_env_override(self):
        for platform in ("win32", "darwin"):
            self.assertEqual(herdr.socket_path(platform, {"HERDR_SOCKET_PATH": "/x/y.sock"}), Path("/x/y.sock"))


class ServerRunningTest(unittest.TestCase):
    def test_windows_checks_named_pipe(self):
        pipes = ["InitShutdown", PIPE.lower(), r"C:\Users\me\AppData\Roaming\herdr\herdr-client.sock"]
        self.assertTrue(herdr.server_running(Path(PIPE), "win32", lambda d: pipes))
        self.assertFalse(herdr.server_running(Path(PIPE), "win32", lambda d: ["InitShutdown"]))

    def test_windows_stale_marker_file_is_not_a_server(self):
        with tempfile.TemporaryDirectory() as tmp:
            marker = Path(tmp) / "herdr.sock"
            marker.write_text("18736:1796854176839171300")
            self.assertFalse(herdr.server_running(marker, "win32", lambda d: []))

    def test_windows_listdir_error(self):
        def broken(_):
            raise OSError("no pipes")

        self.assertFalse(herdr.server_running(Path(PIPE), "win32", broken))

    def test_unix_checks_socket_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            sock = Path(tmp) / "herdr.sock"
            self.assertFalse(herdr.server_running(sock, "darwin"))
            sock.touch()
            self.assertTrue(herdr.server_running(sock, "darwin"))


class HerdrCommandTest(unittest.TestCase):
    def setUp(self):
        herdr._image_cache.clear()

    def test_server_pid_from_marker(self):
        with tempfile.TemporaryDirectory() as tmp:
            marker = Path(tmp) / "herdr.sock"
            marker.write_text("18736:1796854176839171300")
            self.assertEqual(herdr.server_pid(marker), 18736)
            marker.write_text("garbage")
            self.assertIsNone(herdr.server_pid(marker))
        self.assertIsNone(herdr.server_pid(Path("/does/not/exist")))

    def test_windows_uses_server_binary(self):
        exe = r"C:\Users\me\.herdr\packages\standalone\releases\0.9.6-x86_64-pc-windows-msvc\herdr.exe"
        self.assertEqual(herdr.herdr_command("win32", lambda: 42, lambda pid: exe), exe)

    def test_windows_falls_back_to_path(self):
        self.assertEqual(herdr.herdr_command("win32", lambda: None), "herdr")
        reused = herdr.herdr_command("win32", lambda: 43, lambda pid: r"C:\Windows\notepad.exe")
        self.assertEqual(reused, "herdr", "PID reused by another program")

    def test_macos_plain_name(self):
        self.assertEqual(herdr.herdr_command("darwin", lambda: 42, lambda pid: "/x/herdr"), "herdr")

    def test_no_console_window_on_windows(self):
        self.assertEqual(herdr.spawn_kwargs("win32"), {"creationflags": 0x08000000})
        self.assertEqual(herdr.spawn_kwargs("darwin"), {})


class RunCliTest(unittest.TestCase):
    def fake_run(self, stdout="", stderr="", code=0):
        calls = []

        def run(cmd, **kwargs):
            calls.append((cmd, kwargs))
            return subprocess.CompletedProcess(cmd, code, stdout, stderr)

        return calls, run

    def test_utf8_and_result(self):
        calls, run = self.fake_run('{"result": {"agents": []}}')
        with mock.patch.object(herdr.subprocess, "run", run), mock.patch.object(herdr, "herdr_command", lambda: "herdr"):
            self.assertEqual(herdr.run_cli("agent", "list"), {"agents": []})
        self.assertEqual(calls[0][1]["encoding"], "utf-8")
        self.assertEqual(calls[0][1]["errors"], "replace")

    def test_error_json_on_stderr(self):
        err = '{"error":{"code":"agent_not_found","message":"agent target w9:p9 not found"},"id":"cli:agent:get"}'
        _, run = self.fake_run("", err, 1)
        with mock.patch.object(herdr.subprocess, "run", run), mock.patch.object(herdr, "herdr_command", lambda: "herdr"):
            with self.assertRaises(herdr.HerdrError) as ctx:
                herdr.run_cli("agent", "get", "w9:p9")
        self.assertEqual(str(ctx.exception), "agent_not_found: agent target w9:p9 not found")

    def test_windows_cwd_label(self):
        result = {"agents": [{"agent": "claude", "pane_id": "w1:p1", "cwd": "D:\\dev\\github\\qmk_firmware\\"}]}
        self.assertEqual(herdr.parse_agents(result)[0].label, "claude w1:p1 (qmk_firmware)")


EXE = r'"C:\Users\me\.herdr\packages\standalone\releases\0.9.5-x86_64-pc-windows-msvc\herdr.exe"'


class ClientCmdlineTest(unittest.TestCase):
    def test_clients(self):
        for cmd in [
            EXE,
            EXE + " ",
            "herdr",
            "herdr.exe --session work",
            EXE + ' --session "my work"',
            EXE + " session attach work",
            r"C:\tools\HERDR.EXE",
        ]:
            self.assertTrue(window_windows.is_client_cmdline(cmd), cmd)

    def test_not_clients(self):
        for cmd in [EXE + " server", EXE + " agent list", "herdr-other.exe", "vim herdr", "", EXE + " --session"]:
            self.assertFalse(window_windows.is_client_cmdline(cmd), cmd)

    def test_client_pids(self):
        procs = {548: (2872, "herdr.exe"), 18736: (548, "herdr.exe"), 2872: (20684, "powershell.exe"), 99: (1, "herdr.exe")}
        cmdlines = {548: EXE, 18736: EXE + " server", 2872: "powershell.exe", 99: None}
        self.assertEqual(window_windows.herdr_client_pids(procs, cmdlines.get), [548])


# Process tree of a real session: herdr client in PowerShell in Windows Terminal.
PROCS = {548: (2872, "herdr.exe"), 2872: (20684, "powershell.exe"), 20684: (12272, "WindowsTerminal.exe")}
WT = Window(393396, 20684, "CASCADIA_HOSTING_WINDOW_CLASS", "WORKSTATION: qmk_firmware", True, None)
PSEUDO = Window(329270, 2872, "PseudoConsoleWindow", "", True, None)


class FindWindowTest(unittest.TestCase):
    def info(self, hwnd):
        return {w.hwnd: w for w in (WT, PSEUDO)}[hwnd]

    def test_conpty_owner(self):
        hwnd = window_windows.find_window(548, PROCS, [WT], console_root=lambda pid: WT.hwnd, info=self.info)
        self.assertEqual(hwnd, WT.hwnd)

    def test_unowned_pseudo_console_falls_back_to_process_tree(self):
        tool = Window(7, 2872, "SomeTerminal", "", True, 5)  # owned: not a main window
        hwnd = window_windows.find_window(
            548, PROCS, [PSEUDO, tool, WT], console_root=lambda pid: PSEUDO.hwnd, info=self.info
        )
        self.assertEqual(hwnd, WT.hwnd)

    def test_nothing_found(self):
        hwnd = window_windows.find_window(548, PROCS, [], console_root=lambda pid: None, info=self.info)
        self.assertIsNone(hwnd)

    def test_cycle_in_process_tree_ends(self):
        procs = {1: (2, "a"), 2: (1, "b")}
        self.assertIsNone(window_windows.find_window(1, procs, [], console_root=lambda pid: None, info=self.info))


class FakeWinapi:
    def __init__(self, procs, activate_ok=True):
        self.procs = procs
        self.activate_ok = activate_ok
        self.activated = []

    def processes(self):
        return self.procs

    def command_line(self, pid):
        return EXE if pid == 548 else "x"

    def top_windows(self):
        return []  # only the patched console lookup can find the window, never the process-tree fallback

    def window_info(self, hwnd):
        return WT

    def activate(self, hwnd):
        self.activated.append(hwnd)
        return self.activate_ok


class ActivateTest(unittest.TestCase):
    def patched(self, fake):
        return mock.patch.multiple(
            window_windows, winapi=fake, console_root_window=lambda pid: WT.hwnd
        )

    def test_activates_herdr_window(self):
        fake = FakeWinapi(PROCS)
        with self.patched(fake):
            desc = window_windows.activate_herdr_terminal()
        self.assertEqual(fake.activated, [WT.hwnd])
        self.assertIn("WindowsTerminal.exe", desc)

    def test_foreground_lock_is_reported(self):
        with self.patched(FakeWinapi(PROCS, activate_ok=False)):
            with self.assertRaises(window_windows.WindowError):
                window_windows.activate_herdr_terminal()

    def test_no_client_opens_new_window(self):
        with self.patched(FakeWinapi({})), mock.patch.object(window_windows, "open_herdr_window", lambda: "neu"):
            self.assertEqual(window_windows.activate_herdr_terminal(), "neu")

    def test_new_window_command(self):
        which = {"wt": r"C:\WindowsApps\wt.exe", "pwsh": None}.get
        cmd, flags = window_windows.new_window_command(which)
        self.assertEqual(cmd, [r"C:\WindowsApps\wt.exe", "-w", "new", "powershell.exe", "-NoLogo", "-NoExit", "-Command", "herdr"])
        self.assertEqual(flags, 0)
        cmd, flags = window_windows.new_window_command({"pwsh": "pwsh.exe"}.get)
        self.assertEqual(cmd[0], "pwsh.exe")
        self.assertEqual(flags, window_windows.CREATE_NEW_CONSOLE)

    def test_background_activator_collapses(self):
        calls = []
        with mock.patch.object(window_windows, "activate_herdr_terminal", lambda: calls.append(1) or "x"):
            act = window_windows.WindowActivator(lambda m: None, settle_s=0.05)
            for _ in range(5):
                act.request()
                time.sleep(0.01)
            time.sleep(0.2)
        self.assertEqual(len(calls), 1)

    def test_activator_survives_errors(self):
        logs = []

        def boom():
            raise RuntimeError("kaputt")

        with mock.patch.object(window_windows, "activate_herdr_terminal", boom):
            act = window_windows.WindowActivator(logs.append, settle_s=0.01)
            act.request()
            time.sleep(0.1)
        self.assertEqual(logs, ["  Fenster nicht nach vorn geholt: kaputt"])


class AutostartTest(unittest.TestCase):
    NS = {"t": "http://schemas.microsoft.com/windows/2004/02/mit/task"}

    def xml(self):
        from herdr_keys import autostart_windows as aw

        text = aw.task_xml(r"PC\me & co", r"D:\q\.venv\Scripts\pythonw.exe", Path(r"D:\q\tools\herdr_keys"), Path(r"C:\L\herdr_keys.log"))
        return ET.fromstring(text.split("?>", 1)[1])  # ElementTree refuses the UTF-16 declaration on a str

    def test_task_definition(self):
        root = self.xml()
        get = lambda path: root.find(path, self.NS).text  # noqa: E731
        self.assertEqual(get("t:Triggers/t:LogonTrigger/t:UserId"), r"PC\me & co")
        self.assertEqual(get("t:Triggers/t:LogonTrigger/t:Repetition/t:Interval"), "PT1M")
        self.assertEqual(get("t:Settings/t:MultipleInstancesPolicy"), "IgnoreNew")
        self.assertEqual(get("t:Settings/t:ExecutionTimeLimit"), "PT0S")
        self.assertEqual(get("t:Settings/t:DisallowStartIfOnBatteries"), "false")
        self.assertEqual(get("t:Actions/t:Exec/t:Command"), r"D:\q\.venv\Scripts\pythonw.exe")
        self.assertEqual(get("t:Actions/t:Exec/t:Arguments"), r'-u -m herdr_keys run --log "C:\L\herdr_keys.log"')
        self.assertEqual(get("t:Actions/t:Exec/t:WorkingDirectory"), r"D:\q\tools\herdr_keys")

    def test_pythonw_next_to_python(self):
        from herdr_keys import autostart_windows as aw

        with tempfile.TemporaryDirectory() as tmp:
            python = Path(tmp) / "python.exe"
            self.assertEqual(aw.pythonw(str(python)), str(python), "no pythonw: keep python")
            (Path(tmp) / "pythonw.exe").touch()
            self.assertEqual(aw.pythonw(str(python)), str(Path(tmp) / "pythonw.exe"))

    def test_user(self):
        from herdr_keys import autostart_windows as aw

        self.assertEqual(aw.current_user({"USERDOMAIN": "PC", "USERNAME": "me"}), r"PC\me")
        self.assertEqual(aw.current_user({"USERNAME": "me"}), "me")

    def test_install_creates_and_starts(self):
        from herdr_keys import autostart_windows as aw

        calls, xml_files = [], []

        def run(*args):
            calls.append(args[1:3])
            if "/XML" in args:
                xml_files.append(Path(args[args.index("/XML") + 1]).read_bytes())
            return subprocess.CompletedProcess(args, 1 if args[1] == "/Query" else 0, "", "")

        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(aw, "_run", run), mock.patch.object(
            aw, "LOG", Path(tmp) / "logs" / "herdr_keys.log"
        ):
            self.assertEqual(aw.install(lambda m: None, wsl=True), 0)
            self.assertTrue((Path(tmp) / "logs").is_dir())
        self.assertEqual([c[0] for c in calls], ["/Query", "/Create", "/Run"])
        self.assertTrue(xml_files[0].startswith(b"\xff\xfe"), "UTF-16 with BOM")
        self.assertIn('--wsl</Arguments>', xml_files[0].decode("utf-16"))

    def test_helper_pids(self):
        from herdr_keys import autostart_windows as aw

        run = r'pythonw.exe -u -m herdr_keys run --log "x"'
        procs = {10: (1, "pythonw.exe"), 11: (1, "python.exe"), 12: (1, "pythonw.exe"), 13: (10, "pythonw.exe")}
        cmd = {10: run, 11: "python.exe -m herdr_keys selftest", 12: None, 13: run}
        self.assertEqual(aw.helper_pids(procs, cmd.get), [13], "venv launcher 10 hides behind its child")


class LogFileTest(unittest.TestCase):
    def test_rotates_once(self):
        from herdr_keys.__main__ import open_log

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sub" / "h.log"
            with open_log(path, max_bytes=10) as fh:
                fh.write("ä" * 20 + "\n")
            with open_log(path, max_bytes=10) as fh:
                fh.write("neu\n")
            self.assertEqual(path.read_text(encoding="utf-8"), "neu\n")
            self.assertTrue(path.with_name("h.log.1").exists())


if __name__ == "__main__":
    unittest.main()
