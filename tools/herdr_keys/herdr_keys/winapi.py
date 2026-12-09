"""Thin ctypes wrappers for the few Win32 calls the helper needs.

Importable on every platform (the DLLs load on first use), so tests can run on
macOS with these functions replaced by fakes.
"""

from __future__ import annotations

import ctypes
from ctypes import POINTER, byref, c_int, c_int32, c_size_t, c_uint32, c_ushort, c_void_p, c_wchar, sizeof
from functools import lru_cache
from typing import NamedTuple

DWORD = c_uint32

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
ProcessCommandLineInformation = 60
TH32CS_SNAPPROCESS = 0x2
GW_OWNER = 4
SW_RESTORE = 9
ASFW_ANY = 0xFFFFFFFF
INPUT_MOUSE = 0
PM_NOREMOVE = 0


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", DWORD),
        ("cntUsage", DWORD),
        ("th32ProcessID", DWORD),
        ("th32DefaultHeapID", c_size_t),
        ("th32ModuleID", DWORD),
        ("cntThreads", DWORD),
        ("th32ParentProcessID", DWORD),
        ("pcPriClassBase", c_int32),
        ("dwFlags", DWORD),
        ("szExeFile", c_wchar * 260),
    ]


class UNICODE_STRING(ctypes.Structure):
    _fields_ = [("Length", c_ushort), ("MaximumLength", c_ushort), ("Buffer", c_void_p)]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", c_int32),
        ("dy", c_int32),
        ("mouseData", DWORD),
        ("dwFlags", DWORD),
        ("time", DWORD),
        ("dwExtraInfo", c_size_t),
    ]


class INPUT(ctypes.Structure):
    # MOUSEINPUT is the largest member of the union, so it alone gives the right size.
    _fields_ = [("type", DWORD), ("mi", MOUSEINPUT)]


class Window(NamedTuple):
    hwnd: int
    pid: int
    cls: str
    title: str
    visible: bool
    owner: int | None


@lru_cache(maxsize=None)
def _k32():
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateToolhelp32Snapshot.argtypes = [DWORD, DWORD]
    k.CreateToolhelp32Snapshot.restype = c_void_p
    k.Process32FirstW.argtypes = [c_void_p, POINTER(PROCESSENTRY32W)]
    k.Process32NextW.argtypes = [c_void_p, POINTER(PROCESSENTRY32W)]
    k.OpenProcess.argtypes = [DWORD, c_int, DWORD]
    k.OpenProcess.restype = c_void_p
    k.CloseHandle.argtypes = [c_void_p]
    k.QueryFullProcessImageNameW.argtypes = [c_void_p, DWORD, ctypes.c_wchar_p, POINTER(DWORD)]
    k.GetCurrentThreadId.restype = DWORD
    return k


@lru_cache(maxsize=None)
def _ntdll():
    n = ctypes.WinDLL("ntdll")
    n.NtQueryInformationProcess.argtypes = [c_void_p, c_int, c_void_p, DWORD, POINTER(DWORD)]
    n.NtQueryInformationProcess.restype = c_int32
    return n


@lru_cache(maxsize=None)
def _u32():
    u = ctypes.WinDLL("user32", use_last_error=True)
    hwnd = c_void_p
    u.EnumWindows.argtypes = [c_void_p, c_void_p]
    u.GetWindowThreadProcessId.argtypes = [hwnd, POINTER(DWORD)]
    u.GetWindowThreadProcessId.restype = DWORD
    u.GetClassNameW.argtypes = [hwnd, ctypes.c_wchar_p, c_int]
    u.GetWindowTextW.argtypes = [hwnd, ctypes.c_wchar_p, c_int]
    u.IsWindowVisible.argtypes = [hwnd]
    u.IsIconic.argtypes = [hwnd]
    u.GetWindow.argtypes = [hwnd, ctypes.c_uint]
    u.GetWindow.restype = hwnd
    u.ShowWindow.argtypes = [hwnd, c_int]
    u.SetForegroundWindow.argtypes = [hwnd]
    u.GetForegroundWindow.restype = hwnd
    u.BringWindowToTop.argtypes = [hwnd]
    u.AttachThreadInput.argtypes = [DWORD, DWORD, c_int]
    u.SendInput.argtypes = [ctypes.c_uint, POINTER(INPUT), c_int]
    u.AllowSetForegroundWindow.argtypes = [DWORD]
    u.PeekMessageW.argtypes = [c_void_p, hwnd, ctypes.c_uint, ctypes.c_uint, ctypes.c_uint]
    return u


# -- processes ---------------------------------------------------------------


def processes() -> dict[int, tuple[int, str]]:
    """pid -> (parent pid, exe name)."""
    k = _k32()
    snap = k.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if snap in (None, c_void_p(-1).value):
        raise OSError(ctypes.get_last_error(), "CreateToolhelp32Snapshot fehlgeschlagen")
    out = {}
    try:
        entry = PROCESSENTRY32W()
        entry.dwSize = sizeof(entry)
        ok = k.Process32FirstW(snap, byref(entry))
        while ok:
            out[entry.th32ProcessID] = (entry.th32ParentProcessID, entry.szExeFile)
            ok = k.Process32NextW(snap, byref(entry))
    finally:
        k.CloseHandle(snap)
    return out


def _open(pid: int):
    return _k32().OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)


def command_line(pid: int) -> str | None:
    """Full command line of another process of the same user (Windows 8.1+)."""
    h = _open(pid)
    if not h:
        return None
    try:
        size = DWORD(0)
        _ntdll().NtQueryInformationProcess(h, ProcessCommandLineInformation, None, 0, byref(size))
        if not size.value:
            return None
        buf = ctypes.create_string_buffer(size.value)
        if _ntdll().NtQueryInformationProcess(h, ProcessCommandLineInformation, buf, size, byref(size)) != 0:
            return None
        us = UNICODE_STRING.from_buffer(buf)
        return ctypes.wstring_at(us.Buffer, us.Length // 2) if us.Buffer else ""
    finally:
        _k32().CloseHandle(h)


def image_path(pid: int) -> str | None:
    h = _open(pid)
    if not h:
        return None
    try:
        buf = ctypes.create_unicode_buffer(1024)
        size = DWORD(len(buf))
        if not _k32().QueryFullProcessImageNameW(h, 0, buf, byref(size)):
            return None
        return buf.value
    finally:
        _k32().CloseHandle(h)


# -- windows -----------------------------------------------------------------


def window_info(hwnd: int) -> Window:
    u = _u32()
    pid = DWORD(0)
    u.GetWindowThreadProcessId(hwnd, byref(pid))
    cls = ctypes.create_unicode_buffer(256)
    u.GetClassNameW(hwnd, cls, 256)
    title = ctypes.create_unicode_buffer(512)
    u.GetWindowTextW(hwnd, title, 512)
    return Window(hwnd, pid.value, cls.value, title.value, bool(u.IsWindowVisible(hwnd)), u.GetWindow(hwnd, GW_OWNER))


def top_windows() -> list[Window]:
    """All top-level windows, front to back (z-order)."""
    hwnds: list[int] = []
    proc = ctypes.WINFUNCTYPE(c_int, c_void_p, c_void_p)(lambda h, _: hwnds.append(h) or 1)
    _u32().EnumWindows(proc, None)
    return [window_info(h) for h in hwnds]


def foreground_window() -> int | None:
    return _u32().GetForegroundWindow()


def unlock_foreground() -> None:
    """Lift the foreground lock for this process without a key press.

    Windows only lets the process that sent the last input take the foreground.
    An empty mouse input (no movement, no buttons) counts as input and reaches
    no application; PowerToys uses the same trick.
    """
    inp = INPUT(type=INPUT_MOUSE)
    _u32().SendInput(1, byref(inp), sizeof(INPUT))


def allow_foreground_any() -> None:
    """Let the next process we start (a new terminal) take the foreground."""
    _u32().AllowSetForegroundWindow(ASFW_ANY)


def activate(hwnd: int) -> bool:
    """Bring a top-level window to the front; False if Windows refused."""
    u = _u32()
    if u.IsIconic(hwnd):
        u.ShowWindow(hwnd, SW_RESTORE)
    if u.GetForegroundWindow() == hwnd or u.SetForegroundWindow(hwnd):
        return True
    unlock_foreground()
    if u.SetForegroundWindow(hwnd):
        return True
    # Last resort: share the input state of the foreground thread for a moment.
    u.PeekMessageW(ctypes.create_string_buffer(64), None, 0, 0, PM_NOREMOVE)  # AttachThreadInput needs a queue
    fg = u.GetForegroundWindow()
    fg_tid = u.GetWindowThreadProcessId(fg, None) if fg else 0
    me = _k32().GetCurrentThreadId()
    attached = bool(fg_tid and fg_tid != me and u.AttachThreadInput(me, fg_tid, True))
    try:
        u.BringWindowToTop(hwnd)
        return bool(u.SetForegroundWindow(hwnd)) or u.GetForegroundWindow() == hwnd
    finally:
        if attached:
            u.AttachThreadInput(me, fg_tid, False)
