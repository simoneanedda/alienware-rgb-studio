"""Configuration persistence & saved scenes in ~/.config/alienrgb/config.json."""

from __future__ import annotations

import copy
import json
import os
import re

from .aa16250 import CHASSIS_MODES, CHASSIS_ZONES, FULL_THEMES, KEYBOARD_MODES, SPEED_ORDER

CONFIG_DIR = os.path.join(
    os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"),
    "alienrgb",
)
CONFIG_PATH = os.path.join(CONFIG_DIR, "config.json")

_HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")


def _default_parts() -> dict[str, dict]:
    parts = {}
    for z in CHASSIS_ZONES:
        parts[z.key] = {
            "enabled": True,
            "mode": "aurora" if z.multi_led else "color",
            "color": "#00e5ff",
            "color2": "#7b2fff",
            "speed": "medium",
            "leds": {},  # {str(led_id): "#rrggbb"} for per_led mode
        }
    return parts


def default_config() -> dict:
    return {
        "enabled": True,
        "brightness": 100,
        "keyboard_brightness": 100,
        "chassis_brightness": 100,
        "link_brightness": True,
        "keyboard_layout": "ansi",
        "keyboard": {
            "mode": "aurora",
            "color": "#00e5ff",
            "color2": "#7b2fff",
            "speed": "medium",
            "keys": {},  # {str(led_id): "#rrggbb"} for per_key mode
        },
        "chassis": {
            "parts": _default_parts(),
        },
        "scenes": {},
    }


def _clean_hex(val: object, fallback: str = "#00e5ff") -> str:
    if isinstance(val, str):
        s = val.strip()
        if not s.startswith("#"):
            s = "#" + s
        if _HEX_RE.match(s):
            return s.lower()
    return fallback


def _clean_int(val: object, lo: int, hi: int, fallback: int) -> int:
    try:
        return max(lo, min(hi, int(val)))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return fallback


def normalize_config(raw: dict | None) -> dict:
    cfg = default_config()
    if not isinstance(raw, dict):
        return cfg

    cfg["enabled"] = bool(raw.get("enabled", True))
    cfg["brightness"] = _clean_int(raw.get("brightness"), 0, 100, 100)
    cfg["keyboard_brightness"] = _clean_int(raw.get("keyboard_brightness"), 0, 100, cfg["brightness"])
    cfg["chassis_brightness"] = _clean_int(raw.get("chassis_brightness"), 0, 100, cfg["brightness"])
    cfg["link_brightness"] = bool(raw.get("link_brightness", True))
    layout = raw.get("keyboard_layout", "ansi")
    cfg["keyboard_layout"] = layout if layout in ("ansi", "iso") else "ansi"

    kb_raw = raw.get("keyboard")
    if isinstance(kb_raw, dict):
        mode = kb_raw.get("mode", "aurora")
        cfg["keyboard"]["mode"] = mode if mode in KEYBOARD_MODES else "static"
        cfg["keyboard"]["color"] = _clean_hex(kb_raw.get("color"), "#00e5ff")
        cfg["keyboard"]["color2"] = _clean_hex(kb_raw.get("color2"), "#7b2fff")
        spd = kb_raw.get("speed", "medium")
        cfg["keyboard"]["speed"] = spd if spd in SPEED_ORDER else "medium"
        keys_raw = kb_raw.get("keys")
        if isinstance(keys_raw, dict):
            cfg["keyboard"]["keys"] = {
                str(int(k)): _clean_hex(v, "#000000")
                for k, v in keys_raw.items()
                if str(k).isdigit()
            }

    ch_raw = raw.get("chassis")
    parts_raw = ch_raw.get("parts") if isinstance(ch_raw, dict) else None
    if isinstance(parts_raw, dict):
        for z in CHASSIS_ZONES:
            pr = parts_raw.get(z.key)
            if not isinstance(pr, dict):
                continue
            dst = cfg["chassis"]["parts"][z.key]
            dst["enabled"] = bool(pr.get("enabled", True))
            mode = pr.get("mode", dst["mode"])
            dst["mode"] = mode if mode in CHASSIS_MODES else "color"
            dst["color"] = _clean_hex(pr.get("color"), "#00e5ff")
            dst["color2"] = _clean_hex(pr.get("color2"), "#7b2fff")
            spd = pr.get("speed", "medium")
            dst["speed"] = spd if spd in SPEED_ORDER else "medium"
            leds_raw = pr.get("leds")
            if isinstance(leds_raw, dict):
                dst["leds"] = {
                    str(int(k)): _clean_hex(v, "#000000")
                    for k, v in leds_raw.items()
                    if str(k).isdigit()
                }

    scenes_raw = raw.get("scenes")
    if isinstance(scenes_raw, dict):
        for name, sc in scenes_raw.items():
            if isinstance(name, str) and name.strip() and isinstance(sc, dict):
                cfg["scenes"][name.strip()] = sc

    return cfg


def load_config() -> dict:
    try:
        with open(CONFIG_PATH, encoding="utf-8") as fh:
            return normalize_config(json.load(fh))
    except (OSError, ValueError):
        return default_config()


def save_config(cfg: dict) -> None:
    os.makedirs(CONFIG_DIR, exist_ok=True)
    tmp = f"{CONFIG_PATH}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(cfg, fh, indent=2)
    os.replace(tmp, CONFIG_PATH)


def apply_solid_color_to_config(cfg: dict, hex_color: str) -> dict:
    c = _clean_hex(hex_color)
    cfg["enabled"] = True
    cfg["keyboard"]["mode"] = "static"
    cfg["keyboard"]["color"] = c
    for z in CHASSIS_ZONES:
        part = cfg["chassis"]["parts"][z.key]
        part["enabled"] = True
        part["mode"] = "color"
        part["color"] = c
    return cfg


def apply_theme_to_config(cfg: dict, theme_id: str) -> dict:
    theme = next((t for t in FULL_THEMES if t["id"] == theme_id), None)
    if not theme:
        raise ValueError(f"Tema sconosciuto: {theme_id}")
    cfg["enabled"] = True
    cfg["keyboard"].update(theme["keyboard"])
    c1, c2 = theme["chassis_colors"]
    cmode = theme["chassis_mode"]
    for z in CHASSIS_ZONES:
        part = cfg["chassis"]["parts"][z.key]
        part["enabled"] = True
        part["color"] = c1
        part["color2"] = c2
        part["speed"] = theme["keyboard"].get("speed", "medium")
        if cmode == "rainbow_wave" and not z.multi_led:
            part["mode"] = "spectrum"
        elif cmode == "gradient" and not z.multi_led:
            part["mode"] = "color"
            part["color"] = c1 if z.key in ("fan1", "logo") else c2
        else:
            part["mode"] = cmode
    return cfg


def save_scene(cfg: dict, name: str) -> None:
    snap = {
        "enabled": cfg["enabled"],
        "brightness": cfg["brightness"],
        "keyboard_brightness": cfg["keyboard_brightness"],
        "chassis_brightness": cfg["chassis_brightness"],
        "link_brightness": cfg["link_brightness"],
        "keyboard": copy.deepcopy(cfg["keyboard"]),
        "chassis": copy.deepcopy(cfg["chassis"]),
    }
    cfg["scenes"][name.strip()] = snap


def load_scene(cfg: dict, name: str) -> bool:
    sc = cfg["scenes"].get(name)
    if not isinstance(sc, dict):
        return False
    merged = copy.deepcopy(cfg)
    for k in ("enabled", "brightness", "keyboard_brightness", "chassis_brightness", "link_brightness", "keyboard", "chassis"):
        if k in sc:
            merged[k] = copy.deepcopy(sc[k])
    clean = normalize_config(merged)
    cfg.update(clean)
    return True
