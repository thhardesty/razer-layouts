#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Trent Hardesty
# SPDX-License-Identifier: GPL-3.0-or-later

"""Per-key lighting layouts for Razer keyboards with a 6x16 LED matrix.

    razer-layouts --list
    razer-layouts --set aurora [--brightness 80]
    razer-layouts --animate aurora       # smooth diagonal sweep, Ctrl-C to stop
    razer-layouts --calibrate            # paints each matrix row a distinct colour
    razer-layouts --off

Layouts are matrix-based on purpose: OpenRazer exposes a 6x16 framebuffer and
there is no published row/col -> physical-key map for this model, so anything
built out of gradients/zones lands correctly, while key-specific art (WASD etc.)
needs the --calibrate pass first.
"""
import argparse
import colorsys
import json
import math
import os
import random
import signal
import sys
import time

ROWS, COLS = 6, 16

RAZER_GREEN = (0x00, 0xFF, 0x00)   # classic Razer neon (Polychromatic primary green)
SOFT_GREEN = (0x44, 0xD6, 0x2C)    # softer green, kept for the texture layouts


# ---------------------------------------------------------------- plumbing
def session_env():
    """Recover the session bus when launched from a bare shell."""
    if os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
        return
    try:
        import subprocess
        pid = subprocess.check_output(["pgrep", "-u", str(os.getuid()), "-x", "plasmashell"],
                                     text=True).split()[0]
        with open(f"/proc/{pid}/environ", "rb") as fh:
            for entry in fh.read().split(b"\0"):
                if entry.startswith(b"DBUS_SESSION_BUS_ADDRESS="):
                    os.environ["DBUS_SESSION_BUS_ADDRESS"] = entry.split(b"=", 1)[1].decode()
    except Exception:
        pass


def devices():
    session_env()
    from openrazer.client import DeviceManager
    dm = DeviceManager()
    dm.sync_effects = False
    if not dm.devices:
        sys.exit("No Razer devices found -- is openrazer-daemon running?")
    return dm.devices


def device():
    """The matrix keyboard, falling back to whatever else is attached."""
    found = devices()
    for d in found:
        if getattr(d, "type", "") == "keyboard":
            return d
    return found[0]


def mouse_device():
    """First Razer mouse the daemon knows about, or None."""
    try:
        for d in devices():
            if getattr(d, "type", "") == "mouse":
                return d
    except SystemExit:
        pass
    return None


def dominant_colour(fn, t=0.0, rows=ROWS, cols=COLS, vivid=True):
    """The colour a layout 'reads as' -- modal hue, weighted by vividness.

    A plain average of a layout turns muddy (green + magenta -> grey), so the
    pixels are bucketed by hue and the heaviest bucket wins, weighted towards
    saturated and bright cells. Achromatic pixels still count a little, so a
    white-on-black layout yields white rather than nothing.

    ``vivid`` lifts the result's saturation and value floor: a mouse logo is a
    tiny, single-hue light, and the honest average of a mostly-dark layout reads
    as mud at that size (rain -> #164477). Hue is preserved, so it still matches.
    """
    bins = {}
    for r in range(rows):
        for c in range(cols):
            rr, gg, bb = (max(0, min(255, int(v))) for v in fn(r, c, t))
            if rr + gg + bb < 24:
                continue
            h, s, v = colorsys.rgb_to_hsv(rr / 255.0, gg / 255.0, bb / 255.0)
            weight = (s ** 1.5) * (v ** 2) + 0.02
            bins.setdefault(int(h * 24) % 24, []).append(((rr, gg, bb), weight))
    if not bins:
        return (0, 0, 0)
    best = max(bins.values(), key=lambda items: sum(w for _, w in items))
    total = sum(w for _, w in best) or 1.0
    r = sum(px[0] * w for px, w in best) / total
    g = sum(px[1] * w for px, w in best) / total
    b = sum(px[2] * w for px, w in best) / total
    if vivid:
        h, s, v = colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)
        r, g, b = (x * 255 for x in colorsys.hsv_to_rgb(h, max(s, 0.80), max(v, 0.85)))
    return tuple(max(0, min(255, int(round(x)))) for x in (r, g, b))


def paint_mouse(colour, brightness=None):
    """Set a mouse to one static colour. Returns the device, or None if absent."""
    m = mouse_device()
    if m is None:
        return None
    if brightness is not None:
        m.brightness = float(max(0.0, min(100.0, brightness)))
    m.fx.static(*colour)
    return m


def scale(rgb, factor):
    return tuple(max(0, min(255, int(c * factor))) for c in rgb)


def hsv(h, s=1.0, v=1.0):
    r, g, b = colorsys.hsv_to_rgb(h % 1.0, s, v)
    return (int(r * 255), int(g * 255), int(b * 255))


def paint(dev, frame):
    m = dev.fx.advanced.matrix
    for r in range(ROWS):
        for c in range(COLS):
            m[r, c] = frame(r, c)
    dev.fx.advanced.draw()


# ---------------------------------------------------------------- key map
# Extracted from Polychromatic's Blade 16 (2023) devicemap by `razer-keymap`;
# that graphic shares the Blade 14 (2023) physical layout. Column 0 has no key.
KEYMAP_FILE = os.path.expanduser("~/.config/razer-layouts/keymap.json")


def _load_keymap():
    try:
        with open(KEYMAP_FILE) as fh:
            blob = json.load(fh)
    except (OSError, ValueError):
        return {}
    return {(k["row"], k["col"]): k["label"] for k in blob.get("keys", [])}


KEYMAP = _load_keymap() or {
    # minimal fallback if the keymap file is missing
    (0, 1): "esc", (2, 3): "W", (3, 2): "A", (3, 3): "S", (3, 4): "D",
    (3, 5): "F", (3, 7): "J", (3, 8): "K", (3, 9): "L", (3, 10): ";",
    (4, 1): "shift", (5, 1): "ctrl", (5, 4): "alt",
}


def cells(label):
    """Every cell carrying this label (shift/ctrl/alt/fn appear twice)."""
    return [pos for pos, lab in sorted(KEYMAP.items()) if lab == label]


def keys(*labels):
    out = set()
    for lab in labels:
        out.update(cells(lab))
    return out


# The spacebar is not an LED group in the devicemap at all -- it is the gap
# between the two alt keys. Cols 12-15 of the bottom row are the arrow cluster
# and col 3 is the Windows/Razer key; both are drawn but carry no text.
_ALT = sorted(cells("alt"))
SPACE = ({(5, c) for c in range(_ALT[0][1] + 1, _ALT[1][1])}
         if len(_ALT) == 2 else {(5, 6), (5, 7), (5, 8)})
WIN = {(5, 3)}
ARROWS = {(5, c) for c in (12, 13, 14, 15)}
WASD = keys("W", "A", "S", "D")
HOME = keys("A", "S", "D", "F", "J", "K", "L", ";")
INDEX = keys("F", "J")               # touch-typing bumps
LEFT_MODS = {cells("shift")[0], cells("ctrl")[0], cells("alt")[0]}
ESC = keys("esc")


# ---------------------------------------------------------------- layouts
def lay_razer_green(r, c, t=0.0):
    return RAZER_GREEN


def lay_aurora(r, c, t=0.0):
    """Diagonal sweep: deep teal -> razer green -> violet."""
    p = (c / (COLS - 1) * 0.55) + (r / (ROWS - 1) * 0.45) + t
    return hsv(0.42 + 0.42 * p, 0.85, 0.95)


def lay_heatmap(r, c, t=0.0):
    """Cool on the left, hot on the right, brightening downward.

    Animated: the spectrum scrolls sideways. t=0 reproduces the static frame.
    """
    p = c / (COLS - 1)
    v = 0.55 + 0.45 * (1 - r / (ROWS - 1))
    return hsv(0.62 - 0.62 * p + 0.25 * t, 1.0, v)


def lay_scanlines(r, c, t=0.0):
    """Barcode columns -- reads as motion even when static.

    Animated: the ribs march right. t=0 reproduces the static frame.
    """
    if (c + int(t * 6)) % 3 == 0:
        return SOFT_GREEN
    return scale(SOFT_GREEN, 0.10)


def lay_night_ops(r, c, t=0.0):
    """Dark warm base, amber function row, dim red bottom row."""
    if r == 0:
        return (255, 140, 20)
    if r == ROWS - 1:
        return (110, 12, 12)
    return (18, 10, 4)


def lay_deep_sea(r, c, t=0.0):
    p = r / (ROWS - 1)
    return hsv(0.60 + 0.12 * p, 0.95, 0.35 + 0.55 * p)


def lay_sunset(r, c, t=0.0):
    p = r / (ROWS - 1)
    return hsv(0.09 - 0.09 * p + t * 0.1, 0.95, 0.95)


# ---------------------------------------------------------------- wallpaper gradients
# Static colour schemes sampled from the hexworld wallpaper series: deep-night
# blues, warm desert golds, autumn rust and lake blue, lush greens, ash and
# lava, and icy winter pastels.
def _gradient(stops, p):
    """Interpolate a list of RGB stops at position p in 0..1."""
    p = max(0.0, min(1.0, p))
    x = p * (len(stops) - 1)
    i = min(int(x), len(stops) - 2)
    f = x - i
    a, b = stops[i], stops[i + 1]
    return tuple(int(round(a[k] + (b[k] - a[k]) * f)) for k in range(3))


ALIEN_STOPS = [(11, 24, 47), (15, 47, 90), (17, 100, 149), (7, 211, 218), (222, 46, 173)]
DESERT_STOPS = [(248, 202, 30), (226, 156, 32), (208, 110, 11), (159, 153, 60), (36, 158, 109)]
FALL_STOPS = [(217, 161, 18), (207, 104, 12), (147, 47, 8), (101, 31, 7), (27, 79, 120)]
FOREST_STOPS = [(231, 222, 167), (160, 169, 104), (81, 109, 40), (45, 87, 38), (37, 138, 232)]
VOLCANIC_STOPS = [(202, 181, 147), (152, 96, 51), (82, 47, 26), (42, 26, 17), (241, 67, 43)]
WINTER_STOPS = [(207, 210, 217), (153, 179, 203), (101, 160, 198), (87, 115, 138), (48, 79, 105)]
WINTER_VARIANT_STOPS = [(7, 40, 94), (14, 60, 127), (21, 86, 170), (73, 117, 178), (135, 173, 216)]


def lay_alien(r, c, t=0.0):
    """Midnight navy -> deep sea teal -> electric cyan -> hot magenta."""
    p = 0.78 * (r / (ROWS - 1)) + 0.22 * (1 - c / (COLS - 1))
    return _gradient(ALIEN_STOPS, p)


def lay_desert(r, c, t=0.0):
    """Sun-baked gold and amber sand, cooling to a turquoise oasis low-left."""
    p = 0.70 * (r / (ROWS - 1)) + 0.30 * (1 - c / (COLS - 1))
    return _gradient(DESERT_STOPS, p)


def lay_fall(r, c, t=0.0):
    """Golden autumn canopy -> rust reds -> deep lake blue."""
    p = 0.55 * (r / (ROWS - 1)) + 0.45 * (c / (COLS - 1))
    return _gradient(FALL_STOPS, p)


def lay_forest(r, c, t=0.0):
    """Sunlit cream canopy -> yellow-green -> deep forest -> clear blue water."""
    p = 0.62 * (r / (ROWS - 1)) + 0.38 * (1 - c / (COLS - 1))
    return _gradient(FOREST_STOPS, p)


def lay_volcanic(r, c, t=0.0):
    """Pale volcanic ash -> scorched brown -> charcoal -> glowing lava red."""
    p = r / (ROWS - 1)
    return _gradient(VOLCANIC_STOPS, p)


def lay_winter(r, c, t=0.0):
    """Icy white snow -> pale steel blue -> slate-blue shadows."""
    p = r / (ROWS - 1)
    return _gradient(WINTER_STOPS, p)


def lay_winter_variant(r, c, t=0.0):
    """Winter night variant: deep navy -> cobalt -> frosted periwinkle."""
    p = r / (ROWS - 1)
    return _gradient(WINTER_VARIANT_STOPS, p)


def lay_neon_veins(r, c, t=0.0):
    """Magenta ribs every 4th column over a near-black green base.

    Animated: the ribs slide left. t=0 reproduces the static frame.
    """
    if (c + int(t * 8)) % 4 == 1:
        return (255, 20, 160)
    return (0, 14, 4)


def lay_matrix(r, c, t=0.0):
    """Seeded: dim green churn with occasional bright glyphs."""
    rnd = random.Random(r * 131 + c * 17 + int(t * 4) * 7)
    if rnd.random() < 0.08:
        return SOFT_GREEN
    if rnd.random() < 0.35:
        return scale(SOFT_GREEN, 0.55)
    return scale(SOFT_GREEN, 0.12)


def lay_checker(r, c, t=0.0):
    return SOFT_GREEN if (r + c) % 2 == 0 else scale(SOFT_GREEN, 0.08)


def lay_keycaps(r, c, t=0.0):
    """Two-tone: bright rim rows, dark interior -- cheap depth illusion."""
    edge = r in (0, ROWS - 1) or c in (0, COLS - 1)
    return (0, 200, 255) if edge else (10, 16, 40)


def lay_gamer(r, c, t=0.0):
    """WASD + spacebar + left modifiers lit, Esc red, everything else nearly off."""
    if (r, c) in WASD or (r, c) in SPACE or (r, c) in LEFT_MODS:
        return RAZER_GREEN
    if (r, c) in ESC:
        return (200, 40, 40)
    return (0, 9, 2)


def lay_homerow(r, c, t=0.0):
    """Touch-typing home row lit, with the F/J bumps in white."""
    if (r, c) in INDEX:
        return (255, 255, 255)
    if (r, c) in HOME:
        return (0, 200, 255)
    return (0, 12, 20)


def lay_esc_alert(r, c, t=0.0):
    """Red Esc, dim amber function row, near-black body."""
    if (r, c) in ESC:
        return (255, 30, 30)
    if r == 0:
        return (110, 55, 0)
    return (7, 6, 8)


def lay_fkeys(r, c, t=0.0):
    """Function row split green / blue so it reads at a glance."""
    if r == 0:
        return SOFT_GREEN if c <= 7 else (0, 150, 255)
    return (4, 7, 9)


def lay_wasd_pulse(r, c, t=0.0):
    """Animated: the WASD cluster breathes; t=0 is the fully-lit static frame."""
    if (r, c) in WASD:
        return scale(SOFT_GREEN, 0.55 + 0.45 * math.cos(t * 2.2))
    if (r, c) in SPACE:
        return scale(SOFT_GREEN, 0.22)
    return (0, 8, 2)


# ---------------------------------------------------------------- animation helpers
def _hash01(*vals):
    """Deterministic 0..1 from integers: stable between runs, no RNG state."""
    x = 0
    for v in vals:
        x = (x * 1103515245 + int(v) * 12345 + 7) & 0x7FFFFFFF
    x ^= x >> 13
    x = (x * 1103515245 + 7) & 0x7FFFFFFF
    return ((x >> 8) & 0xFFFF) / 65535.0


def _perimeter():
    """Cells around the outer ring, in a single closed loop (top row clockwise)."""
    ring = [(0, c) for c in range(1, COLS)]
    ring += [(r, COLS - 1) for r in range(1, ROWS - 1)]
    ring += [(ROWS - 1, c) for c in range(COLS - 1, 0, -1)]
    ring += [(r, 1) for r in range(ROWS - 2, 0, -1)]
    return ring


PERIM = _perimeter()
RING = {cell: i for i, cell in enumerate(PERIM)}


def lay_ocean(r, c, t=0.0):
    """Rolling swell: near-black troughs, bright teal crests drifting left."""
    crest = 0.5 + 0.5 * math.sin(c * 0.55 - t * 1.6 + r * 0.45)
    swell = 0.5 + 0.5 * math.sin(c * 0.19 - t * 0.7 + r * 1.1)
    depth = r / (ROWS - 1)
    hue = 0.50 + 0.07 * crest - 0.02 * swell
    val = 0.05 + 0.26 * depth + 0.60 * crest ** 3 + 0.10 * swell
    return hsv(hue, 0.94, min(1.0, val))


# fire only ever uses reds and ambers -- nothing bright enough to read as white
FIRE = [(12, 3, 2), (74, 6, 2), (152, 22, 4), (214, 66, 6), (255, 122, 14)]


def lay_fire(r, c, t=0.0):
    """Ember bed glowing along the bottom row, flames licking upward.

    Orientation matters: the bottom row is always lit (steady coals) and tongues
    of flame reach *up*, thinning out with height.
    """
    frame = int(t * 7)
    flick = _hash01(r, c, frame)
    if r == ROWS - 1:
        heat = 0.62 + 0.22 * flick              # coals: never dark
    else:
        height = (ROWS - 1 - r) / (ROWS - 1)    # 0 just above the coals, 1 at the top
        reach = 1.0 - 0.70 * height
        heat = (flick ** (1.0 + 2.0 * height)) * reach
    if heat < 0.18:
        return FIRE[0]
    if heat < 0.34:
        return FIRE[1]
    if heat < 0.52:
        return FIRE[2]
    if heat < 0.74:
        return FIRE[3]
    return FIRE[4]


def lay_rain(r, c, t=0.0):
    """Droplets falling down each column, with a short fading tail above."""
    h = _hash01(c, 3)
    speed = 3.0 + h * 3.5
    head = int((t * speed + h * 11) % (ROWS + 3)) - 2      # enters and exits the top
    delta = head - r
    if delta == 0:
        return (170, 225, 255)
    if 1 <= delta <= 2:
        return scale((40, 120, 210), 0.62 - 0.20 * (delta - 1))
    return (0, 7, 16)


def lay_digital_rain(r, c, t=0.0):
    """The movie effect: tight geometric columns, bright head, hard three-step fade."""
    step = int(t * 10)
    h = _hash01(c, 7)
    speed = 1 if h < 0.55 else 2
    head = (step * speed + int(h * 23)) % (ROWS + 4) - 2
    delta = head - r
    if delta == 0:
        return (0, 255, 170)                               # saturated mint, never white
    if 1 <= delta <= 3:
        return scale(RAZER_GREEN, 0.62 - 0.18 * (delta - 1))
    return (0, 5, 0)


def lay_spin(r, c, t=0.0):
    """A solid-colour bar sweeping the outer ring, hue drifting over time."""
    i = RING.get((r, c))
    if i is None:
        return (2, 6, 4)
    n = len(PERIM)
    head = int(t * 24) % n
    d = (i - head) % n
    if d > 11:
        return (2, 6, 4)
    # one fully saturated hue per frame: bright at the head, dimming down the bar
    return hsv(t * 0.18, 1.0, max(0.22, 0.92 - 0.06 * d))


def lay_snake(r, c, t=0.0):
    """A green snake chasing its tail around the ring, leaving a fading trail."""
    i = RING.get((r, c))
    if i is None:
        return (1, 5, 2)
    n = len(PERIM)
    head = int(t * 10) % n
    d = (i - head) % n
    if d == 0:
        return (200, 255, 200)
    if d <= 10:
        return scale(RAZER_GREEN, 0.15 + 0.75 * (1.0 - d / 11.0))
    return (1, 5, 2)


LAYOUTS = {
    "razer-green": (lay_razer_green, "solid #00FF00, classic Razer neon"),
    "aurora":      (lay_aurora,      "diagonal teal -> green -> violet"),
    "heatmap":     (lay_heatmap,     "blue-to-red across the columns"),
    "scanlines":   (lay_scanlines,   "barcode columns of green"),
    "night-ops":   (lay_night_ops,   "dark amber, lit function row"),
    "deep-sea":    (lay_deep_sea,    "navy at the top -> aqua at the bottom"),
    "sunset":      (lay_sunset,      "orange -> pink -> purple, top to bottom"),
    "alien":       (lay_alien,       "wallpaper: navy -> teal -> cyan -> magenta"),
    "desert":      (lay_desert,      "wallpaper: gold sand -> amber -> turquoise oasis"),
    "fall":        (lay_fall,        "wallpaper: autumn gold -> rust -> lake blue"),
    "forest":      (lay_forest,      "wallpaper: sunlit cream -> forest green -> blue water"),
    "volcanic":    (lay_volcanic,    "wallpaper: ash -> scorched brown -> lava red"),
    "winter":      (lay_winter,      "wallpaper: icy white -> steel blue -> slate shadows"),
    "winter-variant": (lay_winter_variant, "wallpaper: deep navy -> cobalt -> frosted blue"),
    "neon-veins":  (lay_neon_veins,  "magenta ribs on near-black"),
    "matrix":      (lay_matrix,      "dim green churn, animated"),
    "checker":     (lay_checker,     "alternating green cells"),
    "keycaps":     (lay_keycaps,     "bright rim, dark interior"),
    "gamer":       (lay_gamer,       "WASD + space + left mods, red Esc"),
    "homerow":     (lay_homerow,     "ASDF JKL; lit, F/J bumps white"),
    "esc-alert":   (lay_esc_alert,   "red Esc, amber function row"),
    "fkeys":       (lay_fkeys,       "F-row split green / blue"),
    "wasd-pulse":  (lay_wasd_pulse,  "WASD breathing, rest dim"),
    "ocean":       (lay_ocean,       "rolling swell, crests drifting"),
    "fire":        (lay_fire,        "ember bed below, flames rising"),
    "rain":        (lay_rain,        "droplets falling, fading tails"),
    "digital-rain":(lay_digital_rain,"tight falling columns, movie style"),
    "spin":        (lay_spin,        "solid bar sweeping the rim"),
    "snake":       (lay_snake,       "green snake chasing its tail"),
}


# Layouts whose function reads the time argument. Kept explicit so the GUI and
# the CLI agree, instead of guessing from signatures (they all accept t).
ANIMATED = {"aurora", "heatmap", "scanlines", "sunset", "neon-veins", "matrix",
            "wasd-pulse", "ocean", "fire", "rain", "digital-rain", "spin", "snake"}

# These are designed to be seen only in motion: the GUI animates them whenever
# they are active and offers no per-card switch.
ALWAYS_ANIMATED = {"ocean", "fire", "rain", "digital-rain", "spin", "snake"}

# Shared with the GUI so the "active layout" display is honest across restarts.
STATE = os.path.expanduser("~/.config/razer-layouts/state.json")


def _write_state(st):
    try:
        os.makedirs(os.path.dirname(STATE), exist_ok=True)
        with open(STATE, "w") as fh:
            json.dump(st, fh)
    except OSError:
        pass


def save_state(layout, animated=False):
    """Record what is active. Animation speed is preserved, never reset."""
    st = load_state()
    st["layout"] = layout
    st["animated"] = bool(animated)
    st.setdefault("speed", 1.0)
    _write_state(st)


def save_speed(speed):
    st = load_state()
    st["speed"] = float(speed)
    _write_state(st)


def save_mouse(enabled=None, brightness=None, follow=None):
    st = load_state()
    m = st.get("mouse") or {"enabled": False, "brightness": None, "follow": True}
    if enabled is not None:
        m["enabled"] = bool(enabled)
    if brightness is not None:
        m["brightness"] = float(brightness)
    if follow is not None:
        m["follow"] = bool(follow)
        if m["follow"]:
            m["brightness"] = None      # ignored while following the keyboard
    st["mouse"] = m
    _write_state(st)
    return m


def get_mouse():
    m = load_state().get("mouse") or {}
    return {"enabled": bool(m.get("enabled", False)),
            "brightness": m.get("brightness"),
            "follow": bool(m.get("follow", True))}


def get_speed():
    try:
        return float(load_state().get("speed", 1.0))
    except (TypeError, ValueError):
        return 1.0


def load_state():
    try:
        with open(STATE) as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


# ---------------------------------------------------------------- commands
def cmd_calibrate(dev):
    """Each matrix row a distinct colour, so the row order can be read off the keyboard."""
    colours = [(255, 0, 0), (255, 140, 0), (255, 255, 0),
               (0, 255, 0), (0, 140, 255), (170, 0, 255)]
    print("Painting matrix rows 0-5 as:\n" + "\n".join(
        f"  row {i}: RGB{colours[i]}" for i in range(ROWS)))
    print("\nLook at the keyboard top-to-bottom and report the colour order you see.")
    paint(dev, lambda r, c: colours[r])
    dev.brightness = 100.0


def cmd_animate(dev, name, duration, speed):
    fn = LAYOUTS[name][0]
    t0 = time.time()
    stop = {"v": False}
    signal.signal(signal.SIGINT, lambda *a: stop.update(v=True))
    print(f"Animating '{name}' -- Ctrl-C to stop.")
    while not stop["v"]:
        paint(dev, lambda r, c: fn(r, c, (time.time() - t0) * speed))
        dev.fx.advanced.draw()
        time.sleep(0.12)
        if duration and time.time() - t0 > duration:
            break


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--list", action="store_true", help="list layouts")
    ap.add_argument("--set", metavar="NAME", help="apply a layout")
    ap.add_argument("--animate", metavar="NAME", help="animate a layout")
    ap.add_argument("--brightness", type=float, help="0-100")
    ap.add_argument("--speed", type=float, default=None,
                    help="animation speed multiplier (default: the saved app setting)")
    ap.add_argument("--duration", type=float, default=0, help="animation seconds (0 = forever)")
    ap.add_argument("--calibrate", action="store_true", help="paint rows distinctly")
    ap.add_argument("--off", action="store_true", help="lights off")
    ap.add_argument("--mouse", action="store_true",
                    help="also set the mouse to the layout's dominant colour")
    ap.add_argument("--mouse-brightness", type=float, metavar="0-100",
                    help="mouse brightness (implies --mouse; default: match the keyboard)")
    ap.add_argument("--mouse-off", action="store_true", help="mouse lighting off")
    args = ap.parse_args()

    want_mouse = args.mouse or args.mouse_brightness is not None

    if args.list or not any([args.set, args.animate, args.calibrate, args.off,
                             args.mouse_off, want_mouse]):
        width = max(len(k) for k in LAYOUTS)
        for k, (_, desc) in LAYOUTS.items():
            tag = "  [animated]" if k in ANIMATED else ""
            print(f"  {k:<{width}}  {desc}{tag}")
        return

    dev = device()

    if args.mouse_off:
        m = mouse_device()
        if m is None:
            sys.exit("no Razer mouse found")
        m.fx.none()
        save_mouse(enabled=False)
        print("mouse lighting off")
        return

    if want_mouse and not (args.set or args.animate):
        # stand-alone: sync the mouse to whatever layout is already active
        key = load_state().get("layout")
        if key not in LAYOUTS:
            sys.exit("no active layout to take a colour from -- use --set or --mouse with a layout")
        bright = args.mouse_brightness
        if bright is None:
            bright = dev.brightness
        colour = dominant_colour(LAYOUTS[key][0])
        m = paint_mouse(colour, bright)
        if m is None:
            sys.exit("no Razer mouse found")
        save_mouse(enabled=True, brightness=args.mouse_brightness,
                   follow=args.mouse_brightness is None)
        print(f"mouse <- {key}: #{colour[0]:02X}{colour[1]:02X}{colour[2]:02X} "
              f"at {m.brightness:.0f}%")
        return

    if args.off:
        dev.fx.none()
        if want_mouse:
            m = mouse_device()
            if m is not None:
                m.fx.none()
        save_state(None)
        print("lights off")
        return
    if args.calibrate:
        cmd_calibrate(dev)
        return
    if args.set:
        if args.set not in LAYOUTS:
            sys.exit(f"unknown layout '{args.set}' (try --list)")
        dev.fx.advanced.restore() if hasattr(dev.fx.advanced, "restore") else None
        paint(dev, LAYOUTS[args.set][0])
        if args.brightness is not None:
            dev.brightness = args.brightness
        save_state(args.set, animated=False)
        print(f"applied '{args.set}'  brightness={dev.brightness}")
        if args.set in ALWAYS_ANIMATED:
            print(f"   '{args.set}' is an animated layout -- run with --animate to see it move")
        if want_mouse:
            bright = args.mouse_brightness if args.mouse_brightness is not None else dev.brightness
            colour = dominant_colour(LAYOUTS[args.set][0])
            m = paint_mouse(colour, bright)
            if m is None:
                print("   (no Razer mouse found -- skipping)")
            else:
                save_mouse(enabled=True, brightness=args.mouse_brightness,
                           follow=args.mouse_brightness is None)
                print(f"   mouse <- #{colour[0]:02X}{colour[1]:02X}{colour[2]:02X} "
                      f"at {m.brightness:.0f}%")
        return
    if args.animate:
        if args.animate not in LAYOUTS:
            sys.exit(f"unknown layout '{args.animate}' (try --list)")
        if args.animate not in ANIMATED:
            sys.exit(f"'{args.animate}' is a static layout; animated ones: "
                     + ", ".join(sorted(ANIMATED)))
        if args.brightness is not None:
            dev.brightness = args.brightness
        speed = args.speed if args.speed is not None else get_speed()
        save_state(args.animate, animated=True)
        cmd_animate(dev, args.animate, args.duration, speed)


if __name__ == "__main__":
    main()
