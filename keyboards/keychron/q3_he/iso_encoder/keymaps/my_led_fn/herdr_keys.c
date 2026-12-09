/* Herdr agent mode, see herdr_keys.h for the protocol. */

#include "herdr_keys.h"

#include <string.h>
#include "raw_hid.h"
#include "usb_descriptor.h"
#include "via.h"
#include "rgb_matrix.h"
#include <lib/lib8tion/lib8tion.h>
#ifdef LK_WIRELESS_ENABLE
#    include "transport.h"
#endif

// Animation tuning
#define HK_FADE_MS 400            // cross-fade between two states
#define HK_WORKING_PERIOD_MS 3000 // slow Telekom magenta pulse
#define HK_BLOCKED_PERIOD_MS 1400 // clearly visible red breathing
#define HK_DONE_DECAY_MS 10000    // green dims down to a steady glow
#define HK_FN_BOOST 70            // brighten slot colours while Fn is held

// One-off effects on keys 1-0
#define HK_WAVE_STEP_MS 90   // delay from one key to the next
#define HK_WAVE_PULSE_MS 520 // glow of a single key
#define HK_WAVE_MS (9 * HK_WAVE_STEP_MS + HK_WAVE_PULSE_MS)
#define HK_BLINK_COUNT 3
#define HK_BLINK_PERIOD_MS 320
#define HK_BLINK_MS (HK_BLINK_COUNT * HK_BLINK_PERIOD_MS)

#define HK_HUE_MAGENTA 233     // Telekom magenta, RAL 4010 (about 329 deg)
#define HK_HUE_MAGENTA_LOW 218 // pulse low point, a bit bluer
#define HK_HUE_RED 0
#define HK_HUE_GREEN 85
#define HK_HUE_AMBER 28

// RGB switched off: the slots are shown by turning RGB on in RAM only, with an
// all-black base. Waiting a moment lets a pending EEPROM write of the user's
// own change land first; VIA changes pause this for a while.
#define HK_RGB_SETTLE_MS 100
#define HK_RGB_VIA_PAUSE_MS 30000

#define HK_TOGGLE_COL 0 // key "^", left of "1"

enum hk_effect { HK_FX_NONE, HK_FX_WAVE_ON, HK_FX_WAVE_OFF, HK_FX_NO_HELPER };

static bool     hk_alive; // helper sends status reports
static uint8_t  hk_flags;
static bool     hk_showing; // alive, switched on and Herdr reachable
static uint32_t hk_last_rx;
static uint32_t hk_hidden_at;
static uint8_t  hk_seq;
static uint8_t  hk_state[HK_SLOTS];
static uint32_t hk_since[HK_SLOTS];
static RGB      hk_from[HK_SLOTS]; // colour shown when the current state began
static RGB      hk_last[HK_SLOTS]; // colour drawn in the last frame
static uint8_t  hk_led[HK_SLOTS];
static uint16_t hk_swallow; // keys (bit = column) whose release must not reach the host

static uint8_t  hk_fx;
static uint32_t hk_fx_start;

static bool     hk_rgb_forced;
static bool     hk_rgb_off_seen;
static uint32_t hk_rgb_off_since;
static uint8_t  hk_rgb_saved_mode;
static uint8_t  hk_rgb_saved_val;
static bool     hk_rgb_via_pause;
static uint32_t hk_rgb_via_at;

static bool hk_transport_ok(void) {
#ifdef LK_WIRELESS_ENABLE
    return get_transport() == TRANSPORT_USB;
#else
    return true;
#endif
}

void herdr_keys_init(void) {
    // Number row: matrix row 1, columns 1..10 are the keys "1" .. "0".
    for (uint8_t i = 0; i < HK_SLOTS; i++) {
        hk_led[i]   = g_led_config.matrix_co[1][1 + i];
        hk_state[i] = HK_EMPTY;
        hk_since[i] = 0;
        hk_from[i]  = (RGB){.r = 0, .g = 0, .b = 0};
        hk_last[i]  = hk_from[i];
    }
    hk_alive   = false;
    hk_showing = false;
    hk_swallow = 0;
    hk_fx      = HK_FX_NONE;
}

bool herdr_keys_is_active(void) {
    return hk_showing;
}

static void hk_set_state(uint8_t slot, uint8_t state, uint32_t now) {
    if (hk_state[slot] == state) return;
    hk_from[slot]  = hk_last[slot];
    hk_since[slot] = now;
    hk_state[slot] = state;
}

static void hk_hide(uint32_t now) {
    if (hk_showing) hk_hidden_at = now;
    hk_showing = false;
    for (uint8_t i = 0; i < HK_SLOTS; i++) {
        hk_set_state(i, HK_EMPTY, now);
    }
}

static void hk_lost(void) {
    hk_alive = false;
    hk_flags = 0;
    hk_hide(timer_read32());
}

static void hk_start_fx(uint8_t fx) {
    hk_fx       = fx;
    hk_fx_start = timer_read32();
}

static bool hk_fx_running(void) {
    if (hk_fx == HK_FX_NONE) return false;
    uint32_t len = hk_fx == HK_FX_NO_HELPER ? HK_BLINK_MS : HK_WAVE_MS;
    if (timer_elapsed32(hk_fx_start) >= len) hk_fx = HK_FX_NONE;
    return hk_fx != HK_FX_NONE;
}

// ---------------------------------------------------------------------------
// Showing LEDs while RGB is switched off

static void hk_rgb_release(void) {
    if (!hk_rgb_forced) return;
    hk_rgb_forced = false;
    if (!rgb_matrix_is_enabled()) return; // already reloaded from EEPROM as off
    rgb_matrix_mode_noeeprom(hk_rgb_saved_mode);
    rgb_matrix_config.hsv.v = hk_rgb_saved_val; // enable_noeeprom may have raised it
    rgb_matrix_disable_noeeprom();
}

static void hk_rgb_task(void) {
    if (hk_rgb_via_pause && timer_elapsed32(hk_rgb_via_at) > HK_RGB_VIA_PAUSE_MS) hk_rgb_via_pause = false;

    const bool fading_out = hk_rgb_forced && timer_elapsed32(hk_hidden_at) < HK_FADE_MS;
    if (hk_rgb_via_pause || !(hk_showing || fading_out || hk_fx_running())) {
        hk_rgb_release();
        hk_rgb_off_seen = false;
        return;
    }
    if (rgb_matrix_is_enabled()) {
        hk_rgb_off_seen = false;
        return;
    }
    // RGB is off: really switched off, or reloaded from EEPROM while forced.
    if (!hk_rgb_forced) {
        if (!hk_rgb_off_seen) {
            hk_rgb_off_seen  = true;
            hk_rgb_off_since = timer_read32();
            return;
        }
        if (timer_elapsed32(hk_rgb_off_since) < HK_RGB_SETTLE_MS) return;
        hk_rgb_saved_mode = rgb_matrix_get_mode();
        hk_rgb_saved_val  = rgb_matrix_config.hsv.v;
    }
    rgb_matrix_enable_noeeprom();
    rgb_matrix_mode_noeeprom(RGB_MATRIX_CUSTOM_ALL_BLACK);
    hk_rgb_forced = true;
}

void herdr_keys_rgb_external_change(void) {
    hk_rgb_release();
    hk_rgb_off_seen  = false;
    hk_rgb_via_pause = true;
    hk_rgb_via_at    = timer_read32();
}

void herdr_keys_task(void) {
    if (hk_alive && (timer_elapsed32(hk_last_rx) > HK_TIMEOUT_MS || !hk_transport_ok())) {
        hk_lost();
    }
    hk_rgb_task();
}

// ---------------------------------------------------------------------------
// Host -> keyboard

static void hk_receive_status(const uint8_t *data, uint32_t now) {
    const uint8_t flags = data[17];
    const bool    on    = flags & HK_FLAG_ENABLED;

    // Wave only for a switch while the helper was already talking to us.
    if (hk_alive && on != (bool)(hk_flags & HK_FLAG_ENABLED)) {
        hk_start_fx(on ? HK_FX_WAVE_ON : HK_FX_WAVE_OFF);
    }

    hk_alive   = true;
    hk_flags   = flags;
    hk_last_rx = now;
    hk_seq     = data[4];

    if (on && (flags & HK_FLAG_SOURCE)) {
        hk_showing = true;
        for (uint8_t i = 0; i < HK_SLOTS; i++) {
            uint8_t state = data[5 + i];
            hk_set_state(i, state < HK_STATE_COUNT ? state : HK_EMPTY, now);
        }
    } else {
        hk_hide(now);
    }
}

bool herdr_keys_via_command(uint8_t *data, uint8_t length) {
    if (length < 18 || data[0] != id_custom_set_value || data[1] != HK_CHANNEL) return false;

    const uint8_t command = data[2];
    switch (command) {
        case HK_CMD_STATUS:
            if (data[3] != HK_PROTOCOL_VERSION) {
                data[15] = 0;
                data[16] = HK_REJECT_VERSION;
                return true;
            }
            if (!hk_transport_ok()) {
                if (hk_alive) hk_lost();
                data[15] = 0;
                data[16] = HK_REJECT_TRANSPORT;
                return true;
            }
            hk_receive_status(data, timer_read32());
            break;
        case HK_CMD_OFF:
            if (hk_alive) hk_lost();
            break;
        default:
            data[15] = 0;
            data[16] = HK_REJECT_COMMAND;
            return true;
    }
    data[15] = 1;
    data[16] = HK_OK;
    return true;
}

// ---------------------------------------------------------------------------
// Keyboard -> host

static void hk_send_event(uint8_t type, uint8_t slot) {
    uint8_t buf[RAW_EPSIZE];
    memset(buf, 0, sizeof(buf));
    buf[0] = HK_EVENT_MAGIC0;
    buf[1] = 'H';
    buf[2] = 'K';
    buf[3] = HK_PROTOCOL_VERSION;
    buf[4] = type;
    buf[5] = slot;
    buf[6] = hk_seq;
    raw_hid_send(buf, sizeof(buf));
}

bool herdr_keys_process_record(uint16_t keycode, keyrecord_t *record, bool fn_active) {
    // RGB keys (incl. the encoder in the Fn layer) must act on the user's real
    // RGB state, never on the temporary one.
    if (hk_rgb_forced && IS_RGB_KEYCODE(keycode)) {
        hk_rgb_release();
        hk_rgb_off_seen = false;
        return true;
    }

    if (!IS_KEYEVENT(record->event)) return true;

    const keypos_t key = record->event.key;
    if (key.row != 1 || key.col > HK_SLOTS) return true;

    const uint16_t bit = 1u << key.col;

    if (!record->event.pressed) {
        if (hk_swallow & bit) {
            hk_swallow &= ~bit;
            return false;
        }
        return true;
    }

    if (!fn_active || !hk_transport_ok()) return true;

    if (key.col == HK_TOGGLE_COL) {
        // Fn+^ is the on/off switch; the switch state itself lives in the helper.
        if (hk_alive) {
            hk_send_event(HK_EVENT_TOGGLE, 0);
        } else {
            hk_start_fx(HK_FX_NO_HELPER);
        }
        hk_swallow |= bit;
        return false;
    }

    if (!hk_showing) return true;
    // One event per physical press; the digit itself never reaches the host.
    hk_swallow |= bit;
    hk_send_event(HK_EVENT_JUMP, key.col - 1);
    return false;
}

// ---------------------------------------------------------------------------
// LEDs

static RGB hk_hsv(uint8_t h, uint8_t s, uint8_t v) {
    HSV hsv = {.h = h, .s = s, .v = v};
    return hsv_to_rgb(hsv);
}

static uint8_t hk_wave(uint32_t now, uint32_t period) {
    uint8_t phase = (uint8_t)(((now % period) * 256) / period);
    return cubicwave8(phase);
}

static bool hk_state_color(uint8_t state, uint32_t now, uint32_t in_state, bool boost, RGB *out) {
    uint8_t h = 0, s = 255, v = 0;

    switch (state) {
        case HK_WORKING: {
            uint8_t w = hk_wave(now, HK_WORKING_PERIOD_MS);
            h         = HK_HUE_MAGENTA_LOW + scale8(HK_HUE_MAGENTA - HK_HUE_MAGENTA_LOW, w);
            v         = 140 + scale8(115, w);
            break;
        }
        case HK_BLOCKED: {
            uint8_t w = hk_wave(now, HK_BLOCKED_PERIOD_MS);
            h         = HK_HUE_RED;
            v         = 30 + scale8(225, w);
            break;
        }
        case HK_DONE: {
            uint32_t d = in_state > HK_DONE_DECAY_MS ? HK_DONE_DECAY_MS : in_state;
            uint8_t  k = ease8InOutCubic((uint8_t)((d * 255) / HK_DONE_DECAY_MS));
            h          = HK_HUE_GREEN;
            v          = 255 - scale8(191, k);
            break;
        }
        case HK_IDLE:
            s = 0; // dim white
            v = 70;
            break;
        case HK_UNKNOWN:
            h = HK_HUE_AMBER;
            v = 150;
            break;
        default:
            return false;
    }

    if (boost) v = qadd8(v, HK_FN_BOOST);
    *out = hk_hsv(h, s, v);
    return true;
}

// Colour an empty slot falls back to. Only known for the static custom modes;
// animated effects repaint the key themselves every frame.
static bool hk_base_color(uint8_t mode, RGB *out) {
    switch (mode) {
        case RGB_MATRIX_CUSTOM_ALL_WHITE:
            *out = (RGB){.r = rgb_matrix_config.hsv.v, .g = rgb_matrix_config.hsv.v, .b = rgb_matrix_config.hsv.v};
            return true;
        case RGB_MATRIX_CUSTOM_ALL_BLACK:
            *out = (RGB){.r = 0, .g = 0, .b = 0};
            return true;
        default:
            return false;
    }
}

static RGB hk_blend(RGB a, RGB b, uint8_t t) {
    return (RGB){.r = lerp8by8(a.r, b.r, t), .g = lerp8by8(a.g, b.g, t), .b = lerp8by8(a.b, b.b, t)};
}

static void hk_draw(uint8_t slot, RGB c) {
    rgb_matrix_set_color(hk_led[slot], c.r, c.g, c.b);
    hk_last[slot] = c;
}

// Strength (0-255) and colour of the running one-off effect on a key.
static uint8_t hk_fx_strength(uint8_t slot, RGB *color) {
    if (!hk_fx_running()) return 0;
    const uint32_t t = timer_elapsed32(hk_fx_start);

    if (hk_fx == HK_FX_NO_HELPER) {
        *color = hk_hsv(HK_HUE_RED, 255, 255);
        return cubicwave8((uint8_t)(((t % HK_BLINK_PERIOD_MS) * 256) / HK_BLINK_PERIOD_MS));
    }

    // Wave: on runs 1 -> 0 in magenta, off runs 0 -> 1 in amber.
    const uint8_t  order = hk_fx == HK_FX_WAVE_ON ? slot : (HK_SLOTS - 1 - slot);
    const uint32_t begin = order * HK_WAVE_STEP_MS;
    if (t < begin || t >= begin + HK_WAVE_PULSE_MS) return 0;
    *color = hk_hsv(hk_fx == HK_FX_WAVE_ON ? HK_HUE_MAGENTA : HK_HUE_AMBER, 255, 255);
    return cubicwave8((uint8_t)(((t - begin) * 256) / HK_WAVE_PULSE_MS));
}

void herdr_keys_indicators(uint8_t mode, bool fn_active) {
    const uint32_t now   = timer_read32();
    const bool     boost = hk_showing && fn_active;

    for (uint8_t i = 0; i < HK_SLOTS; i++) {
        if (hk_led[i] == NO_LED) continue;

        const uint32_t in_state = timer_elapsed32(hk_since[i]);
        RGB            target;
        bool           have = hk_state_color(hk_state[i], now, in_state, boost, &target);
        if (!have) have = hk_base_color(mode, &target);

        bool drawn = true;
        if (in_state < HK_FADE_MS) {
            if (!have) target = (RGB){.r = 0, .g = 0, .b = 0};
            uint8_t t = ease8InOutCubic((uint8_t)((in_state * 255) / HK_FADE_MS));
            hk_draw(i, hk_blend(hk_from[i], target, t));
        } else if (have) {
            hk_draw(i, target);
        } else {
            // Empty slot on an animated effect: the effect owns the key.
            hk_last[i] = (RGB){.r = 0, .g = 0, .b = 0};
            drawn      = false;
        }

        // One-off effect on top; not stored in hk_last so slot fades stay intact.
        RGB     fx_color;
        uint8_t k = hk_fx_strength(i, &fx_color);
        if (k) {
            RGB below = drawn ? hk_last[i] : (RGB){.r = 0, .g = 0, .b = 0};
            RGB c     = hk_blend(below, fx_color, k);
            rgb_matrix_set_color(hk_led[i], c.r, c.g, c.b);
        }
    }
}
