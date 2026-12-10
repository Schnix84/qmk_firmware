"""herdr_keys: Herdr agent status on the Keychron Q3 HE number row.

    python -m herdr_keys run [--wsl] [--no-window] [--log FILE]
    python -m herdr_keys autostart install|uninstall|status   (Windows: install [--wsl])
    python -m herdr_keys demo static|cycle|shift [--dry-run] [--activate-terminal]
    python -m herdr_keys off
    python -m herdr_keys devices
    python -m herdr_keys selftest
"""

from __future__ import annotations

import argparse
import signal
import subprocess
import sys
import time
import unittest
from pathlib import Path

from .demo import SCENARIOS
from .device import DryRunDevice, HidDevice, find_raw_hid
from .herdr import HerdrError, HerdrSource, focus_agent
from .protocol import encode_off
from .runner import Runner
from .slots import Agent


LOG_MAX_BYTES = 1_000_000


def log(msg: str) -> None:
    print(time.strftime("%H:%M:%S"), msg, flush=True)


def open_log(path: Path, max_bytes: int = LOG_MAX_BYTES):
    """Append to `path`; a file over max_bytes moves to `<name>.1` first (one generation)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        if path.stat().st_size > max_bytes:
            path.replace(path.with_name(path.name + ".1"))
    except OSError:
        pass
    return path.open("a", encoding="utf-8", errors="replace", buffering=1)


def make_demo_focus(activate_terminal: bool):
    def focus(agent: Agent) -> None:
        log(f"  (Demo) würde Pane {agent.id} in Herdr fokussieren")
        if activate_terminal:
            if sys.platform == "win32":
                from .window_windows import WindowError, activate_any_terminal

                try:
                    log(f"  nach vorn geholt: {activate_any_terminal()}")
                except (WindowError, OSError) as exc:
                    log(f"  Fenster nicht nach vorn geholt: {exc}")
                return
            if sys.platform != "darwin":
                log("  --activate-terminal gibt es nur für macOS und Windows")
                return
            # Non-blocking, so the HID loop never waits for AppleScript.
            subprocess.Popen(
                ["osascript", "-e", 'tell application "Terminal" to activate'],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            log("  Terminal.app nach vorn geholt")

    return focus


def make_window_activator():
    if sys.platform == "darwin":
        from .window_macos import WindowActivator
    elif sys.platform == "win32":
        from .window_windows import WindowActivator
    else:
        return None
    return WindowActivator(log)


def make_herdr_focus(window: bool):
    activator = make_window_activator() if window else None

    def focus(agent: Agent) -> None:
        try:
            focus_agent(agent, None)
        except HerdrError as exc:
            log(f"  kein Sprung: {exc}")
            return
        log("  Pane in Herdr fokussiert")
        if activator is not None:
            activator.request()  # background; rapid presses collapse into one
        elif window:
            log("  Fenster nach vorn holen gibt es nur für macOS und Windows")

    return focus


def cmd_run(args) -> int:
    from .settings import FileSwitch

    if args.log:
        # Autostart on Windows: pythonw has no console, so everything goes to the file.
        sys.stdout = sys.stderr = open_log(Path(args.log))

    switch = FileSwitch()
    if args.wsl:
        from .window_windows import make_mixed_focus
        from .wsl import MixedSource

        source, focus = MixedSource(), make_mixed_focus(log, not args.no_window)
    else:
        source, focus = HerdrSource(), make_herdr_focus(not args.no_window)
    runner = Runner(HidDevice(), source, focus, log, switch=switch)
    log("Helper läuft, Agentenmodus " + ("an" if switch.enabled else "aus") + " (Fn+^ schaltet um)")
    runner.run()
    return 0


def cmd_demo(args) -> int:
    source = SCENARIOS[args.scenario]()
    device = DryRunDevice(log) if args.dry_run else HidDevice()
    runner = Runner(device, source, make_demo_focus(args.activate_terminal), log)
    log(f"Demo '{args.scenario}' läuft, beenden mit Ctrl+C")
    runner.run()
    return 0


def cmd_autostart(args) -> int:
    if sys.platform == "win32":
        from . import autostart_windows as autostart

        if args.action == "install":
            return autostart.install(log, wsl=args.wsl)
    else:
        from . import autostart

    return {"install": autostart.install, "uninstall": autostart.uninstall, "status": autostart.status}[args.action](log)


def cmd_off(_args) -> int:
    dev = HidDevice()
    dev.open()
    try:
        dev.write(encode_off())
    finally:
        dev.close()
    log("Agentenmodus aus")
    return 0


def cmd_devices(_args) -> int:
    import hid

    for d in hid.enumerate(0x3434, 0):
        print(
            f"{d['vendor_id']:04x}:{d['product_id']:04x} usage_page={d.get('usage_page', 0):04x} "
            f"usage={d.get('usage', 0):02x} iface={d.get('interface_number')} {d.get('product_string')}"
        )
    print(f"Passende Raw-HID-Schnittstellen: {len(find_raw_hid())}")
    return 0


def cmd_selftest(_args) -> int:
    tests = Path(__file__).resolve().parent.parent / "tests"
    suite = unittest.defaultTestLoader.discover(str(tests), top_level_dir=str(tests.parent))
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if result.wasSuccessful() else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="herdr_keys", description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="Herdr-Agenten auf der Tastatur anzeigen")
    run.add_argument("--wsl", action="store_true", help="unter Windows auch die WSL-Standarddistribution abfragen")
    run.add_argument("--no-window", action="store_true", help="nur die Pane fokussieren, kein Fenster nach vorn holen")
    run.add_argument("--log", metavar="FILE", help="Ausgabe an FILE anhängen (rotiert ab 1 MB)")
    run.set_defaults(func=cmd_run)

    auto = sub.add_parser("autostart", help="Helper beim Login starten (macOS LaunchAgent, Windows Aufgabenplanung)")
    auto.add_argument("action", choices=["install", "uninstall", "status"])
    auto.add_argument("--wsl", action="store_true", help="unter Windows den Autostart mit WSL-Modus einrichten")
    auto.set_defaults(func=cmd_autostart)

    demo = sub.add_parser("demo", help="Testdaten statt Herdr anzeigen")
    demo.add_argument("scenario", choices=sorted(SCENARIOS))
    demo.add_argument("--dry-run", action="store_true", help="ohne Tastatur, Pakete nur ausgeben")
    demo.add_argument(
        "--activate-terminal", action="store_true", help="bei Fn+Ziffer das Terminal nach vorn holen (Terminal.app / Windows Terminal)"
    )
    demo.set_defaults(func=cmd_demo)

    sub.add_parser("off", help="Agentenmodus sofort beenden").set_defaults(func=cmd_off)
    sub.add_parser("devices", help="Keychron-HID-Schnittstellen auflisten").set_defaults(func=cmd_devices)
    sub.add_parser("selftest", help="Protokoll- und Logiktests").set_defaults(func=cmd_selftest)

    args = parser.parse_args(argv)
    if getattr(args, "wsl", False):
        if sys.platform != "win32":
            parser.error("--wsl gibt es nur unter Windows")
        if args.command == "autostart" and args.action != "install":
            parser.error("--wsl ist beim Autostart nur mit install möglich")
    if sys.stdout is not None and hasattr(sys.stdout, "reconfigure"):
        # A redirected Windows console uses the ANSI code page; never crash on a label.
        sys.stdout.reconfigure(errors="replace")
    # SIGTERM (kill) should also switch the keyboard back before exiting.
    signal.signal(signal.SIGTERM, lambda *_: (_ for _ in ()).throw(KeyboardInterrupt()))
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
