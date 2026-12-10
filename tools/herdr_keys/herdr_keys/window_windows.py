"""Bring the terminal window that runs the Herdr client to the front (Windows).

The client's console tells us its window: under Windows Terminal (ConPTY) the
console window is a hidden PseudoConsoleWindow owned by the terminal's window,
under the classic console host it is the window itself. Reading it needs
AttachConsole, which is process-wide, so a short-lived child process does it.
Terminals without that link (WezTerm, VS Code, ...) are found through the
process tree. When no Herdr client runs, a new terminal window starts `herdr`.

Limits: the whole window comes to the front; when Herdr sits in a background
tab of Windows Terminal, that tab is not selected.
"""

from __future__ import annotations

import ntpath
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

from . import winapi
from .activator import BackgroundActivator

DETACHED_PROCESS = 0x00000008
CREATE_NEW_CONSOLE = 0x00000010
TERMINAL_CLASSES = ("CASCADIA_HOSTING_WINDOW_CLASS", "ConsoleWindowClass")
PSEUDO_CONSOLE = "PseudoConsoleWindow"

_ARG = r'(?:"[^"]*"|\S+)'
# The interactive client: `herdr`, `herdr --session x`, `herdr session attach x`.
_CLIENT_ARGS = re.compile(rf"^(\s+--session\s+{_ARG}|\s+session\s+attach\s+{_ARG})?\s*$")
_EXE = re.compile(r'^\s*(?:"([^"]*)"|(\S+))(.*)$', re.S)

# Runs in a child without its own console: attach to the client's console and
# print the console window and its root owner (the terminal window).
_PROBE = r"""
import ctypes, sys
k = ctypes.WinDLL("kernel32"); u = ctypes.WinDLL("user32")
k.GetConsoleWindow.restype = ctypes.c_void_p
u.GetAncestor.argtypes = [ctypes.c_void_p, ctypes.c_uint]; u.GetAncestor.restype = ctypes.c_void_p
k.FreeConsole()
if not k.AttachConsole(int(sys.argv[1])):
    sys.exit(2)
h = k.GetConsoleWindow()
print(h or 0, (u.GetAncestor(h, 3) if h else 0) or 0)
k.FreeConsole()
"""


class WindowError(Exception):
    pass


def is_client_cmdline(cmd: str) -> bool:
    m = _EXE.match(cmd or "")
    if not m:
        return False
    exe = ntpath.basename(m.group(1) if m.group(1) is not None else m.group(2)).lower()
    return exe in ("herdr", "herdr.exe") and bool(_CLIENT_ARGS.match(m.group(3)))


def herdr_client_pids(procs: dict[int, tuple[int, str]], cmdline=None) -> list[int]:
    cmdline = cmdline or winapi.command_line
    return [
        pid
        for pid, (_, exe) in sorted(procs.items())
        if exe.lower() == "herdr.exe" and is_client_cmdline(cmdline(pid) or "")
    ]


def _probe_python() -> str:
    # The console python next to the base interpreter: pythonw may have no stdout,
    # and the venv launcher would add a second process.
    base = Path(getattr(sys, "_base_executable", None) or sys.executable)
    exe = base.with_name("python.exe")
    return str(exe if exe.exists() else base)


def console_root_window(pid: int) -> int | None:
    """The window that hosts the console of `pid` (owner of a ConPTY pseudo window)."""
    proc = subprocess.run(
        [_probe_python(), "-I", "-S", "-c", _PROBE, str(pid)],
        capture_output=True,
        text=True,
        timeout=5,
        check=False,
        creationflags=DETACHED_PROCESS,
    )
    parts = proc.stdout.split()
    if proc.returncode != 0 or len(parts) != 2:
        return None
    console, root = (int(p) for p in parts)
    return root or console or None


def find_window(pid: int, procs, windows: list[winapi.Window], console_root=None, info=None) -> int | None:
    console_root = console_root or console_root_window
    info = info or winapi.window_info
    root = console_root(pid)
    if root:
        w = info(root)
        if w.visible and w.cls != PSEUDO_CONSOLE:
            return root
    # Fallback: the nearest ancestor process that owns a visible main window.
    main = {}
    for w in windows:
        if w.visible and not w.owner and w.title and w.cls != PSEUDO_CONSOLE:
            main.setdefault(w.pid, w.hwnd)
    seen = set()
    while pid and pid not in seen:
        seen.add(pid)
        if pid in main:
            return main[pid]
        pid = procs.get(pid, (0, ""))[0]
    return None


def _describe(hwnd: int, procs) -> str:
    w = winapi.window_info(hwnd)
    return f"{procs.get(w.pid, (0, '?'))[1]} „{w.title}“"


def _activate(hwnd: int, procs) -> str:
    if not winapi.activate(hwnd):
        raise WindowError("Windows hat das Fenster nicht nach vorn gelassen (Vordergrund-Sperre)")
    return _describe(hwnd, procs)


def activate_herdr_terminal() -> str:
    """Returns a description of the activated window."""
    procs = winapi.processes()
    pids = herdr_client_pids(procs)
    if not pids:
        return open_herdr_window()
    windows = winapi.top_windows()
    for pid in pids:
        hwnd = find_window(pid, procs, windows)
        if hwnd:
            return _activate(hwnd, procs)
    raise WindowError(f"Herdr-Client läuft (PID {', '.join(map(str, pids))}), aber kein Terminalfenster dazu gefunden")


def new_window_command(which=shutil.which) -> tuple[list[str], int]:
    """A new terminal window running `herdr` in a shell, so detaching leaves the shell open."""
    shell = [which("pwsh") or "powershell.exe", "-NoLogo", "-NoExit", "-Command", "herdr"]
    wt = which("wt")
    if wt:
        return [wt, "-w", "new", *shell], 0
    return shell, CREATE_NEW_CONSOLE


def open_herdr_window(wait_s: float = 8.0) -> str:
    cmd, flags = new_window_command()
    winapi.unlock_foreground()
    winapi.allow_foreground_any()
    subprocess.Popen(
        cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=flags
    )
    # Bring it to the front ourselves once the client is up; the new window may
    # have opened behind the active app.
    deadline = time.monotonic() + wait_s
    while time.monotonic() < deadline:
        time.sleep(0.25)
        procs = winapi.processes()
        for pid in herdr_client_pids(procs):
            hwnd = find_window(pid, procs, winapi.top_windows())
            if hwnd:
                _activate(hwnd, procs)
                return "neues Terminalfenster mit herdr"
    return "neues Terminalfenster mit herdr gestartet (noch nicht bereit)"


def activate_any_terminal() -> str:
    """Demo: the frontmost terminal window, whatever runs in it."""
    procs = winapi.processes()
    for w in winapi.top_windows():
        if w.visible and w.cls in TERMINAL_CLASSES:
            return _activate(w.hwnd, procs)
    raise WindowError("kein Terminalfenster offen")


def activate_wsl_terminal(distro: str) -> str:
    from .wsl import CLIENT_MARKER, command, running_distros

    title = f"Herdr WSL ({distro})"

    def find():
        windows = {w.hwnd for w in winapi.top_windows() if w.visible and w.cls == TERMINAL_CLASSES[0] and w.title == title}
        if not windows:
            return None
        procs = winapi.processes()
        for pid, (_, exe) in procs.items():
            if exe.lower() != "wsl.exe":
                continue
            cmd = (winapi.command_line(pid) or "").rstrip()
            if not cmd.endswith((f" {CLIENT_MARKER}", f' "{CLIENT_MARKER}"')):
                continue
            if (hwnd := console_root_window(pid)) in windows:
                return hwnd, procs
        return None

    if match := find():
        return _activate(*match)
    if not (wt := shutil.which("wt")):
        raise WindowError("Windows Terminal (wt.exe) nicht gefunden")
    if distro not in running_distros():
        raise WindowError(f"WSL ({distro}) läuft nicht mehr")
    winapi.unlock_foreground()
    winapi.allow_foreground_any()
    subprocess.Popen(
        [wt, "-w", "new", "new-tab", "--title", title, "--suppressApplicationTitle", *command(distro)],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    deadline = time.monotonic() + 8.0
    while time.monotonic() < deadline:
        if match := find():
            return _activate(*match)
        time.sleep(0.25)
    raise WindowError(f"kein laufender Herdr-Client im Windows-Terminalfenster „{title}“ gefunden")


def make_mixed_focus(log, window: bool):
    from .herdr import HerdrError, focus_agent
    from .wsl import focus_wsl

    def jump(agent):
        distro = agent.wsl_distro
        try:
            if distro:
                focus_wsl(agent, distro)
            else:
                focus_agent(agent, None)
        except HerdrError as exc:
            log(f"  kein Sprung: {exc}")
            return None
        log("  Pane in Herdr fokussiert")
        if window:
            return activate_wsl_terminal(distro) if distro else activate_herdr_terminal()
        return None

    return BackgroundActivator(log, jump).request


class WindowActivator(BackgroundActivator):
    """Brings the Herdr window to the front in a background thread."""

    def __init__(self, log, settle_s: float = 0.12) -> None:
        # Late lookup, so tests can patch activate_herdr_terminal.
        super().__init__(log, lambda: activate_herdr_terminal(), settle_s)
