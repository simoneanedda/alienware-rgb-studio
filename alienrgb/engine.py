"""Lighting engine: translates configuration into synchronized hardware commands."""

from __future__ import annotations

from .aa16250 import (
    ALL_CHASSIS_LEDS,
    ALL_KB_LEDS,
    AURORA_PALETTE,
    CHASSIS_ZONES,
    KB_TOTAL_UNITS,
    KEY_LAYOUTS,
    build_chassis_part_groups,
    hex_to_rgb,
    lerp_rgb,
    sample_palette,
)
from .hardware import (
    DarfonKeyboard,
    DeviceNotFound,
    ELCController,
    KB_COLUMNS,
    KB_HW_EFFECTS,
    RGB,
    device_lock,
)


def compute_keyboard_led_map(cfg: dict) -> dict[int, RGB]:
    """Compute per-LED RGB map for software keyboard modes (gradient, aurora, per_key, static preview)."""
    kb = cfg["keyboard"]
    mode = kb.get("mode", "static")
    c1 = hex_to_rgb(kb.get("color", "#00e5ff"))
    c2 = hex_to_rgb(kb.get("color2", "#7b2fff"))
    layout_name = cfg.get("keyboard_layout", "ansi")
    caps = KEY_LAYOUTS.get(layout_name, KEY_LAYOUTS["ansi"])

    # Compute x-position 0..1 for every LED
    led_pos: dict[int, float] = {}
    for k in caps:
        pos = (k.x + k.width * 0.5) / KB_TOTAL_UNITS
        for lid in k.leds:
            led_pos[lid] = pos
    for lid in ALL_KB_LEDS:
        led_pos.setdefault(lid, (lid % KB_COLUMNS) / max(1, KB_COLUMNS - 1))

    if mode == "off":
        return {lid: (0, 0, 0) for lid in ALL_KB_LEDS}

    if mode == "gradient":
        return {lid: lerp_rgb(c1, c2, led_pos[lid]) for lid in ALL_KB_LEDS}

    if mode == "aurora":
        return {lid: sample_palette(AURORA_PALETTE, led_pos[lid]) for lid in ALL_KB_LEDS}

    if mode == "per_key":
        raw_keys = kb.get("keys", {})
        out: dict[int, RGB] = {}
        for lid in ALL_KB_LEDS:
            hx = raw_keys.get(str(lid))
            out[lid] = hex_to_rgb(hx) if hx else c1
        return out

    return {lid: c1 for lid in ALL_KB_LEDS}


def apply_keyboard(cfg: dict) -> None:
    kb_cfg = cfg["keyboard"]
    enabled = bool(cfg.get("enabled", True))
    mode = kb_cfg.get("mode", "static")
    if cfg.get("link_brightness", True):
        brightness = int(cfg.get("brightness", 100))
    else:
        brightness = int(cfg.get("keyboard_brightness", 100))
    if not enabled or mode == "off":
        brightness = 0

    c1 = hex_to_rgb(kb_cfg.get("color", "#00e5ff"))
    c2 = hex_to_rgb(kb_cfg.get("color2", "#7b2fff"))
    speed = kb_cfg.get("speed", "medium")

    with DarfonKeyboard() as board:
        if brightness == 0:
            board.set_effect("static", "medium", (0, 0, 0), 0)
        elif mode in ("gradient", "aurora", "per_key"):
            colors = compute_keyboard_led_map(cfg)
            board.set_colors(colors, brightness)
        elif mode in KB_HW_EFFECTS:
            board.set_effect(mode, speed, c1, brightness, c2)
        else:
            board.set_effect("static", speed, c1, brightness, c2)


def apply_chassis(cfg: dict) -> None:
    enabled = bool(cfg.get("enabled", True))
    if cfg.get("link_brightness", True):
        brightness = int(cfg.get("brightness", 100))
    else:
        brightness = int(cfg.get("chassis_brightness", 100))
    if not enabled:
        brightness = 0

    parts = cfg["chassis"]["parts"]
    groups = []
    controlled_leds: list[int] = []

    for z in CHASSIS_ZONES:
        p = parts.get(z.key, {})
        part_enabled = bool(p.get("enabled", True))
        mode = p.get("mode", "color")
        if z.is_power and mode == "firmware":
            # Leave Power LED (27) to firmware AC/battery indicator
            continue
        controlled_leds.extend(z.leds)
        if not part_enabled or brightness == 0:
            eff_mode = "off"
        else:
            eff_mode = mode
        c1 = hex_to_rgb(p.get("color", "#00e5ff"))
        c2 = hex_to_rgb(p.get("color2", "#7b2fff"))
        speed = p.get("speed", "medium")
        per_led = {int(k): hex_to_rgb(v) for k, v in p.get("leds", {}).items() if str(k).isdigit()}
        groups.extend(build_chassis_part_groups(z.key, eff_mode, c1, c2, speed, per_led))

    with ELCController() as ctrl:
        if groups:
            ctrl.play(groups)
        if controlled_leds:
            ctrl.set_brightness(brightness if enabled else 0, controlled_leds)


def apply_all(cfg: dict, target: str = "all") -> list[str]:
    """Apply lighting to 'all', 'keyboard', or 'chassis'. Returns list of error strings."""
    errors: list[str] = []
    missing = 0
    targets = []
    if target in ("all", "keyboard"):
        targets.append(("Tastiera", apply_keyboard))
    if target in ("all", "chassis"):
        targets.append(("Chassis", apply_chassis))

    with device_lock():
        for name, fn in targets:
            try:
                fn(cfg)
            except DeviceNotFound:
                missing += 1
            except Exception as err:
                errors.append(f"{name}: {err}")

    if missing == len(targets) and targets:
        errors.append("Nessun controller RGB trovato.")
    return errors


def apply_power_button_persistent(ac_hex: str, dc_hex: str | None = None) -> list[str]:
    """Write Power Button (LED 27) color to hardware AC/Battery slots (0x5B..0x60)."""
    ac = hex_to_rgb(ac_hex)
    dc = hex_to_rgb(dc_hex) if dc_hex else ac
    with device_lock():
        try:
            with ELCController() as ctrl:
                ctrl.set_power_button_states(27, ac, dc)
            return []
        except Exception as err:
            return [f"Tasto Power: {err}"]


def restore_factory_power_button() -> list[str]:
    """Restore Dell's factory Cyan/Amber AC/Battery states on Power Button (LED 27)."""
    with device_lock():
        try:
            with ELCController() as ctrl:
                ctrl.restore_factory_power_button(27)
            return []
        except Exception as err:
            return [f"Tasto Power: {err}"]


def probe_hardware() -> dict:
    """Return read-only hardware diagnostics for both controllers."""
    out: dict = {"chassis": None, "keyboard": None, "errors": []}
    with device_lock():
        try:
            with ELCController() as ctrl:
                fw = ctrl.firmware()
                plat, zones = ctrl.configuration()
                out["chassis"] = {
                    "path": ctrl.dev.path,
                    "vid": "187c",
                    "pid": f"{ctrl.product:04x}",
                    "firmware": fw,
                    "platform": f"0x{plat:04x}",
                    "zones": zones,
                }
        except Exception as err:
            out["errors"].append(f"Chassis (AW-ELC): {err}")
        try:
            with DarfonKeyboard() as kb:
                st = kb.status()
                out["keyboard"] = {
                    "path": kb.dev.path,
                    "vid": "0d62",
                    "pid": f"{kb.product:04x}",
                    "mode": f"0x{st:02x}",
                }
        except Exception as err:
            out["errors"].append(f"Tastiera (Darfon): {err}")
    return out
