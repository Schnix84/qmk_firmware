"""herdr_keys: Herdr agent status on the Keychron Q3 HE number row.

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
from .protocol import encode_off
from .runner import Runner
from .slots import Agent


def log(msg: str) -> None:
    print(time.strftime("%H:%M:%S"), msg, flush=True)


def make_demo_focus(activate_terminal: bool):
    def focus(agent: Agent) -> None:
        log(f"  (Demo) würde Pane {agent.id} in Herdr fokussieren")
        if activate_terminal:
            if sys.platform != "darwin":
                log("  --activate-terminal ist bisher nur für macOS umgesetzt")
                return
            # Non-blocking, so the HID loop never waits for AppleScript.
            subprocess.Popen(
                ["osascript", "-e", 'tell application "Terminal" to activate'],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            log("  Terminal.app nach vorn geholt")

    return focus


def cmd_demo(args) -> int:
    source = SCENARIOS[args.scenario]()
    device = DryRunDevice(log) if args.dry_run else HidDevice()
    runner = Runner(device, source, make_demo_focus(args.activate_terminal), log)
    log(f"Demo '{args.scenario}' läuft, beenden mit Ctrl+C")
    runner.run()
    return 0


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

    demo = sub.add_parser("demo", help="Testdaten statt Herdr anzeigen")
    demo.add_argument("scenario", choices=sorted(SCENARIOS))
    demo.add_argument("--dry-run", action="store_true", help="ohne Tastatur, Pakete nur ausgeben")
    demo.add_argument("--activate-terminal", action="store_true", help="bei Fn+Ziffer Terminal.app nach vorn holen (macOS)")
    demo.set_defaults(func=cmd_demo)

    sub.add_parser("off", help="Agentenmodus sofort beenden").set_defaults(func=cmd_off)
    sub.add_parser("devices", help="Keychron-HID-Schnittstellen auflisten").set_defaults(func=cmd_devices)
    sub.add_parser("selftest", help="Protokoll- und Logiktests").set_defaults(func=cmd_selftest)

    args = parser.parse_args(argv)
    # SIGTERM (kill) should also switch the keyboard back before exiting.
    signal.signal(signal.SIGTERM, lambda *_: (_ for _ in ()).throw(KeyboardInterrupt()))
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
