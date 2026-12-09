/* Herdr agent mode: number row 1-0 shows up to ten agent states, Fn+digit
 * asks the host helper to jump to that agent's session, Fn+^ (key left of 1)
 * switches the mode on/off.
 *
 * The helper keeps sending status reports over Raw HID (USB cable mode only).
 * Without one for HK_TIMEOUT_MS the keyboard falls back to normal behaviour.
 * The on/off switch lives in the helper; the keyboard only reports Fn+^.
 *
 * Protocol (32-byte Raw HID reports, see tools/herdr_keys/herdr_keys/protocol.py):
 *
 *   Host -> keyboard (VIA "custom set value", answered by VIA's echo):
 *     [0] 0x07 id_custom_set_value
 *     [1] HK_CHANNEL
 *     [2] command: HK_CMD_STATUS or HK_CMD_OFF (helper exits)
 *     STATUS: [3] protocol version, [4] sequence number, [5..14] slot states,
 *             [17] flags (HK_FLAG_ENABLED, HK_FLAG_SOURCE)
 *     Reply:  same report, [15] = 1 if accepted, [16] = reason when not
 *
 *   Keyboard -> host (unsolicited, only while the helper is alive):
 *     [0] HK_EVENT_MAGIC0 [1] 'H' [2] 'K' [3] protocol version [4] event type
 *     HK_EVENT_JUMP:   [5] slot (0 = key "1" ... 9 = key "0"), [6] sequence
 *                      number of the status that was on display
 *     HK_EVENT_TOGGLE: Fn+^ pressed
 */

#pragma once

#include QMK_KEYBOARD_H

#define HK_PROTOCOL_VERSION 2
#define HK_CHANNEL 0x48 // 'H', outside VIA's core channels 0-5
#define HK_CMD_STATUS 0x01
#define HK_CMD_OFF 0x02
#define HK_EVENT_MAGIC0 0xE8 // not a VIA or Keychron command id
#define HK_EVENT_JUMP 0x01
#define HK_EVENT_TOGGLE 0x02

#define HK_FLAG_ENABLED 0x01 // on/off switch of the helper
#define HK_FLAG_SOURCE 0x02  // Herdr reachable, slots are valid

#define HK_SLOTS 10

#ifndef HK_TIMEOUT_MS
#    define HK_TIMEOUT_MS 3000
#endif

enum hk_slot_state {
    HK_EMPTY = 0,
    HK_IDLE,
    HK_WORKING,
    HK_BLOCKED,
    HK_DONE,
    HK_UNKNOWN,
    HK_STATE_COUNT,
};

enum hk_reject_reason {
    HK_OK = 0,
    HK_REJECT_VERSION   = 1,
    HK_REJECT_TRANSPORT = 2,
    HK_REJECT_COMMAND   = 3,
};

void herdr_keys_init(void);
void herdr_keys_task(void);
bool herdr_keys_is_active(void);

// Returns false when the key event was consumed (Fn+digit while active).
bool herdr_keys_process_record(uint16_t keycode, keyrecord_t *record, bool fn_active);

// Call before VIA touches the RGB matrix settings, so a temporary RGB-on state
// (used to show the slots while RGB is switched off) is never saved.
void herdr_keys_rgb_external_change(void);

// Draws the slot colours; call at the end of rgb_matrix_indicators_user().
void herdr_keys_indicators(uint8_t mode, bool fn_active);

// Handles our VIA custom channel. Returns false if the report is not ours.
bool herdr_keys_via_command(uint8_t *data, uint8_t length);
