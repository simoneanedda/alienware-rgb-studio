"""Hardware definitions, LED maps, keyboard layouts, Dell recipes & themes for Alienware 16 Area-51 AA16250."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass

from .hardware import ELCAction, MODE_COLOR, MODE_MORPH, MODE_PULSE, RGB

DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")

SPEED_ORDER = ("slow", "medium", "fast")
SPEED_LABELS = {"slow": "Lenta", "medium": "Media", "fast": "Veloce"}

# ---------------------------------------------------------------------------
# Chassis zones for Alienware 16 Area-51 AA16250 (Platform 0x1303 Upsell — 41 LEDs)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class ChassisZoneDef:
    key: str
    title: str
    subtitle: str
    leds: tuple[int, ...]
    is_power: bool = False
    multi_led: bool = False


CHASSIS_ZONES: tuple[ChassisZoneDef, ...] = (
    ChassisZoneDef(
        key="shelf",
        title="Barra Posteriore (Thermal Shelf)",
        subtitle="27 LED individuali lungo l'arco posteriore Aurora",
        leds=tuple(range(0, 27)),
        multi_led=True,
    ),
    ChassisZoneDef(
        key="touchpad",
        title="Touchpad RGB",
        subtitle="10 LED individuali da sinistra a destra",
        leds=tuple(range(31, 41)),
        multi_led=True,
    ),
    ChassisZoneDef(
        key="logo",
        title="Logo Alienhead (Coperchio)",
        subtitle="LED posteriore sul coperchio dello schermo",
        leds=(28,),
    ),
    ChassisZoneDef(
        key="fan1",
        title="Ventola Sinistra (Fan 1)",
        subtitle="Illuminazione ventola sinistra visibile dal vetro",
        leds=(30,),
    ),
    ChassisZoneDef(
        key="fan2",
        title="Ventola Destra (Fan 2)",
        subtitle="Illuminazione ventola destra visibile dal vetro",
        leds=(29,),
    ),
    ChassisZoneDef(
        key="power",
        title="Tasto Power (Alienhead)",
        subtitle="LED di accensione (controllo libero o stato batteria)",
        leds=(27,),
        is_power=True,
    ),
)

CHASSIS_ZONE_MAP: dict[str, ChassisZoneDef] = {z.key: z for z in CHASSIS_ZONES}
ALL_CHASSIS_LEDS: tuple[int, ...] = tuple(range(41))

CHASSIS_LED_NAMES: dict[int, str] = {
    **{i: f"Barra Posteriore #{i + 1}" for i in range(27)},
    27: "Tasto Power",
    28: "Logo Alienhead",
    29: "Ventola Destra (Fan 2)",
    30: "Ventola Sinistra (Fan 1)",
    **{31 + i: f"Touchpad #{i + 1}" for i in range(10)},
}

# Left-to-right spatial coordinate (0.0 .. 1.0) for every chassis LED
CHASSIS_LED_POS: dict[int, float] = {
    **{i: i / 26.0 for i in range(27)},
    30: 0.12,   # Fan 1 (left)
    28: 0.50,   # Lid logo (center)
    29: 0.88,   # Fan 2 (right)
    27: 0.92,   # Power button (top right)
    **{31 + i: i / 9.0 for i in range(10)},
}

# Chassis modes (mode_id -> (italian_label, colors_needed, supports_speed, multi_led_only))
CHASSIS_MODES: dict[str, tuple[str, int, bool, bool]] = {
    "color":        ("Colore Statico", 1, False, False),
    "gradient":     ("Gradiente 2 Colori", 2, False, True),
    "aurora":       ("Aurora Boreale", 0, True, False),
    "rainbow_wave": ("Onda Arcobaleno", 0, True, True),
    "scanner":      ("Scanner (SuperCar)", 1, True, True),
    "breathing":    ("Respiro (Breathing)", 1, True, False),
    "spectrum":     ("Spettro (Spectrum)", 0, True, False),
    "morph":        ("Sfumatura (Morph 2 Colori)", 2, True, False),
    "pulse":        ("Impulso (Pulse)", 1, True, False),
    "per_led":      ("Per-LED (Ogni singolo LED)", 1, False, True),
    "off":          ("Spento", 0, False, False),
    "firmware":     ("Automatico Firmware (AC/Batteria)", 0, False, False),
}

# Keyboard modes (mode_id -> (italian_label, colors_needed, supports_speed))
KEYBOARD_MODES: dict[str, tuple[str, int, bool]] = {
    "static":       ("Colore Statico", 1, False),
    "gradient":     ("Gradiente 2 Colori", 2, False),
    "aurora":       ("Aurora Boreale (Gradiente)", 0, False),
    "per_key":      ("Per-Tasto (Dipingi ogni tasto)", 1, False),
    "breathing":    ("Respiro (Breathing)", 1, True),
    "spectrum":     ("Spettro (Spectrum)", 0, True),
    "rainbow_wave": ("Onda Arcobaleno", 0, True),
    "color_wave":   ("Onda Monocolore", 1, True),
    "morph":        ("Sfumatura 2 Colori (Morph)", 2, True),
    "pulse":        ("Impulso (Pulse)", 1, True),
    "mix_pulse":    ("Impulso 2 Colori", 2, True),
    "scanner":      ("Scanner (SuperCar)", 1, True),
    "off":          ("Spenta", 0, False),
}

# ---------------------------------------------------------------------------
# Keyboard layouts for Alienware 16 Area-51 AA16250 (Darfon 0d62:1bbc)
# Each key: (label, key_id, width_units, led_ids_tuple)
# LED IDs verified directly from Dell's official 0x1303_AdvKB_1.0.0.0.json
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class KeyCap:
    label: str
    key_id: str
    width: float
    leds: tuple[int, ...]
    row: int
    x: float  # unit start offset


def _build_rows(spec_rows: list[list[tuple[str, str, float, tuple[int, ...]]]]) -> list[KeyCap]:
    out: list[KeyCap] = []
    for r_idx, row in enumerate(spec_rows):
        x = 0.0
        for label, key_id, width, leds in row:
            out.append(KeyCap(label=label, key_id=key_id, width=width, leds=leds, row=r_idx, x=x))
            x += width
    return out


# US ANSI 84-key layout (+ Spacebar mapped to JP4/JP6/BR1/JP5 IDs in case present)
_ANSI_SPEC: list[list[tuple[str, str, float, tuple[int, ...]]]] = [
    [
        ("Esc", "esc", 1.0, (0,)), ("F1", "f1", 1.0, (1,)), ("F2", "f2", 1.0, (2,)),
        ("F3", "f3", 1.0, (3,)), ("F4", "f4", 1.0, (4,)), ("F5", "f5", 1.0, (5,)),
        ("F6", "f6", 1.0, (6,)), ("F7", "f7", 1.0, (7,)), ("F8", "f8", 1.0, (8,)),
        ("F9", "f9", 1.0, (9,)), ("F10", "f10", 1.0, (10,)), ("F11", "f11", 1.0, (11,)),
        ("F12", "f12", 1.0, (12,)), ("Home", "home", 1.0, (13,)), ("End", "end", 1.0, (14,)),
        ("Del", "delete", 1.0, (15,)),
    ],
    [
        ("`", "grave", 1.0, (20,)), ("1", "1", 1.0, (21,)), ("2", "2", 1.0, (22,)),
        ("3", "3", 1.0, (23,)), ("4", "4", 1.0, (24,)), ("5", "5", 1.0, (25,)),
        ("6", "6", 1.0, (26,)), ("7", "7", 1.0, (27,)), ("8", "8", 1.0, (28,)),
        ("9", "9", 1.0, (29,)), ("0", "0", 1.0, (30,)), ("-", "minus", 1.0, (31,)),
        ("=", "equal", 1.0, (32,)), ("Bksp", "backspace", 2.0, (35, 33)),
        ("Mic", "micmute", 1.0, (19,)),
    ],
    [
        ("Tab", "tab", 1.5, (40,)), ("Q", "q", 1.0, (42,)), ("W", "w", 1.0, (43,)),
        ("E", "e", 1.0, (44,)), ("R", "r", 1.0, (45,)), ("T", "t", 1.0, (46,)),
        ("Y", "y", 1.0, (47,)), ("U", "u", 1.0, (48,)), ("I", "i", 1.0, (49,)),
        ("O", "o", 1.0, (50,)), ("P", "p", 1.0, (51,)), ("[", "lbracket", 1.0, (52,)),
        ("]", "rbracket", 1.0, (53,)), ("\\", "backslash", 1.5, (55, 54)),
        ("Mute", "mute", 1.0, (16,)),
    ],
    [
        ("Caps", "capslock", 1.75, (61, 59)), ("A", "a", 1.0, (62,)), ("S", "s", 1.0, (63,)),
        ("D", "d", 1.0, (64,)), ("F", "f", 1.0, (65,)), ("G", "g", 1.0, (66,)),
        ("H", "h", 1.0, (67,)), ("J", "j", 1.0, (68,)), ("K", "k", 1.0, (69,)),
        ("L", "l", 1.0, (70,)), (";", "semicolon", 1.0, (71,)), ("'", "quote", 1.0, (72,)),
        ("Enter", "enter", 2.25, (74, 73)), ("Vol+", "volup", 1.0, (18,)),
    ],
    [
        ("Shift", "lshift", 2.25, (81, 82)), ("Z", "z", 1.0, (83,)), ("X", "x", 1.0, (84,)),
        ("C", "c", 1.0, (85,)), ("V", "v", 1.0, (86,)), ("B", "b", 1.0, (87,)),
        ("N", "n", 1.0, (88,)), ("M", "m", 1.0, (89,)), (",", "comma", 1.0, (90,)),
        (".", "period", 1.0, (91,)), ("/", "slash", 1.0, (92,)), ("Shift", "rshift", 1.75, (94,)),
        ("↑", "up", 1.0, (114,)), ("Vol-", "voldown", 1.0, (17,)),
    ],
    [
        ("Ctrl", "lctrl", 1.25, (100,)), ("Fn", "fn", 1.0, (101,)), ("Win", "lmeta", 1.0, (103,)),
        ("Alt", "lalt", 1.25, (104,)), ("Spazio", "space", 5.5, (105, 107, 108, 110)),
        ("Alt", "ralt", 1.0, (111,)), ("Ctrl", "rctrl", 1.0, (112,)), ("Win", "rmeta", 1.0, (109,)),
        ("←", "left", 1.0, (133,)), ("↓", "down", 1.0, (134,)), ("→", "right", 1.0, (135,)),
    ],
]

# IT / EU ISO 85-key layout (includes dedicated `< >` = LED 82 and `ù / #` = LED 73)
_ISO_SPEC: list[list[tuple[str, str, float, tuple[int, ...]]]] = [
    _ANSI_SPEC[0],
    [
        ("\\", "grave", 1.0, (20,)), ("1", "1", 1.0, (21,)), ("2", "2", 1.0, (22,)),
        ("3", "3", 1.0, (23,)), ("4", "4", 1.0, (24,)), ("5", "5", 1.0, (25,)),
        ("6", "6", 1.0, (26,)), ("7", "7", 1.0, (27,)), ("8", "8", 1.0, (28,)),
        ("9", "9", 1.0, (29,)), ("0", "0", 1.0, (30,)), ("'", "minus", 1.0, (31,)),
        ("ì", "equal", 1.0, (32,)), ("Bksp", "backspace", 2.0, (35, 33)),
        ("Mic", "micmute", 1.0, (19,)),
    ],
    [
        ("Tab", "tab", 1.5, (40,)), ("Q", "q", 1.0, (42,)), ("W", "w", 1.0, (43,)),
        ("E", "e", 1.0, (44,)), ("R", "r", 1.0, (45,)), ("T", "t", 1.0, (46,)),
        ("Y", "y", 1.0, (47,)), ("U", "u", 1.0, (48,)), ("I", "i", 1.0, (49,)),
        ("O", "o", 1.0, (50,)), ("P", "p", 1.0, (51,)), ("è", "lbracket", 1.0, (52,)),
        ("+", "rbracket", 1.0, (53,)), ("Invio", "enter_top", 1.5, (74, 55, 54)),
        ("Mute", "mute", 1.0, (16,)),
    ],
    [
        ("Caps", "capslock", 1.75, (61, 59)), ("A", "a", 1.0, (62,)), ("S", "s", 1.0, (63,)),
        ("D", "d", 1.0, (64,)), ("F", "f", 1.0, (65,)), ("G", "g", 1.0, (66,)),
        ("H", "h", 1.0, (67,)), ("J", "j", 1.0, (68,)), ("K", "k", 1.0, (69,)),
        ("L", "l", 1.0, (70,)), ("ò", "semicolon", 1.0, (71,)), ("à", "quote", 1.0, (72,)),
        ("ù", "uk1", 1.0, (73,)), ("↵", "enter", 1.25, (74,)), ("Vol+", "volup", 1.0, (18,)),
    ],
    [
        ("Shift", "lshift", 1.25, (81,)), ("< >", "iso_pipe", 1.0, (82,)),
        ("Z", "z", 1.0, (83,)), ("X", "x", 1.0, (84,)), ("C", "c", 1.0, (85,)),
        ("V", "v", 1.0, (86,)), ("B", "b", 1.0, (87,)), ("N", "n", 1.0, (88,)),
        ("M", "m", 1.0, (89,)), (",", "comma", 1.0, (90,)), (".", "period", 1.0, (91,)),
        ("-", "slash", 1.0, (92,)), ("Shift", "rshift", 1.75, (94,)),
        ("↑", "up", 1.0, (114,)), ("Vol-", "voldown", 1.0, (17,)),
    ],
    _ANSI_SPEC[5],
]

KEY_LAYOUTS: dict[str, list[KeyCap]] = {
    "ansi": _build_rows(_ANSI_SPEC),
    "iso": _build_rows(_ISO_SPEC),
}

KB_TOTAL_UNITS = 16.0

# Complete set of all 93 LED IDs reported in 0x1303_AdvKB
ALL_KB_LEDS: tuple[int, ...] = tuple(
    sorted({led for caps in KEY_LAYOUTS.values() for k in caps for led in k.leds})
)

# Map key_id -> primary LED IDs (union across ANSI & ISO)
KEY_ID_TO_LEDS: dict[str, tuple[int, ...]] = {}
for _caps in (KEY_LAYOUTS["iso"], KEY_LAYOUTS["ansi"]):
    for _k in _caps:
        KEY_ID_TO_LEDS.setdefault(_k.key_id, _k.leds)

# Quick key groups for fast painting
KEY_GROUPS: dict[str, tuple[int, ...]] = {
    "WASD": (43, 62, 63, 64),
    "QWER": (42, 43, 44, 45),
    "F1–F12": tuple(range(1, 13)),
    "Numeri": tuple(range(21, 31)),
    "Frecce": (114, 133, 134, 135),
    "Media": (16, 17, 18, 19),
    "Modificatori": (0, 40, 59, 61, 81, 94, 100, 101, 103, 104, 109, 111, 112),
}


# ---------------------------------------------------------------------------
# Color utilities & Official Dell + Synthesized Hardware Recipes
# ---------------------------------------------------------------------------

def hex_to_rgb(value: str) -> RGB:
    v = value.strip().lstrip("#")
    if len(v) != 6:
        return (0, 200, 255)
    return (int(v[0:2], 16), int(v[2:4], 16), int(v[4:6], 16))


def rgb_to_hex(rgb: RGB) -> str:
    return f"#{rgb[0]:02x}{rgb[1]:02x}{rgb[2]:02x}"


def lerp_rgb(c1: RGB, c2: RGB, t: float) -> RGB:
    t = max(0.0, min(1.0, t))
    return (
        round(c1[0] + (c2[0] - c1[0]) * t),
        round(c1[1] + (c2[1] - c1[1]) * t),
        round(c1[2] + (c2[2] - c1[2]) * t),
    )


def sample_palette(palette: list[RGB], t: float) -> RGB:
    t = max(0.0, min(1.0, t))
    if len(palette) == 1:
        return palette[0]
    scaled = t * (len(palette) - 1)
    idx = min(len(palette) - 2, int(scaled))
    frac = scaled - idx
    return lerp_rgb(palette[idx], palette[idx + 1], frac)


AURORA_PALETTE: list[RGB] = [
    (0, 255, 136),   # Emerald Northern Lights
    (0, 230, 255),   # Arctic Cyan
    (20, 110, 255),  # Deep Sky Blue
    (128, 40, 255),  # Cosmic Violet
    (225, 25, 220),  # Nebula Magenta
    (0, 215, 175),   # Polar Teal
]

SPECTRUM_PALETTE: list[RGB] = [
    (255, 0, 0),
    (255, 165, 0),
    (255, 255, 0),
    (0, 220, 40),
    (0, 191, 255),
    (0, 40, 255),
    (155, 0, 220),
]

_DELL_CHASSIS_CACHE: dict | None = None


def load_dell_chassis_metadata() -> dict | None:
    global _DELL_CHASSIS_CACHE
    if _DELL_CHASSIS_CACHE is None:
        path = os.path.join(DATA_DIR, "chassis_0x1303_upsell.json")
        try:
            with open(path, encoding="utf-8") as fh:
                _DELL_CHASSIS_CACHE = json.load(fh)
        except (OSError, ValueError):
            _DELL_CHASSIS_CACHE = {}
    return _DELL_CHASSIS_CACHE or None


_DELL_EFFECT_TO_ELC = {1: MODE_MORPH, 2: MODE_PULSE, 4: MODE_COLOR}


def build_chassis_part_groups(
    zone_key: str,
    mode: str,
    color1: RGB,
    color2: RGB,
    speed: str,
    per_led_colors: dict[int, RGB] | None = None,
) -> list[tuple[list[int], tuple[ELCAction, ...]]]:
    """Build ELC (zones, actions) sequences for a single chassis zone."""
    zdef = CHASSIS_ZONE_MAP[zone_key]
    leds = list(zdef.leds)
    speed_idx = SPEED_ORDER.index(speed) if speed in SPEED_ORDER else 1
    # Speed multipliers: slow -> 1.6x, medium -> 1.0x, fast -> 0.5x
    scale = (1.6, 1.0, 0.5)[speed_idx]

    if mode == "off":
        return [(leds, (ELCAction(MODE_COLOR, 1000, 100, (0, 0, 0)),))]

    if mode == "firmware":
        return []

    if mode == "color":
        return [(leds, (ELCAction(MODE_COLOR, 1000, 100, color1),))]

    if mode == "gradient":
        if len(leds) == 1:
            return [(leds, (ELCAction(MODE_COLOR, 1000, 100, color1),))]
        out: list[tuple[list[int], tuple[ELCAction, ...]]] = []
        n = len(leds)
        for i, lid in enumerate(leds):
            col = lerp_rgb(color1, color2, i / max(1, n - 1))
            out.append(([lid], (ELCAction(MODE_COLOR, 1000, 100, col),)))
        return out

    if mode == "per_led":
        cmap = per_led_colors or {}
        return [([lid], (ELCAction(MODE_COLOR, 1000, 100, cmap.get(lid, color1)),)) for lid in leds]

    if mode == "breathing":
        dur = round(1500 * scale)
        return [(leds, (ELCAction(MODE_MORPH, dur, 100, color1), ELCAction(MODE_MORPH, dur, 100, (0, 0, 0))))]

    if mode == "morph":
        dur = round(1500 * scale)
        return [(leds, (ELCAction(MODE_MORPH, dur, 100, color1), ELCAction(MODE_MORPH, dur, 100, color2)))]

    if mode == "pulse":
        tempo = round(500 * scale)
        dur = round(1000 * scale)
        return [(leds, (ELCAction(MODE_PULSE, dur, tempo, color1),))]

    if mode == "spectrum":
        dur = round(642 * scale)
        acts = tuple(ELCAction(MODE_MORPH, dur, 15, c) for c in SPECTRUM_PALETTE)
        return [(leds, acts)]

    if mode == "aurora":
        # Hardware multi-phase Northern Lights wave flowing smoothly across the zone!
        dur = round(950 * scale)
        n_pal = len(AURORA_PALETTE)
        if len(leds) <= 1:
            lid = leds[0]
            offset = int(round(CHASSIS_LED_POS.get(lid, 0.5) * n_pal)) % n_pal
            rotated = AURORA_PALETTE[offset:] + AURORA_PALETTE[:offset]
            return [(leds, tuple(ELCAction(MODE_MORPH, dur, 20, c) for c in rotated))]
        # Bucket multi-LED zones into 6 smooth spatial wave phases so packet count stays super fast
        buckets: list[list[int]] = [[] for _ in range(n_pal)]
        for i, lid in enumerate(leds):
            b_idx = min(n_pal - 1, int(i * n_pal / len(leds)))
            buckets[b_idx].append(lid)
        out = []
        for phase, grp in enumerate(buckets):
            if not grp:
                continue
            rotated = AURORA_PALETTE[phase:] + AURORA_PALETTE[:phase]
            out.append((grp, tuple(ELCAction(MODE_MORPH, dur, 20, c) for c in rotated)))
        return out

    # Dell official multi-LED recipes (Rainbow Wave / Scanner)
    meta = load_dell_chassis_metadata()
    if meta:
        anim_id = 16 if mode == "rainbow_wave" else 17 if mode == "scanner" else None
        if zone_key == "touchpad" and mode == "rainbow_wave":
            anim_id = 22  # Official "Rainbow Wave Touchpad" (10 individual sequences!)
        if anim_id is not None:
            anims = meta.get("LigthingInfo", {}).get("Animations", [])
            anim = next((a for a in anims if a.get("ID") == anim_id), None)
            if anim and anim.get("Sequences"):
                led_set = set(leds)
                result: list[tuple[list[int], tuple[ELCAction, ...]]] = []
                for seq in anim["Sequences"]:
                    members = [lid for lid in seq["LEDs"] if lid in led_set]
                    if not members:
                        continue
                    acts = []
                    for act in seq["Actions"]:
                        raw_col = act["Colors"][0] & 0xFFFFFF
                        if mode == "scanner" and raw_col != 0:
                            rgb = color1
                        else:
                            rgb = ((raw_col >> 16) & 0xFF, (raw_col >> 8) & 0xFF, raw_col & 0xFF)
                        acts.append(
                            ELCAction(
                                _DELL_EFFECT_TO_ELC.get(act["Effect"], MODE_COLOR),
                                max(1, round(act["Duration"] * scale)),
                                max(1, round(act["Tempo"] * (scale if act["Effect"] == 2 else 1.0))),
                                rgb,
                            )
                        )
                    result.append((members, tuple(acts)))
                if result:
                    return result

    # Fallback: solid color
    return [(leds, (ELCAction(MODE_COLOR, 1000, 100, color1),))]


# ---------------------------------------------------------------------------
# Curated One-Click Full-PC Themes (Keyboard + all 41 Chassis LEDs)
# ---------------------------------------------------------------------------

FULL_THEMES: list[dict] = [
    {
        "id": "aurora",
        "name": "Aurora Boreale",
        "desc": "Firma Alienware Area-51: verde smeraldo, ciano e viola",
        "swatch": ("#00ff88", "#7b2fff"),
        "keyboard": {"mode": "aurora", "color": "#00ff88", "color2": "#7b2fff", "speed": "medium"},
        "chassis_mode": "aurora",
        "chassis_colors": ("#00ff88", "#7b2fff"),
    },
    {
        "id": "alien_cyan",
        "name": "Alien Cyan",
        "desc": "Classico azzurro Alienware su tutti i 134 LED",
        "swatch": ("#00e5ff", "#0066ff"),
        "keyboard": {"mode": "gradient", "color": "#00e5ff", "color2": "#0066ff", "speed": "medium"},
        "chassis_mode": "gradient",
        "chassis_colors": ("#00e5ff", "#0066ff"),
    },
    {
        "id": "cyberpunk",
        "name": "Cyberpunk Neon",
        "desc": "Ciano elettrico e magenta acceso",
        "swatch": ("#00f0ff", "#ff1ea6"),
        "keyboard": {"mode": "gradient", "color": "#00f0ff", "color2": "#ff1ea6", "speed": "medium"},
        "chassis_mode": "gradient",
        "chassis_colors": ("#00f0ff", "#ff1ea6"),
    },
    {
        "id": "rainbow",
        "name": "Arcobaleno Completo",
        "desc": "Onda arcobaleno hardware sincronizzata su tutto il PC",
        "swatch": ("#ff2a55", "#00e5ff"),
        "keyboard": {"mode": "rainbow_wave", "color": "#00e5ff", "color2": "#ff2a55", "speed": "medium"},
        "chassis_mode": "rainbow_wave",
        "chassis_colors": ("#ff2a55", "#00e5ff"),
    },
    {
        "id": "lava",
        "name": "Lava Cremisi",
        "desc": "Rosso fuoco e ambra con respiro fluido",
        "swatch": ("#ff1e00", "#ff9900"),
        "keyboard": {"mode": "gradient", "color": "#ff1e00", "color2": "#ff9900", "speed": "medium"},
        "chassis_mode": "morph",
        "chassis_colors": ("#ff1e00", "#ff9900"),
    },
    {
        "id": "matrix",
        "name": "Matrix",
        "desc": "Verde fosforescente puro",
        "swatch": ("#00ff41", "#006622"),
        "keyboard": {"mode": "static", "color": "#00ff41", "color2": "#006622", "speed": "medium"},
        "chassis_mode": "color",
        "chassis_colors": ("#00ff41", "#006622"),
    },
    {
        "id": "studio_white",
        "name": "Bianco Studio",
        "desc": "Luce bianca neutra e pulita per lavorare",
        "swatch": ("#ffffff", "#bcd4e6"),
        "keyboard": {"mode": "static", "color": "#ffffff", "color2": "#bcd4e6", "speed": "medium"},
        "chassis_mode": "color",
        "chassis_colors": ("#ffffff", "#bcd4e6"),
    },
    {
        "id": "stealth_red",
        "name": "Notte Rosso",
        "desc": "Rosso tenue anti-affaticamento notturno",
        "swatch": ("#cc0022", "#550011"),
        "keyboard": {"mode": "static", "color": "#cc0022", "color2": "#550011", "speed": "slow"},
        "chassis_mode": "color",
        "chassis_colors": ("#cc0022", "#550011"),
    },
]

QUICK_COLORS: tuple[str, ...] = (
    "#ff0033", "#ff5500", "#ffaa00", "#ffee00",
    "#00ff66", "#00e5ff", "#0066ff", "#7b2fff",
    "#ff00cc", "#ff66aa", "#ffffff", "#000000",
)
