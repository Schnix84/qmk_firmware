# herdr_keys

Herdr agent status on the number row of the Keychron Q3 HE ISO (`keychron/q3_he/iso_encoder:my_led_fn`).
Keys 1–9, 0 show up to ten agents; Fn+digit jumps to the agent shown on that key.
Digits without Fn keep typing digits.

The mode is on only while this helper runs: it sends a status report every 0.5 s,
and the firmware falls back to normal behaviour after 3 s without one
(helper killed, cable pulled, host asleep). Ctrl+C switches back immediately.
USB cable mode only; in Bluetooth / 2.4 GHz mode the firmware rejects the reports.

## Setup

```sh
cd tools/herdr_keys
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m herdr_keys selftest
.venv/bin/python -m herdr_keys devices   # needs: Raw-HID-Schnittstellen: 1
```

## Build and flash (macOS)

```sh
# build (same image as CI)
docker run --rm -v "$PWD":/qmk_firmware -w /qmk_firmware ghcr.io/qmk/qmk_cli sh -c \
  'git config --global --add safe.directory "*"; /opt/uv/tools/qmk/bin/python3 -m pip install -q -r requirements.txt; make keychron/q3_he/iso_encoder:my_led_fn'

# bootloader: reset button under the space bar while plugging in the cable
# (holding Esc also works but wipes the EEPROM: VIA changes, RGB mode, HE settings)
dfu-util -l                                   # must list 0483:df11
dfu-util -d 0483:df11 -a 0 -s 0x08000000:0x40000 -U backup_q3he.bin   # optional backup
dfu-util -d 0483:df11 -a 0 -s 0x08000000:leave -D .build/keychron_q3_he_iso_encoder_my_led_fn.bin
```

## Demo scenarios (no Herdr needed)

| Command | Shows |
|---|---|
| `demo static` | 1 working, 2 blocked, 3 done, 4 idle, 5 unknown, 6–0 empty |
| `demo cycle` | five agents moving through working → blocked → working → done → idle |
| `demo shift` | agent 3 ends, keyboard keeps the old view for 8 s: Fn+3 must log "veraltet" |

Run with `.venv/bin/python -m herdr_keys demo <name>`; `--dry-run` works without a keyboard,
`--activate-terminal` brings Terminal.app to the front on Fn+digit (macOS).

## Hardware test checklist

1. Without helper: keyboard behaves as before (digits, Fn layer, Fn+1–3 Bluetooth hosts, Caps/Fn indicators, RGB modes).
2. `demo static`: colours and animations on 1–5, 6–0 unchanged.
3. `demo cycle`: smooth cross-fades, slow blue pulse, red breathing, green fading to a dim glow.
4. In TextEdit with demo running: 1–0 type normally and without delay.
5. Fn+1…5: one log line each, nothing typed. Fn+6…0: "Slot frei, ignoriert". Hold Fn: slot colours get brighter.
6. `demo shift`: Fn+3 in phase B → "veraltet, kein Sprung"; phase C → jump to Demo 4.
7. Ctrl+C, `kill -9 <pid>`, cable pulled: after at most 3 s normal lighting and normal Fn+digit again.
8. Repeat 2 and 7 in ALL_WHITE and in an animated RGB effect; check Fn and Caps Lock indicators.

Known limitation: with RGB switched off (RGB_TOG) the slots are not shown, because the
Keychron driver shuts the LEDs down; Fn+digit still works then.

## Protocol

32-byte Raw HID reports, documented in
`keyboards/keychron/q3_he/iso_encoder/keymaps/my_led_fn/herdr_keys.h` and `herdr_keys/protocol.py`.
