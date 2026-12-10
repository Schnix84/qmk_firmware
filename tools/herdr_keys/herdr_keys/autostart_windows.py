"""Windows: run the helper at logon (Task Scheduler) and restart it if it exits.

The task starts `pythonw -m herdr_keys run --log ...` (no console window) at
logon. A one-minute repetition with "ignore new instance" restarts it within a
minute after a crash; while it runs, the repetition does nothing.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from html import escape as _html_escape
from pathlib import Path

TASK = "herdr_keys"
LOG = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "herdr_keys" / "herdr_keys.log"
ROOT = Path(__file__).resolve().parent.parent
CREATE_NO_WINDOW = 0x08000000
RUNNING = 0x41301  # SCHED_S_TASK_RUNNING as LastTaskResult


def escape(text: str) -> str:
    return _html_escape(text, quote=False)  # &, < and >, as XML text needs


def pythonw(executable: str = sys.executable) -> str:
    exe = Path(executable)
    w = exe.with_name("pythonw.exe")
    return str(w if w.exists() else exe)


def current_user(environ=os.environ) -> str:
    user = environ.get("USERNAME", "")
    domain = environ.get("USERDOMAIN")
    return f"{domain}\\{user}" if domain else user


def task_xml(user: str, python: str, root: Path, log: Path, *, wsl: bool = False) -> str:
    args = f'-u -m herdr_keys run --log "{log}"'
    if wsl:
        args += " --wsl"
    return f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo>
    <Description>herdr_keys: Herdr agent status on the Keychron Q3 HE number row</Description>
  </RegistrationInfo>
  <Triggers>
    <LogonTrigger>
      <Enabled>true</Enabled>
      <UserId>{escape(user)}</UserId>
      <Repetition>
        <Interval>PT1M</Interval>
        <StopAtDurationEnd>false</StopAtDurationEnd>
      </Repetition>
    </LogonTrigger>
  </Triggers>
  <Principals>
    <Principal id="Author">
      <UserId>{escape(user)}</UserId>
      <LogonType>InteractiveToken</LogonType>
      <RunLevel>LeastPrivilege</RunLevel>
    </Principal>
  </Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <AllowHardTerminate>true</AllowHardTerminate>
    <StartWhenAvailable>false</StartWhenAvailable>
    <RunOnlyIfNetworkAvailable>false</RunOnlyIfNetworkAvailable>
    <IdleSettings>
      <StopOnIdleEnd>false</StopOnIdleEnd>
      <RestartOnIdle>false</RestartOnIdle>
    </IdleSettings>
    <AllowStartOnDemand>true</AllowStartOnDemand>
    <Enabled>true</Enabled>
    <Hidden>false</Hidden>
    <RunOnlyIfIdle>false</RunOnlyIfIdle>
    <ExecutionTimeLimit>PT0S</ExecutionTimeLimit>
    <Priority>5</Priority>
    <RestartOnFailure>
      <Interval>PT1M</Interval>
      <Count>999</Count>
    </RestartOnFailure>
  </Settings>
  <Actions Context="Author">
    <Exec>
      <Command>{escape(python)}</Command>
      <Arguments>{escape(args)}</Arguments>
      <WorkingDirectory>{escape(str(root))}</WorkingDirectory>
    </Exec>
  </Actions>
</Task>
"""


def _run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        list(args), capture_output=True, text=True, errors="replace", check=False, creationflags=CREATE_NO_WINDOW
    )


def _schtasks(*args: str) -> subprocess.CompletedProcess:
    return _run("schtasks", *args)


def installed() -> bool:
    return _schtasks("/Query", "/TN", TASK).returncode == 0


def install(log, *, wsl: bool = False) -> int:
    if installed():
        _schtasks("/End", "/TN", TASK)
    LOG.parent.mkdir(parents=True, exist_ok=True)
    xml = task_xml(current_user(), pythonw(), ROOT, LOG, wsl=wsl)
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "task.xml"
        path.write_text(xml, encoding="utf-16")  # schtasks /XML expects UTF-16
        res = _schtasks("/Create", "/TN", TASK, "/XML", str(path), "/F")
    if res.returncode != 0:
        log(f"schtasks /Create fehlgeschlagen: {(res.stderr or res.stdout).strip()}")
        return 1
    res = _schtasks("/Run", "/TN", TASK)
    if res.returncode != 0:
        log(f"Aufgabe angelegt, Start fehlgeschlagen: {(res.stderr or res.stdout).strip()}")
        return 1
    log(f"Autostart eingerichtet (Aufgabenplanung: {TASK}), Helper läuft, Log: {LOG}")
    return 0


def uninstall(log) -> int:
    if not installed():
        log("Autostart war nicht eingerichtet")
        return 0
    _schtasks("/End", "/TN", TASK)
    res = _schtasks("/Delete", "/TN", TASK, "/F")
    if res.returncode != 0:
        log(f"schtasks /Delete fehlgeschlagen: {(res.stderr or res.stdout).strip()}")
        return 1
    log("Autostart entfernt, Helper gestoppt")
    return 0


_STATUS_PS = (
    f"$t = Get-ScheduledTask -TaskName '{TASK}' -ErrorAction Stop; $i = $t | Get-ScheduledTaskInfo; "
    "'{0}|{1}' -f $t.State, $i.LastTaskResult"
)


def helper_pids(procs=None, cmdline=None) -> list[int]:
    from . import winapi

    procs = procs if procs is not None else winapi.processes()
    cmdline = cmdline or winapi.command_line
    pids = [
        pid
        for pid, (_, exe) in sorted(procs.items())
        if exe.lower() in ("python.exe", "pythonw.exe") and "-m herdr_keys run" in (cmdline(pid) or "")
    ]
    # A venv's pythonw.exe is a launcher that starts the real interpreter as its child: report that one.
    parents = {procs[pid][0] for pid in pids}
    return [pid for pid in pids if pid not in parents]


def status(log) -> int:
    res = _run("powershell.exe", "-NoProfile", "-NonInteractive", "-Command", _STATUS_PS)
    if res.returncode != 0:
        log("Autostart nicht eingerichtet")
        return 1
    state, _, result = res.stdout.strip().partition("|")
    pids = helper_pids()
    try:
        code = int(result)
    except ValueError:
        code = 0
    last = "" if code in (0, RUNNING) else f", letzter Exit-Code {code}"
    running = f", PID {', '.join(map(str, pids))}" if pids else ", Helper läuft nicht"
    log(f"Autostart eingerichtet: Aufgabe {state}{running}{last}, Log: {LOG}")
    return 0 if pids else 1
