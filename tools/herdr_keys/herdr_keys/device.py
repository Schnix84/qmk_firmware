"""Access to the keyboard's Raw HID interface via hidapi."""

from __future__ import annotations

from .protocol import PRODUCT_ID, RAW_USAGE, RAW_USAGE_PAGE, REPORT_SIZE, VENDOR_ID


class DeviceNotFound(Exception):
    pass


def find_raw_hid() -> list[dict]:
    import hid  # imported lazily so --dry-run and the self-test work without hidapi

    return [
        d
        for d in hid.enumerate(VENDOR_ID, PRODUCT_ID)
        if d.get("usage_page") == RAW_USAGE_PAGE and d.get("usage") == RAW_USAGE
    ]


class HidDevice:
    def __init__(self) -> None:
        self._dev = None

    def open(self) -> None:
        import hid

        matches = find_raw_hid()
        if not matches:
            raise DeviceNotFound("Q3 HE Raw-HID-Schnittstelle (3434:0B31, FF60/61) nicht gefunden")
        dev = hid.device()
        dev.open_path(matches[0]["path"])
        self._dev = dev

    def close(self) -> None:
        if self._dev is not None:
            try:
                self._dev.close()
            finally:
                self._dev = None

    @property
    def is_open(self) -> bool:
        return self._dev is not None

    def write(self, report: bytes) -> None:
        if len(report) != REPORT_SIZE:
            raise ValueError("report must be 32 bytes")
        # QMK's Raw HID uses no report IDs; hidapi expects a leading 0x00 then.
        written = self._dev.write(b"\x00" + report)
        if written < 0:
            raise OSError("HID write failed")

    def read(self, timeout_ms: int) -> bytes | None:
        data = self._dev.read(REPORT_SIZE + 1, timeout_ms)
        if not data:
            return None
        data = bytes(data)
        if len(data) == REPORT_SIZE + 1:  # some backends keep the report ID
            data = data[1:]
        return data


class DryRunDevice:
    """Prints reports instead of talking to the keyboard."""

    def __init__(self, log) -> None:
        self._log = log
        self.is_open = False

    def open(self) -> None:
        self.is_open = True

    def close(self) -> None:
        self.is_open = False

    def write(self, report: bytes) -> None:
        self._log("TX " + report[:16].hex(" "))

    def read(self, timeout_ms: int) -> bytes | None:
        import time

        time.sleep(timeout_ms / 1000)
        return None
