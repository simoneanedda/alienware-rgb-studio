"""Native GTK 4 + Libadwaita + Cairo GUI for Alienware RGB Studio (Alienware 16 Area-51 AA16250)."""

from __future__ import annotations

import colorsys
import copy
import math
import os
import sys
import threading
import time

import cairo
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("Gdk", "4.0")
gi.require_version("Graphene", "1.0")

from gi.repository import Adw, Gdk, Gio, GLib, Graphene, Gtk

from . import APP_ID, APP_NAME, __version__
from .aa16250 import (
    ALL_KB_LEDS,
    AURORA_PALETTE,
    CHASSIS_LED_NAMES,
    CHASSIS_LED_POS,
    CHASSIS_MODES,
    CHASSIS_ZONE_MAP,
    CHASSIS_ZONES,
    DATA_DIR,
    FULL_THEMES,
    KB_TOTAL_UNITS,
    KEY_GROUPS,
    KEY_LAYOUTS,
    KEYBOARD_MODES,
    QUICK_COLORS,
    SPEED_LABELS,
    SPEED_ORDER,
    hex_to_rgb,
    lerp_rgb,
    rgb_to_hex,
    sample_palette,
)
from .config import (
    apply_solid_color_to_config,
    apply_theme_to_config,
    default_config,
    load_config,
    load_scene,
    save_config,
    save_scene,
)
from .engine import (
    apply_all,
    apply_power_button_persistent,
    compute_keyboard_led_map,
    probe_hardware,
    restore_factory_power_button,
)
from .firmware import (
    TP_MODES,
    get_bios_info,
    probe_touchpad_backlight,
    quick_touchpad_backlight_info,
    set_touchpad_backlight,
)
from .hardware import RGB, system_info

CSS = """
window {
    background-color: #0b0e14;
}
headerbar {
    background-color: #080a0f;
    border-bottom: 1px solid #1b2230;
}
.card-panel {
    background-color: #121722;
    border: 1px solid #1e2736;
    border-radius: 14px;
    padding: 14px;
}
.hero-card {
    background: linear-gradient(135deg, #101827 0%, #131c2e 60%, #10202b 100%);
    border: 1px solid #1f3348;
    border-radius: 16px;
    padding: 16px;
}
.section-title {
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 1.2px;
    color: #00d8f5;
}
.title-large {
    font-size: 18px;
    font-weight: 700;
    color: #eef3fa;
}
.muted {
    color: #8a95a8;
    font-size: 12px;
}
.status-pill {
    padding: 4px 10px;
    border-radius: 999px;
    font-size: 11px;
    font-weight: 600;
    background-color: #15222c;
    color: #00e5ff;
    border: 1px solid #1c3d4f;
}
.status-pill-busy {
    background-color: #241d10;
    color: #ffbd45;
    border-color: #4f3a18;
}
.status-pill-err {
    background-color: #2c1418;
    color: #ff6b78;
    border-color: #5a222b;
}
.swatch-btn {
    min-width: 28px;
    min-height: 28px;
    padding: 0;
    border-radius: 8px;
    border: 1px solid rgba(255, 255, 255, 0.22);
}
.swatch-btn:hover {
    border: 2px solid #ffffff;
}
.theme-card {
    background-color: #161d2b;
    border: 1px solid #243045;
    border-radius: 12px;
    padding: 10px 12px;
}
.theme-card:hover {
    background-color: #1b2537;
    border-color: #00d8f5;
}
.zone-btn {
    background-color: #161c28;
    border: 1px solid #232d3f;
    border-radius: 10px;
    padding: 8px 12px;
}
.zone-btn:hover {
    border-color: #3a5270;
}
.zone-btn-selected {
    background-color: #112433;
    border: 1px solid #00e5ff;
}
.power-on-btn {
    background-color: #006a7a;
    color: #ffffff;
    border: 1px solid #00e5ff;
    font-weight: 700;
}
.power-off-btn {
    background-color: #222834;
    color: #9ba5b5;
    border: 1px solid #333d4f;
    font-weight: 600;
}
.canvas-frame {
    background: linear-gradient(180deg, #0d121b 0%, #090c12 100%);
    border: 1px solid #1e2736;
    border-radius: 14px;
}
"""


def _rgba_from_hex(hex_str: str) -> Gdk.RGBA:
    rgba = Gdk.RGBA()
    if not rgba.parse(hex_str):
        rgba.parse("#00e5ff")
    return rgba


def _hex_from_rgba(rgba: Gdk.RGBA) -> str:
    r = max(0, min(255, round(rgba.red * 255)))
    g = max(0, min(255, round(rgba.green * 255)))
    b = max(0, min(255, round(rgba.blue * 255)))
    return f"#{r:02x}{g:02x}{b:02x}"


def _preview_color(mode: str, c1: RGB, c2: RGB, pos: float, phase: float, brightness: float) -> tuple[float, float, float]:
    """Compute live animated preview RGB (0..1 floats) for any effect."""
    if mode == "off" or brightness <= 0.0:
        return (0.0, 0.0, 0.0)
    if mode == "firmware":
        rgb = (0, 240, 240)
    elif mode in ("rainbow_wave",):
        r, g, b = colorsys.hsv_to_rgb((phase + pos) % 1.0, 1.0, 1.0)
        rgb = (int(r * 255), int(g * 255), int(b * 255))
    elif mode == "spectrum":
        r, g, b = colorsys.hsv_to_rgb(phase % 1.0, 1.0, 1.0)
        rgb = (int(r * 255), int(g * 255), int(b * 255))
    elif mode == "aurora":
        rgb = sample_palette(AURORA_PALETTE, (pos * 0.8 + phase) % 1.0)
    elif mode == "breathing":
        w = 0.5 - 0.5 * math.cos(2.0 * math.pi * phase)
        rgb = lerp_rgb((0, 0, 0), c1, w)
    elif mode == "morph":
        w = 0.5 - 0.5 * math.cos(2.0 * math.pi * phase)
        rgb = lerp_rgb(c1, c2, w)
    elif mode == "pulse":
        rgb = c1 if (phase * 2.0) % 1.0 < 0.5 else (0, 0, 0)
    elif mode == "mix_pulse":
        rgb = c1 if (phase * 2.0) % 1.0 < 0.5 else c2
    elif mode == "scanner":
        head = 1.0 - abs(2.0 * phase - 1.0)
        dist = abs(pos - head)
        rgb = lerp_rgb(c1, (0, 0, 0), min(1.0, dist * 4.5))
    elif mode == "color_wave":
        w = 0.5 + 0.5 * math.cos(2.0 * math.pi * (pos - phase))
        rgb = lerp_rgb((0, 0, 0), c1, w)
    elif mode == "gradient":
        rgb = lerp_rgb(c1, c2, pos)
    else:
        rgb = c1
    scale = 0.22 + 0.78 * brightness
    return (rgb[0] / 255.0 * scale, rgb[1] / 255.0 * scale, rgb[2] / 255.0 * scale)


def _rounded_rect(cr, x: float, y: float, w: float, h: float, r: float) -> None:
    r = min(r, w / 2.0, h / 2.0)
    cr.new_sub_path()
    cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
    cr.close_path()


def _draw_key_glyph(cr, label: str, x: float, y: float, w: float, h: float) -> bool:
    """Draw crisp vector arrows/return glyph so Cairo toy font never renders tofu boxes."""
    cx = x + w / 2.0
    cy = y + h / 2.0
    s = min(w, h) * 0.24
    cr.save()
    cr.set_line_width(max(1.4, s * 0.22))
    cr.set_line_cap(cairo.LINE_CAP_ROUND)
    cr.set_line_join(cairo.LINE_JOIN_ROUND)
    cr.new_path()
    if label == "↑":
        cr.move_to(cx, cy + s)
        cr.line_to(cx, cy - s)
        cr.move_to(cx - s * 0.72, cy - s * 0.22)
        cr.line_to(cx, cy - s)
        cr.line_to(cx + s * 0.72, cy - s * 0.22)
    elif label == "↓":
        cr.move_to(cx, cy - s)
        cr.line_to(cx, cy + s)
        cr.move_to(cx - s * 0.72, cy + s * 0.22)
        cr.line_to(cx, cy + s)
        cr.line_to(cx + s * 0.72, cy + s * 0.22)
    elif label == "←":
        cr.move_to(cx + s, cy)
        cr.line_to(cx - s, cy)
        cr.move_to(cx - s * 0.22, cy - s * 0.72)
        cr.line_to(cx - s, cy)
        cr.line_to(cx - s * 0.22, cy + s * 0.72)
    elif label == "→":
        cr.move_to(cx - s, cy)
        cr.line_to(cx + s, cy)
        cr.move_to(cx + s * 0.22, cy - s * 0.72)
        cr.line_to(cx + s, cy)
        cr.line_to(cx + s * 0.22, cy + s * 0.72)
    elif label == "↵":
        cr.move_to(cx + s * 0.8, cy - s * 0.65)
        cr.line_to(cx + s * 0.8, cy + s * 0.25)
        cr.line_to(cx - s * 0.8, cy + s * 0.25)
        cr.move_to(cx - s * 0.25, cy - s * 0.30)
        cr.line_to(cx - s * 0.8, cy + s * 0.25)
        cr.line_to(cx - s * 0.25, cy + s * 0.80)
    else:
        cr.restore()
        return False
    cr.stroke()
    cr.restore()
    return True


def _draw_alien_head(cr, cx: float, cy: float, size: float, r: float, g: float, b: float, glow: bool = True) -> None:
    """Draw stylized Alienware Alienhead silhouette."""
    def _path():
        s = size
        cr.new_path()
        cr.move_to(cx, cy - s * 0.56)
        cr.curve_to(cx + s * 0.48, cy - s * 0.56, cx + s * 0.56, cy - s * 0.08, cx + s * 0.40, cy + s * 0.22)
        cr.curve_to(cx + s * 0.28, cy + s * 0.46, cx + s * 0.12, cy + s * 0.60, cx, cy + s * 0.60)
        cr.curve_to(cx - s * 0.12, cy + s * 0.60, cx - s * 0.28, cy + s * 0.46, cx - s * 0.40, cy + s * 0.22)
        cr.curve_to(cx - s * 0.56, cy - s * 0.08, cx - s * 0.48, cy - s * 0.56, cx, cy - s * 0.56)
        cr.close_path()

    lit = (r + g + b) > 0.04
    if glow and lit:
        for mul, alpha in ((1.35, 0.14), (1.16, 0.28)):
            cr.save()
            cr.translate(cx, cy)
            cr.scale(mul, mul)
            cr.translate(-cx, -cy)
            _path()
            cr.set_source_rgba(r, g, b, alpha)
            cr.fill()
            cr.restore()

    _path()
    cr.set_source_rgba(r if lit else 0.18, g if lit else 0.21, b if lit else 0.26, 1.0)
    cr.fill()

    # Slanted eyes cutout
    for sign in (-1, 1):
        cr.new_path()
        cr.move_to(cx + sign * size * 0.08, cy + size * 0.14)
        cr.curve_to(
            cx + sign * size * 0.14, cy - size * 0.02,
            cx + sign * size * 0.32, cy - size * 0.16,
            cx + sign * size * 0.37, cy - size * 0.08,
        )
        cr.curve_to(
            cx + sign * size * 0.36, cy + size * 0.10,
            cx + sign * size * 0.20, cy + size * 0.20,
            cx + sign * size * 0.08, cy + size * 0.14,
        )
        cr.close_path()
        cr.set_source_rgb(0.05, 0.07, 0.10)
        cr.fill()


# ---------------------------------------------------------------------------
# Background Hardware Apply Worker (debounced, thread-safe, never blocks UI)
# ---------------------------------------------------------------------------

class HardwareWorker:
    def __init__(self, on_status) -> None:
        self._on_status = on_status
        self._lock = threading.Lock()
        self._event = threading.Event()
        self._pending: tuple[dict, str] | None = None
        self._special_fn = None
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def submit(self, cfg: dict, target: str = "all") -> None:
        snap = copy.deepcopy(cfg)
        with self._lock:
            if self._pending is not None and self._pending[1] != target:
                target = "all"
            self._pending = (snap, target)
        self._event.set()

    def submit_task(self, label: str, fn) -> None:
        with self._lock:
            self._special_fn = (label, fn)
        self._event.set()

    def _loop(self) -> None:
        while True:
            self._event.wait()
            self._event.clear()

            while True:
                with self._lock:
                    special = self._special_fn
                    self._special_fn = None
                    job = self._pending
                    self._pending = None

                if special is not None:
                    label, fn = special
                    GLib.idle_add(self._on_status, "busy", f"{label}...")
                    try:
                        errs = fn()
                    except Exception as err:
                        errs = [str(err)]
                    if errs:
                        GLib.idle_add(self._on_status, "error", " • ".join(errs))
                    else:
                        GLib.idle_add(self._on_status, "ok", f"{label} done")
                    continue

                if job is None:
                    break

                cfg, target = job
                GLib.idle_add(self._on_status, "busy", "Applying to LEDs...")
                try:
                    errs = apply_all(cfg, target=target)
                except Exception as err:
                    errs = [str(err)]
                if errs:
                    GLib.idle_add(self._on_status, "error", " • ".join(errs))
                else:
                    GLib.idle_add(self._on_status, "ok", "Synced")


# ---------------------------------------------------------------------------
# Pure pycairo GTK4 Canvas Widget (works without python3-gi-cairo)
# ---------------------------------------------------------------------------

_CAIRO_MEM_FMT = (
    Gdk.MemoryFormat.B8G8R8A8_PREMULTIPLIED
    if sys.byteorder == "little"
    else Gdk.MemoryFormat.A8R8G8B8_PREMULTIPLIED
)


class CairoCanvas(Gtk.Widget):
    """GTK4 custom drawing widget backed by pycairo ImageSurface + Gdk.MemoryTexture."""

    def __init__(self, height: int) -> None:
        super().__init__()
        self.set_size_request(320, height)
        self.set_hexpand(True)
        self.set_vexpand(False)
        self.set_overflow(Gtk.Overflow.HIDDEN)
        self.add_css_class("canvas-frame")
        self._surf: cairo.ImageSurface | None = None
        self._surf_key: tuple[int, int, int] = (0, 0, 0)

    def _draw(self, cr: cairo.Context, width: int, height: int) -> None:
        pass

    def do_snapshot(self, snapshot: Gtk.Snapshot) -> None:
        w = self.get_width()
        h = self.get_height()
        if w <= 1 or h <= 1:
            return
        scale = max(1, int(self.get_scale_factor()))
        key = (w, h, scale)
        if self._surf is None or self._surf_key != key:
            self._surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, w * scale, h * scale)
            self._surf.set_device_scale(scale, scale)
            self._surf_key = key
        surf = self._surf
        cr = cairo.Context(surf)
        cr.save()
        cr.set_operator(cairo.OPERATOR_CLEAR)
        cr.paint()
        cr.restore()
        self._draw(cr, w, h)
        surf.flush()
        tex = Gdk.MemoryTexture.new(
            w * scale,
            h * scale,
            _CAIRO_MEM_FMT,
            GLib.Bytes.new(bytes(surf.get_data())),
            surf.get_stride(),
        )
        snapshot.append_texture(tex, Graphene.Rect().init(0.0, 0.0, float(w), float(h)))


# ---------------------------------------------------------------------------
# Interactive Keyboard Canvas (Cairo)
# ---------------------------------------------------------------------------

class KeyboardCanvas(CairoCanvas):
    def __init__(self, app_win: "MainWindow") -> None:
        super().__init__(height=275)
        self.win = app_win

        self._rects: list[tuple[float, float, float, float, object]] = []
        self._hover_key: str | None = None
        self._drag_button: int = 0
        self._drag_start_x = 0.0
        self._drag_start_y = 0.0
        self._last_painted: str | None = None
        self._t0 = time.monotonic()

        click = Gtk.GestureClick()
        click.set_button(0)  # all buttons (left = paint, right = turn off)
        click.connect("pressed", self._on_pressed)
        self.add_controller(click)

        drag = Gtk.GestureDrag()
        drag.set_button(0)
        drag.connect("drag-begin", self._on_drag_begin)
        drag.connect("drag-update", self._on_drag_update)
        drag.connect("drag-end", self._on_drag_end)
        self.add_controller(drag)

        motion = Gtk.EventControllerMotion()
        motion.connect("motion", self._on_motion)
        motion.connect("leave", self._on_leave)
        self.add_controller(motion)

    def _hit_test(self, x: float, y: float):
        for rx, ry, rw, rh, cap in self._rects:
            if rx <= x <= rx + rw and ry <= y <= ry + rh:
                return cap
        return None

    def _paint_cap(self, cap, erase: bool) -> None:
        if cap is None:
            return
        kb = self.win.cfg["keyboard"]
        if kb["mode"] != "per_key":
            # Auto-switch into per-key mode seeded with current keyboard colors!
            current = compute_keyboard_led_map(self.win.cfg)
            kb["keys"] = {str(lid): rgb_to_hex(rgb) for lid, rgb in current.items()}
            kb["mode"] = "per_key"
            self.win.sync_keyboard_controls()
        color = "#000000" if erase else self.win.kb_brush_color
        changed = False
        for lid in cap.leds:
            if kb["keys"].get(str(lid)) != color:
                kb["keys"][str(lid)] = color
                changed = True
        if changed:
            self.queue_draw()
            self.win.schedule_apply("keyboard")

    def _on_pressed(self, gesture, _n_press, x, y) -> None:
        btn = gesture.get_current_button()
        if btn not in (1, 3):
            return
        cap = self._hit_test(x, y)
        if cap:
            self._last_painted = cap.key_id
            self._paint_cap(cap, erase=(btn == 3))

    def _on_drag_begin(self, gesture, x, y) -> None:
        self._drag_button = gesture.get_current_button()
        self._drag_start_x = x
        self._drag_start_y = y

    def _on_drag_update(self, _gesture, ox, oy) -> None:
        if self._drag_button not in (1, 3):
            return
        cap = self._hit_test(self._drag_start_x + ox, self._drag_start_y + oy)
        if cap and cap.key_id != self._last_painted:
            self._last_painted = cap.key_id
            self._paint_cap(cap, erase=(self._drag_button == 3))

    def _on_drag_end(self, *_args) -> None:
        self._drag_button = 0
        self._last_painted = None

    def _on_motion(self, _ctrl, x, y) -> None:
        cap = self._hit_test(x, y)
        new_id = cap.key_id if cap else None
        if new_id != self._hover_key:
            self._hover_key = new_id
            if cap:
                led_str = ", ".join(str(i) for i in cap.leds)
                self.set_tooltip_text(f"Key {cap.label} (LED: {led_str}) — Left-click: paint • Right-click: turn off")
            else:
                self.set_tooltip_text(None)
            self.queue_draw()

    def _on_leave(self, *_args) -> None:
        if self._hover_key is not None:
            self._hover_key = None
            self.queue_draw()

    def _draw(self, cr: cairo.Context, width: int, height: int) -> None:
        cfg = self.win.cfg
        kb = cfg["keyboard"]
        mode = kb["mode"]
        layout_name = cfg.get("keyboard_layout", "ansi")
        caps = KEY_LAYOUTS.get(layout_name, KEY_LAYOUTS["ansi"])

        if cfg["enabled"]:
            br = (cfg["brightness"] if cfg["link_brightness"] else cfg["keyboard_brightness"]) / 100.0
        else:
            br = 0.0

        c1 = hex_to_rgb(kb["color"])
        c2 = hex_to_rgb(kb["color2"])
        spd_period = {"slow": 5.5, "medium": 3.0, "fast": 1.4}.get(kb.get("speed", "medium"), 3.0)
        phase = ((time.monotonic() - self._t0) / spd_period) % 1.0
        static_map = compute_keyboard_led_map(cfg) if mode in ("per_key", "gradient", "aurora", "static", "off") else {}

        pad_x = 18.0
        pad_y = 16.0
        avail_w = max(200.0, width - 2 * pad_x)
        avail_h = max(140.0, height - 2 * pad_y)
        unit = min(avail_w / KB_TOTAL_UNITS, avail_h / 6.15)
        board_w = unit * KB_TOTAL_UNITS
        board_h = unit * 6.0
        ox = (width - board_w) / 2.0
        oy = (height - board_h) / 2.0

        # Subtle keyboard deck tray
        _rounded_rect(cr, ox - 8, oy - 8, board_w + 16, board_h + 16, 12)
        cr.set_source_rgb(0.055, 0.070, 0.098)
        cr.fill_preserve()
        cr.set_source_rgb(0.14, 0.19, 0.26)
        cr.set_line_width(1.2)
        cr.stroke()

        self._rects = []
        gap = max(2.2, unit * 0.075)
        cr.select_font_face("Sans", 0, 1)

        for cap in caps:
            x = ox + cap.x * unit + gap
            y = oy + cap.row * unit + gap
            w = cap.width * unit - 2 * gap
            h = unit - 2 * gap
            self._rects.append((x, y, w, h, cap))

            pos = (cap.x + cap.width * 0.5) / KB_TOTAL_UNITS
            if mode in ("per_key", "gradient", "aurora", "static", "off"):
                rgb = static_map.get(cap.leds[0], (0, 0, 0))
                if br <= 0.0 or rgb == (0, 0, 0):
                    r, g, b = 0.0, 0.0, 0.0
                else:
                    sc = 0.25 + 0.75 * br
                    r, g, b = rgb[0] / 255.0 * sc, rgb[1] / 255.0 * sc, rgb[2] / 255.0 * sc
            else:
                r, g, b = _preview_color(mode, c1, c2, pos, phase, br)

            lit = (r + g + b) > 0.04
            hovered = cap.key_id == self._hover_key

            # Soft outer underglow
            if lit:
                _rounded_rect(cr, x - 1.5, y - 1.5, w + 3.0, h + 3.0, 7.5)
                cr.set_source_rgba(r, g, b, 0.22)
                cr.fill()

            # Keycap body
            _rounded_rect(cr, x, y, w, h, 6.0)
            if lit:
                cr.set_source_rgba(0.07 + r * 0.22, 0.09 + g * 0.22, 0.12 + b * 0.22, 1.0)
            else:
                cr.set_source_rgb(0.085, 0.10, 0.13)
            cr.fill_preserve()

            # Border
            if hovered:
                cr.set_source_rgb(1.0, 1.0, 1.0)
                cr.set_line_width(2.0)
            elif lit:
                cr.set_source_rgba(r, g, b, 0.92)
                cr.set_line_width(1.4)
            else:
                cr.set_source_rgb(0.18, 0.22, 0.29)
                cr.set_line_width(1.0)
            cr.stroke()

            # Key legend
            if lit:
                cr.set_source_rgba(min(1.0, r * 0.6 + 0.45), min(1.0, g * 0.6 + 0.45), min(1.0, b * 0.6 + 0.45), 1.0)
            else:
                cr.set_source_rgb(0.45, 0.50, 0.58)
            if not _draw_key_glyph(cr, cap.label, x, y, w, h):
                fsize = max(8.5, min(12.5, unit * (0.27 if len(cap.label) <= 2 else 0.21)))
                cr.set_font_size(fsize)
                ext = cr.text_extents(cap.label)
                tx = x + (w - ext.width) / 2.0 - ext.x_bearing
                ty = y + (h - ext.height) / 2.0 - ext.y_bearing
                cr.move_to(tx, ty)
                cr.show_text(cap.label)


# ---------------------------------------------------------------------------
# Interactive Alienware 16 Area-51 Chassis Visualizer (41 LEDs, Cairo)
# ---------------------------------------------------------------------------

class ChassisCanvas(CairoCanvas):
    def __init__(self, app_win: "MainWindow") -> None:
        super().__init__(height=290)
        self.win = app_win

        self._zone_hits: list[tuple[float, float, float, float, str]] = []
        self._led_hits: list[tuple[float, float, float, float, str, int]] = []
        self._hover_led: int | None = None
        self._drag_button = 0
        self._drag_sx = 0.0
        self._drag_sy = 0.0
        self._last_led: int | None = None
        self._t0 = time.monotonic()

        click = Gtk.GestureClick()
        click.set_button(0)
        click.connect("pressed", self._on_pressed)
        self.add_controller(click)

        drag = Gtk.GestureDrag()
        drag.set_button(0)
        drag.connect("drag-begin", self._on_drag_begin)
        drag.connect("drag-update", self._on_drag_update)
        drag.connect("drag-end", self._on_drag_end)
        self.add_controller(drag)

        motion = Gtk.EventControllerMotion()
        motion.connect("motion", self._on_motion)
        motion.connect("leave", self._on_leave)
        self.add_controller(motion)

    def _hit_led(self, x: float, y: float):
        for rx, ry, rw, rh, zkey, lid in self._led_hits:
            if rx <= x <= rx + rw and ry <= y <= ry + rh:
                return zkey, lid
        return None, None

    def _hit_zone(self, x: float, y: float) -> str | None:
        for rx, ry, rw, rh, zkey in reversed(self._zone_hits):
            if rx <= x <= rx + rw and ry <= y <= ry + rh:
                return zkey
        return None

    def _paint_led(self, zkey: str, lid: int, erase: bool) -> None:
        part = self.win.cfg["chassis"]["parts"][zkey]
        zdef = CHASSIS_ZONE_MAP[zkey]
        if not zdef.multi_led:
            return
        if part["mode"] != "per_led":
            # Seed per-LED map from current zone colors
            c1 = hex_to_rgb(part["color"])
            c2 = hex_to_rgb(part["color2"])
            n = len(zdef.leds)
            seeded = {}
            for i, led_id in enumerate(zdef.leds):
                t = i / max(1, n - 1)
                if part["mode"] == "gradient":
                    seeded[str(led_id)] = rgb_to_hex(lerp_rgb(c1, c2, t))
                elif part["mode"] == "aurora":
                    seeded[str(led_id)] = rgb_to_hex(sample_palette(AURORA_PALETTE, t))
                else:
                    seeded[str(led_id)] = part["color"]
            part["leds"] = seeded
            part["mode"] = "per_led"
            self.win.sync_chassis_inspector()
        part["enabled"] = True
        color = "#000000" if erase else self.win.chassis_brush_color
        if part["leds"].get(str(lid)) != color:
            part["leds"][str(lid)] = color
            self.queue_draw()
            self.win.schedule_apply("chassis")

    def _on_pressed(self, gesture, _n_press, x, y) -> None:
        btn = gesture.get_current_button()
        if btn not in (1, 3):
            return
        zkey, lid = self._hit_led(x, y)
        if zkey is not None and lid is not None:
            if zkey != self.win.selected_zone:
                self.win.select_chassis_zone(zkey)
                # Only paint immediately if already in per_led mode; otherwise click selects zone first
                if self.win.cfg["chassis"]["parts"][zkey]["mode"] == "per_led":
                    self._last_led = lid
                    self._paint_led(zkey, lid, erase=(btn == 3))
            else:
                if self.win.cfg["chassis"]["parts"][zkey]["mode"] == "per_led" or btn == 3:
                    self._last_led = lid
                    self._paint_led(zkey, lid, erase=(btn == 3))
            return
        hit_z = self._hit_zone(x, y)
        if hit_z:
            self.win.select_chassis_zone(hit_z)

    def _on_drag_begin(self, gesture, x, y) -> None:
        self._drag_button = gesture.get_current_button()
        self._drag_sx = x
        self._drag_sy = y

    def _on_drag_update(self, _gesture, ox, oy) -> None:
        if self._drag_button not in (1, 3):
            return
        zkey, lid = self._hit_led(self._drag_sx + ox, self._drag_sy + oy)
        if zkey and lid is not None and lid != self._last_led:
            if self.win.cfg["chassis"]["parts"][zkey]["mode"] == "per_led":
                self._last_led = lid
                self._paint_led(zkey, lid, erase=(self._drag_button == 3))

    def _on_drag_end(self, *_args) -> None:
        self._drag_button = 0
        self._last_led = None

    def _on_motion(self, _ctrl, x, y) -> None:
        zkey, lid = self._hit_led(x, y)
        if lid != self._hover_led:
            self._hover_led = lid
            if lid is not None:
                self.set_tooltip_text(f"{CHASSIS_LED_NAMES.get(lid, f'LED {lid}')} (ID {lid})")
            else:
                hz = self._hit_zone(x, y)
                self.set_tooltip_text(CHASSIS_ZONE_MAP[hz].title if hz else None)
            self.queue_draw()

    def _on_leave(self, *_args) -> None:
        if self._hover_led is not None:
            self._hover_led = None
            self.queue_draw()

    def _led_rgb(self, zkey: str, lid: int, idx_in_zone: int, total_in_zone: int, br: float, now: float) -> tuple[float, float, float]:
        part = self.win.cfg["chassis"]["parts"][zkey]
        if not part.get("enabled", True) or br <= 0.0:
            return (0.0, 0.0, 0.0)
        mode = part.get("mode", "color")
        if mode == "per_led":
            hx = part.get("leds", {}).get(str(lid), part["color"])
            rgb = hex_to_rgb(hx)
            if rgb == (0, 0, 0):
                return (0.0, 0.0, 0.0)
            sc = 0.25 + 0.75 * br
            return (rgb[0] / 255.0 * sc, rgb[1] / 255.0 * sc, rgb[2] / 255.0 * sc)
        c1 = hex_to_rgb(part["color"])
        c2 = hex_to_rgb(part["color2"])
        period = {"slow": 5.5, "medium": 3.0, "fast": 1.4}.get(part.get("speed", "medium"), 3.0)
        phase = ((now - self._t0) / period) % 1.0
        pos = idx_in_zone / max(1, total_in_zone - 1) if total_in_zone > 1 else CHASSIS_LED_POS.get(lid, 0.5)
        return _preview_color(mode, c1, c2, pos, phase, br)

    def _draw(self, cr: cairo.Context, width: int, height: int) -> None:
        cfg = self.win.cfg
        br = ((cfg["brightness"] if cfg["link_brightness"] else cfg["chassis_brightness"]) / 100.0) if cfg["enabled"] else 0.0
        now = time.monotonic()
        sel = self.win.selected_zone

        self._zone_hits = []
        self._led_hits = []

        # Layout: Top strip = Rear Thermal Shelf (27 LEDs) + Lid Logo on left card;
        # Bottom deck = Fan 1 (left), Fan 2 (right), Power button (top-right), Touchpad (10 LEDs, bottom center)
        margin = 16.0
        deck_w = min(width - 2 * margin, 740.0)
        deck_h = height - 2 * margin
        ox = (width - deck_w) / 2.0
        oy = margin

        # Chassis body outline
        _rounded_rect(cr, ox, oy, deck_w, deck_h, 18)
        cr.set_source_rgb(0.065, 0.082, 0.115)
        cr.fill_preserve()
        cr.set_source_rgb(0.17, 0.22, 0.30)
        cr.set_line_width(1.5)
        cr.stroke()

        # --- 1. Rear Thermal Shelf (27 LEDs: 0..26) ---
        shelf_x = ox + deck_w * 0.06
        shelf_w = deck_w * 0.88
        shelf_y = oy + 14.0
        shelf_h = 34.0
        self._zone_hits.append((shelf_x - 6, shelf_y - 6, shelf_w + 12, shelf_h + 18, "shelf"))

        _rounded_rect(cr, shelf_x - 4, shelf_y - 4, shelf_w + 8, shelf_h + 8, 12)
        cr.set_source_rgb(0.04, 0.05, 0.075)
        cr.fill_preserve()
        cr.set_source_rgba(0.0, 0.90, 1.0, 0.95 if sel == "shelf" else 0.22)
        cr.set_line_width(2.0 if sel == "shelf" else 1.0)
        cr.stroke()

        seg_w = shelf_w / 27.0
        for i in range(27):
            r, g, b = self._led_rgb("shelf", i, i, 27, br, now)
            sx = shelf_x + i * seg_w + 1.2
            sw = seg_w - 2.4
            self._led_hits.append((sx, shelf_y, sw, shelf_h, "shelf", i))
            if (r + g + b) > 0.04:
                _rounded_rect(cr, sx - 1, shelf_y - 2, sw + 2, shelf_h + 4, 5)
                cr.set_source_rgba(r, g, b, 0.25)
                cr.fill()
            _rounded_rect(cr, sx, shelf_y + 2, sw, shelf_h - 4, 4)
            cr.set_source_rgb(r if (r + g + b) > 0.02 else 0.12, g if (r + g + b) > 0.02 else 0.14, b if (r + g + b) > 0.02 else 0.18)
            cr.fill()
            if self._hover_led == i:
                _rounded_rect(cr, sx, shelf_y + 2, sw, shelf_h - 4, 4)
                cr.set_source_rgb(1, 1, 1)
                cr.set_line_width(1.5)
                cr.stroke()

        cr.select_font_face("Sans", 0, 1)
        cr.set_font_size(10.5)
        cr.set_source_rgb(0.62, 0.70, 0.80)
        cr.move_to(shelf_x, shelf_y + shelf_h + 15)
        cr.show_text("REAR AURORA LIGHT BAR — 27 LEDs (ID 0–26)")

        # --- Middle row: Fan 1 (Left, ID 30), Alienhead Lid Logo (Center, ID 28), Fan 2 (Right, ID 29), Power (Top-Right, ID 27) ---
        mid_y = shelf_y + shelf_h + 30.0
        mid_h = max(72.0, (deck_h - 140.0) * 0.56)
        cy = mid_y + mid_h * 0.50

        # Fan 1 (ID 30) & Fan 2 (ID 29)
        for zkey, lid, frac_x, label in (
            ("fan1", 30, 0.18, "FAN 1 (LEFT)"),
            ("fan2", 29, 0.78, "FAN 2 (RIGHT)"),
        ):
            fx = ox + deck_w * frac_x
            rad = min(33.0, mid_h * 0.42)
            self._zone_hits.append((fx - rad - 10, cy - rad - 10, (rad + 10) * 2, (rad + 10) * 2 + 16, zkey))
            r, g, b = self._led_rgb(zkey, lid, 0, 1, br, now)
            lit = (r + g + b) > 0.04

            # Selection halo
            if sel == zkey:
                cr.new_path()
                cr.arc(fx, cy, rad + 7, 0, 2 * math.pi)
                cr.set_source_rgba(0.0, 0.90, 1.0, 0.9)
                cr.set_line_width(2.0)
                cr.stroke()

            # Fan glow
            if lit:
                cr.new_path()
                cr.arc(fx, cy, rad + 4, 0, 2 * math.pi)
                cr.set_source_rgba(r, g, b, 0.22)
                cr.fill()

            # Fan housing
            cr.new_path()
            cr.arc(fx, cy, rad, 0, 2 * math.pi)
            cr.set_source_rgb(0.05, 0.065, 0.09)
            cr.fill_preserve()
            cr.set_source_rgb(r if lit else 0.22, g if lit else 0.26, b if lit else 0.34)
            cr.set_line_width(4.2)
            cr.stroke()

            # Stylized fan blades
            cr.save()
            cr.translate(fx, cy)
            for k in range(7):
                ang = k * (2 * math.pi / 7.0) + (now * 0.9 if lit else 0.0)
                cr.move_to(0, 0)
                cr.line_to(math.cos(ang) * (rad - 6), math.sin(ang) * (rad - 6))
            cr.set_source_rgba(r if lit else 0.26, g if lit else 0.30, b if lit else 0.38, 0.65)
            cr.set_line_width(2.0)
            cr.stroke()
            cr.arc(0, 0, 6.5, 0, 2 * math.pi)
            cr.set_source_rgb(r if lit else 0.22, g if lit else 0.26, b if lit else 0.32)
            cr.fill()
            cr.restore()

            cr.set_font_size(10.0)
            ext = cr.text_extents(label)
            cr.set_source_rgb(0.68, 0.75, 0.85)
            cr.move_to(fx - ext.width / 2.0, cy + rad + 16)
            cr.show_text(label)

        # Alienhead Lid Logo (Center, ID 28)
        lx = ox + deck_w * 0.48
        lrad = min(38.0, mid_h * 0.48)
        self._zone_hits.append((lx - lrad - 12, cy - lrad - 10, (lrad + 12) * 2, (lrad + 10) * 2 + 16, "logo"))
        _rounded_rect(cr, lx - lrad - 10, cy - lrad - 8, (lrad + 10) * 2, (lrad + 8) * 2, 14)
        cr.set_source_rgb(0.05, 0.065, 0.09)
        cr.fill_preserve()
        cr.set_source_rgba(0.0, 0.90, 1.0, 0.95 if sel == "logo" else 0.22)
        cr.set_line_width(2.0 if sel == "logo" else 1.0)
        cr.stroke()
        r, g, b = self._led_rgb("logo", 28, 0, 1, br, now)
        _draw_alien_head(cr, lx, cy, lrad * 1.45, r, g, b)
        cr.set_font_size(10.0)
        lbl = "LID LOGO (ID 28)"
        ext = cr.text_extents(lbl)
        cr.set_source_rgb(0.68, 0.75, 0.85)
        cr.move_to(lx - ext.width / 2.0, cy + lrad + 18)
        cr.show_text(lbl)

        # Power Button (Right edge, ID 27)
        px = ox + deck_w * 0.925
        py = cy
        prad = 20.0
        self._zone_hits.append((px - prad - 8, py - prad - 8, (prad + 8) * 2, (prad + 8) * 2 + 16, "power"))
        cr.new_path()
        cr.arc(px, py, prad + 4, 0, 2 * math.pi)
        cr.set_source_rgb(0.05, 0.065, 0.09)
        cr.fill_preserve()
        cr.set_source_rgba(0.0, 0.90, 1.0, 0.95 if sel == "power" else 0.28)
        cr.set_line_width(2.0 if sel == "power" else 1.0)
        cr.stroke()
        r, g, b = self._led_rgb("power", 27, 0, 1, br, now)
        _draw_alien_head(cr, px, py, prad * 1.35, r, g, b)
        cr.set_font_size(9.5)
        plbl = "POWER"
        ext = cr.text_extents(plbl)
        cr.set_source_rgb(0.68, 0.75, 0.85)
        cr.move_to(px - ext.width / 2.0, py + prad + 16)
        cr.show_text(plbl)

        # --- Bottom Center: Touchpad RGB (10 LEDs: 31..40) ---
        tp_w = deck_w * 0.44
        tp_h = min(68.0, max(48.0, deck_h - (cy + lrad + 42.0)))
        tp_x = ox + (deck_w - tp_w) / 2.0
        tp_y = oy + deck_h - tp_h - 14.0
        self._zone_hits.append((tp_x - 6, tp_y - 6, tp_w + 12, tp_h + 12, "touchpad"))

        _rounded_rect(cr, tp_x - 4, tp_y - 4, tp_w + 8, tp_h + 8, 12)
        cr.set_source_rgb(0.045, 0.06, 0.09)
        cr.fill_preserve()
        cr.set_source_rgba(0.0, 0.90, 1.0, 0.95 if sel == "touchpad" else 0.25)
        cr.set_line_width(2.0 if sel == "touchpad" else 1.0)
        cr.stroke()

        tseg_w = tp_w / 10.0
        for i in range(10):
            lid = 31 + i
            r, g, b = self._led_rgb("touchpad", lid, i, 10, br, now)
            sx = tp_x + i * tseg_w + 1.5
            sw = tseg_w - 3.0
            self._led_hits.append((sx, tp_y, sw, tp_h, "touchpad", lid))
            lit = (r + g + b) > 0.04
            if lit:
                _rounded_rect(cr, sx - 1, tp_y - 1, sw + 2, tp_h + 2, 5)
                cr.set_source_rgba(r, g, b, 0.20)
                cr.fill()
            _rounded_rect(cr, sx, tp_y + 2, sw, tp_h - 4, 5)
            cr.set_source_rgba(r if lit else 0.11, g if lit else 0.13, b if lit else 0.17, 0.85 if lit else 1.0)
            cr.fill()
            if self._hover_led == lid:
                _rounded_rect(cr, sx, tp_y + 2, sw, tp_h - 4, 5)
                cr.set_source_rgb(1, 1, 1)
                cr.set_line_width(1.6)
                cr.stroke()

        cr.set_font_size(10.0)
        tlbl = "RGB TOUCHPAD — 10 LEDs (ID 31–40)"
        ext = cr.text_extents(tlbl)
        cr.set_source_rgba(0.92, 0.96, 1.0, 0.85)
        cr.move_to(tp_x + (tp_w - ext.width) / 2.0, tp_y + tp_h / 2.0 + 4)
        cr.show_text(tlbl)


# ---------------------------------------------------------------------------
# Reusable Color Picker Strip Widget
# ---------------------------------------------------------------------------

def _make_swatch_grid(on_pick) -> Gtk.Box:
    box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    box.set_halign(Gtk.Align.START)
    for hx in QUICK_COLORS:
        btn = Gtk.Button()
        btn.add_css_class("swatch-btn")
        btn.set_tooltip_text(hx.upper())
        prov = Gtk.CssProvider()
        prov.load_from_data(f"button {{ background-color: {hx}; }}".encode("utf-8"))
        btn.get_style_context().add_provider(prov, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        btn.connect("clicked", lambda _b, c=hx: on_pick(c))
        box.append(btn)
    return box


# ---------------------------------------------------------------------------
# Main Application Window
# ---------------------------------------------------------------------------

class MainWindow(Adw.ApplicationWindow):
    def __init__(self, app: Adw.Application) -> None:
        super().__init__(application=app, title=APP_NAME)
        self.set_default_size(1120, 760)
        self.set_size_request(860, 620)

        self.cfg = load_config()
        self._syncing = False
        self._debounce_id: int | None = None
        self._pending_target = "all"
        self.kb_brush_color = self.cfg["keyboard"]["color"]
        self.chassis_brush_color = self.cfg["chassis"]["parts"]["shelf"]["color"]
        self.selected_zone = "shelf"
        self.tp_fw_info = quick_touchpad_backlight_info()

        self.worker = HardwareWorker(self._on_worker_status)

        # Toast overlay wraps everything
        self.toast_overlay = Adw.ToastOverlay()
        self.set_content(self.toast_overlay)

        toolbar = Adw.ToolbarView()
        self.toast_overlay.set_child(toolbar)

        # HeaderBar
        header = Adw.HeaderBar()
        toolbar.add_top_bar(header)

        # Left status pill
        self.status_label = Gtk.Label(label="Ready")
        self.status_label.add_css_class("status-pill")
        header.pack_start(self.status_label)

        # Center ViewStack + ViewSwitcher
        self.stack = Adw.ViewStack()
        switcher = Adw.ViewSwitcher()
        switcher.set_stack(self.stack)
        switcher.set_policy(Adw.ViewSwitcherPolicy.WIDE)
        header.set_title_widget(switcher)

        # Right master power toggle
        self.master_btn = Gtk.ToggleButton(label="Lights On")
        self.master_btn.connect("toggled", self._on_master_toggle)
        header.pack_end(self.master_btn)

        # Build the 4 pages
        self.stack.add_titled_with_icon(
            self._build_overview_page(), "overview", "Overview", "weather-clear-night-symbolic"
        )
        self.stack.add_titled_with_icon(
            self._build_keyboard_page(), "keyboard", "Keyboard (93 LEDs)", "input-keyboard-symbolic"
        )
        self.stack.add_titled_with_icon(
            self._build_chassis_page(), "chassis", "Chassis (41 LEDs)", "computer-symbolic"
        )
        self.stack.add_titled_with_icon(
            self._build_scenes_page(), "scenes", "Scenes & Profiles", "starred-symbolic"
        )

        toolbar.set_content(self.stack)

        # Initial UI sync & hardware status refresh
        self._sync_all_ui()
        self._refresh_hardware_info()

        # Animation preview timer (15 FPS, paused automatically when window is unfocused/hidden)
        self._preview_timer_id: int | None = GLib.timeout_add(66, self._tick_preview)
        # Telemetry refresh every 3 seconds (only when overview is visible & active)
        self._telem_timer_id: int | None = GLib.timeout_add_seconds(3, self._tick_telemetry)
        self.connect("close-request", self._on_close_request)
        self.connect("destroy", self._on_destroy)

    def _cleanup_timers(self) -> None:
        for attr in ("_preview_timer_id", "_telem_timer_id", "_debounce_id"):
            tid = getattr(self, attr, None)
            if tid is not None:
                try:
                    GLib.source_remove(tid)
                except Exception:
                    pass
                setattr(self, attr, None)

    def _on_close_request(self, *_args) -> bool:
        self._cleanup_timers()
        return False

    def _on_destroy(self, *_args) -> None:
        self._cleanup_timers()

    def _toast(self, text: str) -> None:
        self.toast_overlay.add_toast(Adw.Toast.new(text))

    def _on_worker_status(self, state: str, msg: str) -> bool:
        self.status_label.set_text(msg)
        for cls in ("status-pill-busy", "status-pill-err"):
            self.status_label.remove_css_class(cls)
        if state == "busy":
            self.status_label.add_css_class("status-pill-busy")
        elif state == "error":
            self.status_label.add_css_class("status-pill-err")
            self._toast(msg)
        return False

    def schedule_apply(self, target: str = "all", immediate: bool = False) -> None:
        save_config(self.cfg)
        if self._pending_target != target and self._debounce_id is not None:
            self._pending_target = "all"
        else:
            self._pending_target = target
        if self._debounce_id is not None:
            GLib.source_remove(self._debounce_id)
            self._debounce_id = None
        if immediate:
            t = self._pending_target
            self._pending_target = "all"
            self.worker.submit(self.cfg, t)
        else:
            self._debounce_id = GLib.timeout_add(95, self._flush_apply)

    def _flush_apply(self) -> bool:
        self._debounce_id = None
        t = self._pending_target
        self._pending_target = "all"
        self.worker.submit(self.cfg, t)
        return False

    def _tick_preview(self) -> bool:
        if not self.get_visible() or not self.get_mapped() or not self.is_active():
            return True
        page = self.stack.get_visible_child_name()
        if page == "keyboard":
            if self.cfg["enabled"] and self.cfg["keyboard"]["mode"] not in ("static", "gradient", "aurora", "per_key", "off"):
                self.kb_canvas.queue_draw()
        elif page == "chassis":
            if self.cfg["enabled"]:
                any_anim = any(
                    p.get("enabled") and p.get("mode") not in ("color", "gradient", "per_led", "off", "firmware")
                    for p in self.cfg["chassis"]["parts"].values()
                )
                if any_anim:
                    self.chassis_canvas.queue_draw()
        return True

    def _tick_telemetry(self) -> bool:
        if self.get_visible() and self.is_active() and self.stack.get_visible_child_name() == "overview":
            self._update_telemetry_labels()
        return True

    def _on_master_toggle(self, btn: Gtk.ToggleButton) -> None:
        if self._syncing:
            return
        self.cfg["enabled"] = btn.get_active()
        self._sync_master_button()
        self.kb_canvas.queue_draw()
        self.chassis_canvas.queue_draw()
        self.schedule_apply("all", immediate=True)

    def _sync_master_button(self) -> None:
        self._syncing = True
        on = bool(self.cfg["enabled"])
        self.master_btn.set_active(on)
        self.master_btn.set_label("Lights On" if on else "Lights Off")
        self.master_btn.remove_css_class("power-on-btn")
        self.master_btn.remove_css_class("power-off-btn")
        self.master_btn.add_css_class("power-on-btn" if on else "power-off-btn")
        self._syncing = False

    # =======================================================================
    # PAGE 1: OVERVIEW
    # =======================================================================

    def _build_overview_page(self) -> Gtk.ScrolledWindow:
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)

        clamp = Adw.Clamp()
        clamp.set_maximum_size(1020)
        clamp.set_margin_top(16)
        clamp.set_margin_bottom(24)
        clamp.set_margin_start(18)
        clamp.set_margin_end(18)
        scroll.set_child(clamp)

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        clamp.set_child(root)

        # Hero Card: Brightness & quick color
        hero = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        hero.add_css_class("hero-card")
        root.append(hero)

        top_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        hero.append(top_row)

        icon_path = os.path.join(DATA_DIR, f"{APP_ID}.png")
        if not os.path.isfile(icon_path):
            icon_path = os.path.join(os.path.dirname(DATA_DIR), "packaging", "icons", "128x128", f"{APP_ID}.png")
        if os.path.isfile(icon_path):
            hero_icon = Gtk.Image.new_from_file(icon_path)
        else:
            hero_icon = Gtk.Image.new_from_icon_name(APP_ID)
        hero_icon.set_pixel_size(44)
        hero_icon.set_valign(Gtk.Align.CENTER)
        top_row.append(hero_icon)

        title_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        title_box.set_hexpand(True)
        lbl_t = Gtk.Label(label="Alienware 16 Area-51 (AA16250)", xalign=0)
        lbl_t.add_css_class("title-large")
        lbl_s = Gtk.Label(
            label="Full control over 134 RGB LEDs: 93 per-key LEDs (Darfon) + 41 chassis zones (AW-ELC)",
            xalign=0,
        )
        lbl_s.add_css_class("muted")
        title_box.append(lbl_t)
        title_box.append(lbl_s)
        top_row.append(title_box)

        reapply_btn = Gtk.Button(label="Re-apply Now")
        reapply_btn.connect("clicked", lambda _b: (self.schedule_apply("all", immediate=True), self._toast("Configuration re-applied to LEDs")))
        top_row.append(reapply_btn)

        # Brightness controls
        br_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        hero.append(br_row)
        br_lbl = Gtk.Label(label="Global Brightness", xalign=0)
        br_lbl.set_size_request(160, -1)
        self.ov_br_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 5)
        self.ov_br_scale.set_hexpand(True)
        self.ov_br_scale.set_draw_value(False)
        self.ov_br_scale.connect("value-changed", self._on_global_brightness)
        self.ov_br_val = Gtk.Label(label="100%")
        self.ov_br_val.set_size_request(46, -1)
        br_row.append(br_lbl)
        br_row.append(self.ov_br_scale)
        br_row.append(self.ov_br_val)

        self.link_br_check = Gtk.CheckButton(label="Sync Keyboard and Chassis brightness")
        self.link_br_check.connect("toggled", self._on_link_br_toggled)
        hero.append(self.link_br_check)

        # Separate brightness sliders (visible when unlinked)
        self.sep_br_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        hero.append(self.sep_br_box)

        for attr, title in (("kb_br", "Keyboard Brightness"), ("ch_br", "Chassis Brightness")):
            r = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            l = Gtk.Label(label=title, xalign=0)
            l.set_size_request(160, -1)
            sc = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 5)
            sc.set_hexpand(True)
            sc.set_draw_value(False)
            sc.connect("value-changed", self._on_split_brightness, attr)
            vl = Gtk.Label(label="100%")
            vl.set_size_request(46, -1)
            setattr(self, f"ov_{attr}_scale", sc)
            setattr(self, f"ov_{attr}_val", vl)
            r.append(l)
            r.append(sc)
            r.append(vl)
            self.sep_br_box.append(r)

        # Quick Solid Color for Entire PC
        qcard = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        qcard.add_css_class("card-panel")
        root.append(qcard)

        qlbl = Gtk.Label(label="SINGLE COLOR ACROSS ENTIRE PC (134 LEDs)", xalign=0)
        qlbl.add_css_class("section-title")
        qcard.append(qlbl)

        qrow = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        qcard.append(qrow)

        self.ov_color_btn = Gtk.ColorDialogButton(dialog=Gtk.ColorDialog())
        self.ov_color_btn.set_rgba(_rgba_from_hex("#00e5ff"))
        self.ov_color_btn.connect("notify::rgba", self._on_ov_color_picked)
        qrow.append(self.ov_color_btn)

        self.ov_hex_entry = Gtk.Entry()
        self.ov_hex_entry.set_max_length(7)
        self.ov_hex_entry.set_width_chars(9)
        self.ov_hex_entry.set_text("#00E5FF")
        self.ov_hex_entry.connect("activate", self._on_ov_hex_apply)
        qrow.append(self.ov_hex_entry)

        apply_all_btn = Gtk.Button(label="Apply to All 134 LEDs")
        apply_all_btn.add_css_class("suggested-action")
        apply_all_btn.connect("clicked", self._on_ov_hex_apply)
        qrow.append(apply_all_btn)

        qcard.append(_make_swatch_grid(self._apply_quick_solid))

        # Full-PC Themes Grid
        tcard = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        tcard.add_css_class("card-panel")
        root.append(tcard)

        tlbl = Gtk.Label(label="CURATED FULL-PC THEMES (KEYBOARD + CHASSIS)", xalign=0)
        tlbl.add_css_class("section-title")
        tcard.append(tlbl)

        grid = Gtk.Grid(column_spacing=10, row_spacing=10)
        grid.set_column_homogeneous(True)
        tcard.append(grid)

        for idx, theme in enumerate(FULL_THEMES):
            btn = Gtk.Button()
            btn.add_css_class("theme-card")
            inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            c1, c2 = theme["swatch"]
            dot = Gtk.Box()
            dot.set_size_request(28, 28)
            dot.set_valign(Gtk.Align.CENTER)
            p = Gtk.CssProvider()
            p.load_from_data(
                f"box {{ background: linear-gradient(135deg, {c1}, {c2}); border-radius: 8px; border: 1px solid rgba(255,255,255,0.25); }}".encode("utf-8")
            )
            dot.get_style_context().add_provider(p, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
            txt = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            n = Gtk.Label(label=theme["name"], xalign=0)
            d = Gtk.Label(label=theme["desc"], xalign=0)
            d.add_css_class("muted")
            d.set_wrap(True)
            txt.append(n)
            txt.append(d)
            inner.append(dot)
            inner.append(txt)
            btn.set_child(inner)
            btn.connect("clicked", self._on_theme_clicked, theme["id"], theme["name"])
            grid.attach(btn, idx % 2, idx // 2, 1, 1)

        # Hardware & Live Sensors Card
        hcard = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        hcard.add_css_class("card-panel")
        root.append(hcard)

        hlbl = Gtk.Label(label="HARDWARE STATUS & LIVE SENSORS", xalign=0)
        hlbl.add_css_class("section-title")
        hcard.append(hlbl)

        self.hw_info_label = Gtk.Label(label="Detecting controllers...", xalign=0)
        self.hw_info_label.set_selectable(True)
        self.hw_info_label.set_wrap(True)
        hcard.append(self.hw_info_label)

        self.telem_label = Gtk.Label(label="", xalign=0)
        self.telem_label.add_css_class("muted")
        self.telem_label.set_wrap(True)
        hcard.append(self.telem_label)

        return scroll

    def _refresh_hardware_info(self) -> None:
        def _bg():
            info = probe_hardware()
            lines = []
            if info["chassis"]:
                c = info["chassis"]
                lines.append(
                    f"✓ Chassis AW-ELC ({c['vid']}:{c['pid']} on {c['path']}) — Firmware {c['firmware']} • Platform {c['platform']} • {c['zones']} LEDs"
                )
            if info["keyboard"]:
                k = info["keyboard"]
                lines.append(f"✓ Darfon Per-Key Keyboard ({k['vid']}:{k['pid']} on {k['path']}) — 93 LEDs • Mode {k['mode']}")
            bios = get_bios_info()
            tp_fw = self.tp_fw_info
            if tp_fw.get("supported") is True:
                tp_lbl = TP_MODES[tp_fw["mode"]][0] if tp_fw.get("mode") in TP_MODES else "Supported"
                lines.append(f"✓ BIOS {bios['version']} — Touchpad Backlight: {tp_lbl} ({tp_fw['backend']})")
            elif tp_fw.get("supported") is False:
                lines.append(f"ℹ BIOS {bios['version']} — Always-On Touchpad Backlight not exposed by firmware (added by Dell in BIOS 2.2.0+)")
            else:
                lines.append(f"ℹ BIOS {bios['version']} — Check Touchpad Backlight support under Chassis → RGB Touchpad")
            for e in info["errors"]:
                lines.append(f"✗ {e}")
            GLib.idle_add(self.hw_info_label.set_text, "\n".join(lines))

        threading.Thread(target=_bg, daemon=True).start()
        self._update_telemetry_labels()

    def _update_telemetry_labels(self) -> None:
        info = system_info()
        parts = []
        for lbl, val in info["temps"].items():
            parts.append(f"{lbl}: {val:.0f} °C")
        for f in info["fans"]:
            parts.append(f"{f['label']}: {f['rpm']} RPM")
        self.telem_label.set_text("  •  ".join(parts) if parts else "Thermal sensors unavailable")

    def _on_global_brightness(self, scale: Gtk.Scale) -> None:
        if self._syncing:
            return
        val = int(round(scale.get_value()))
        self.ov_br_val.set_text(f"{val}%")
        self.cfg["brightness"] = val
        if self.cfg["link_brightness"]:
            self.cfg["keyboard_brightness"] = val
            self.cfg["chassis_brightness"] = val
        self.cfg["enabled"] = val > 0
        self._sync_master_button()
        self.kb_canvas.queue_draw()
        self.chassis_canvas.queue_draw()
        self.schedule_apply("all")

    def _on_link_br_toggled(self, check: Gtk.CheckButton) -> None:
        if self._syncing:
            return
        linked = check.get_active()
        self.cfg["link_brightness"] = linked
        self.sep_br_box.set_visible(not linked)
        if linked:
            val = self.cfg["brightness"]
            self.cfg["keyboard_brightness"] = val
            self.cfg["chassis_brightness"] = val
            self.schedule_apply("all")

    def _on_split_brightness(self, scale: Gtk.Scale, attr: str) -> None:
        if self._syncing:
            return
        val = int(round(scale.get_value()))
        getattr(self, f"ov_{attr}_val").set_text(f"{val}%")
        if val > 0 and not self.cfg["enabled"]:
            self.cfg["enabled"] = True
            self._sync_master_button()
        if attr == "kb_br":
            self.cfg["keyboard_brightness"] = val
            self.kb_canvas.queue_draw()
            self.schedule_apply("keyboard")
        else:
            self.cfg["chassis_brightness"] = val
            self.chassis_canvas.queue_draw()
            self.schedule_apply("chassis")

    def _on_ov_color_picked(self, btn: Gtk.ColorDialogButton, _pspec) -> None:
        if self._syncing:
            return
        hx = _hex_from_rgba(btn.get_rgba())
        self.ov_hex_entry.set_text(hx.upper())
        self._apply_quick_solid(hx)

    def _on_ov_hex_apply(self, *_args) -> None:
        raw = self.ov_hex_entry.get_text().strip()
        if not raw.startswith("#"):
            raw = "#" + raw
        rgba = Gdk.RGBA()
        if not rgba.parse(raw):
            self._toast("Invalid hex color format (use #RRGGBB, e.g. #00E5FF)")
            return
        hx = _hex_from_rgba(rgba)
        self._apply_quick_solid(hx)

    def _apply_quick_solid(self, hx: str) -> None:
        apply_solid_color_to_config(self.cfg, hx)
        self.kb_brush_color = hx
        self.chassis_brush_color = hx
        self._sync_all_ui()
        self.schedule_apply("all", immediate=True)
        self._toast(f"All 134 LEDs set to {hx.upper()}")

    def _on_theme_clicked(self, _btn, theme_id: str, theme_name: str) -> None:
        apply_theme_to_config(self.cfg, theme_id)
        self._sync_all_ui()
        self.schedule_apply("all", immediate=True)
        self._toast(f"Theme “{theme_name}” applied")

    # =======================================================================
    # PAGE 2: KEYBOARD (93 PER-KEY LEDs)
    # =======================================================================

    def _build_keyboard_page(self) -> Gtk.ScrolledWindow:
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)

        clamp = Adw.Clamp()
        clamp.set_maximum_size(1060)
        clamp.set_margin_top(14)
        clamp.set_margin_bottom(24)
        clamp.set_margin_start(18)
        clamp.set_margin_end(18)
        scroll.set_child(clamp)

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        clamp.set_child(root)

        # Top toolbar above keyboard canvas
        bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        root.append(bar)
        hint = Gtk.Label(
            label="Click or drag across keys to paint them individually (right-click to turn a key off)",
            xalign=0,
        )
        hint.add_css_class("muted")
        hint.set_hexpand(True)
        bar.append(hint)

        self.kb_ansi_btn = Gtk.ToggleButton(label="US ANSI")
        self.kb_iso_btn = Gtk.ToggleButton(label="EU / ISO")
        self.kb_iso_btn.set_group(self.kb_ansi_btn)
        self.kb_ansi_btn.connect("toggled", self._on_kb_layout_toggled, "ansi")
        self.kb_iso_btn.connect("toggled", self._on_kb_layout_toggled, "iso")
        lbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        lbox.add_css_class("linked")
        lbox.append(self.kb_ansi_btn)
        lbox.append(self.kb_iso_btn)
        bar.append(lbox)

        # Interactive keyboard drawing
        self.kb_canvas = KeyboardCanvas(self)
        root.append(self.kb_canvas)

        # Controls card
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        card.add_css_class("card-panel")
        root.append(card)

        # Row 1: Mode + Speed
        row1 = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        card.append(row1)

        m_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        m_box.set_hexpand(True)
        ml = Gtk.Label(label="KEYBOARD MODE", xalign=0)
        ml.add_css_class("section-title")
        self._kb_mode_keys = list(KEYBOARD_MODES.keys())
        self.kb_mode_dd = Gtk.DropDown(model=Gtk.StringList.new([KEYBOARD_MODES[k][0] for k in self._kb_mode_keys]))
        self.kb_mode_dd.connect("notify::selected", self._on_kb_mode_changed)
        m_box.append(ml)
        m_box.append(self.kb_mode_dd)
        row1.append(m_box)

        s_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        sl = Gtk.Label(label="EFFECT SPEED", xalign=0)
        sl.add_css_class("section-title")
        self.kb_speed_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        self.kb_speed_box.add_css_class("linked")
        self.kb_speed_btns: dict[str, Gtk.ToggleButton] = {}
        first_btn = None
        for spd in SPEED_ORDER:
            tb = Gtk.ToggleButton(label=SPEED_LABELS[spd])
            if first_btn is not None:
                tb.set_group(first_btn)
            else:
                first_btn = tb
            tb.connect("toggled", self._on_kb_speed_toggled, spd)
            self.kb_speed_box.append(tb)
            self.kb_speed_btns[spd] = tb
        s_box.append(sl)
        s_box.append(self.kb_speed_box)
        row1.append(s_box)

        # Row 2: Color 1 / Brush & Color 2
        row2 = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
        card.append(row2)

        c1_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.kb_c1_lbl = Gtk.Label(label="PRIMARY / BRUSH COLOR", xalign=0)
        self.kb_c1_lbl.add_css_class("section-title")
        c1_inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.kb_c1_btn = Gtk.ColorDialogButton(dialog=Gtk.ColorDialog())
        self.kb_c1_btn.connect("notify::rgba", self._on_kb_c1_picked)
        self.kb_c1_hex = Gtk.Entry()
        self.kb_c1_hex.set_max_length(7)
        self.kb_c1_hex.set_width_chars(9)
        self.kb_c1_hex.connect("activate", self._on_kb_c1_hex)
        c1_inner.append(self.kb_c1_btn)
        c1_inner.append(self.kb_c1_hex)
        c1_box.append(self.kb_c1_lbl)
        c1_box.append(c1_inner)
        row2.append(c1_box)

        self.kb_c2_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        c2_lbl = Gtk.Label(label="SECONDARY COLOR", xalign=0)
        c2_lbl.add_css_class("section-title")
        c2_inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.kb_c2_btn = Gtk.ColorDialogButton(dialog=Gtk.ColorDialog())
        self.kb_c2_btn.connect("notify::rgba", self._on_kb_c2_picked)
        self.kb_c2_hex = Gtk.Entry()
        self.kb_c2_hex.set_max_length(7)
        self.kb_c2_hex.set_width_chars(9)
        self.kb_c2_hex.connect("activate", self._on_kb_c2_hex)
        c2_inner.append(self.kb_c2_btn)
        c2_inner.append(self.kb_c2_hex)
        self.kb_c2_box.append(c2_lbl)
        self.kb_c2_box.append(c2_inner)
        row2.append(self.kb_c2_box)

        # Swatch bar for Color 1 / Brush
        card.append(_make_swatch_grid(self._on_kb_swatch))

        # Per-key quick tools
        self.kb_perkey_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        card.append(self.kb_perkey_box)
        pk_lbl = Gtk.Label(label="PER-KEY QUICK TOOLS (APPLY BRUSH COLOR TO KEY GROUPS)", xalign=0)
        pk_lbl.add_css_class("section-title")
        self.kb_perkey_box.append(pk_lbl)

        gflow = Gtk.FlowBox()
        gflow.set_selection_mode(Gtk.SelectionMode.NONE)
        gflow.set_column_spacing(8)
        gflow.set_row_spacing(8)
        gflow.set_max_children_per_line(10)
        self.kb_perkey_box.append(gflow)

        for gname, lids in KEY_GROUPS.items():
            b = Gtk.Button(label=gname)
            b.connect("clicked", self._on_kb_paint_group, lids)
            gflow.append(b)

        fill_btn = Gtk.Button(label="Fill All")
        fill_btn.connect("clicked", self._on_kb_fill_all, False)
        gflow.append(fill_btn)

        clear_btn = Gtk.Button(label="Clear All")
        clear_btn.connect("clicked", self._on_kb_fill_all, True)
        gflow.append(clear_btn)

        grad_seed = Gtk.Button(label="Seed Gradient")
        grad_seed.connect("clicked", self._on_kb_seed_mode, "gradient")
        gflow.append(grad_seed)

        aur_seed = Gtk.Button(label="Seed Aurora")
        aur_seed.connect("clicked", self._on_kb_seed_mode, "aurora")
        gflow.append(aur_seed)

        return scroll

    def sync_keyboard_controls(self) -> None:
        self._syncing = True
        kb = self.cfg["keyboard"]
        mode = kb["mode"]
        self.kb_ansi_btn.set_active(self.cfg.get("keyboard_layout", "ansi") == "ansi")
        self.kb_iso_btn.set_active(self.cfg.get("keyboard_layout", "ansi") == "iso")
        if mode in self._kb_mode_keys:
            self.kb_mode_dd.set_selected(self._kb_mode_keys.index(mode))
        c_needed, has_speed = KEYBOARD_MODES[mode][1], KEYBOARD_MODES[mode][2]
        self.kb_speed_box.set_sensitive(has_speed)
        for spd, tb in self.kb_speed_btns.items():
            tb.set_active(spd == kb.get("speed", "medium"))

        c1_show = self.kb_brush_color if mode == "per_key" else kb["color"]
        self.kb_c1_lbl.set_text("BRUSH COLOR (PER-KEY)" if mode == "per_key" else "PRIMARY COLOR")
        self.kb_c1_btn.set_rgba(_rgba_from_hex(c1_show))
        self.kb_c1_hex.set_text(c1_show.upper())

        self.kb_c2_btn.set_rgba(_rgba_from_hex(kb["color2"]))
        self.kb_c2_hex.set_text(kb["color2"].upper())
        self.kb_c2_box.set_visible(c_needed >= 2)
        self.kb_perkey_box.set_visible(mode == "per_key")
        self._syncing = False

    def _on_kb_layout_toggled(self, btn: Gtk.ToggleButton, layout_name: str) -> None:
        if self._syncing or not btn.get_active():
            return
        self.cfg["keyboard_layout"] = layout_name
        save_config(self.cfg)
        self.kb_canvas.queue_draw()

    def _on_kb_mode_changed(self, dd: Gtk.DropDown, _pspec) -> None:
        if self._syncing:
            return
        idx = dd.get_selected()
        if idx >= len(self._kb_mode_keys):
            return
        new_mode = self._kb_mode_keys[idx]
        kb = self.cfg["keyboard"]
        if new_mode == "per_key" and not kb.get("keys"):
            cur = compute_keyboard_led_map(self.cfg)
            kb["keys"] = {str(lid): rgb_to_hex(rgb) for lid, rgb in cur.items()}
        kb["mode"] = new_mode
        if new_mode != "off":
            self.cfg["enabled"] = True
            self._sync_master_button()
        self.sync_keyboard_controls()
        self.kb_canvas.queue_draw()
        self.schedule_apply("keyboard")

    def _on_kb_speed_toggled(self, btn: Gtk.ToggleButton, spd: str) -> None:
        if self._syncing or not btn.get_active():
            return
        self.cfg["keyboard"]["speed"] = spd
        self.schedule_apply("keyboard")

    def _set_kb_primary_color(self, hx: str) -> None:
        kb = self.cfg["keyboard"]
        self.kb_brush_color = hx
        self._syncing = True
        self.kb_c1_btn.set_rgba(_rgba_from_hex(hx))
        self.kb_c1_hex.set_text(hx.upper())
        self._syncing = False
        if kb["mode"] != "per_key":
            kb["color"] = hx
            if kb["mode"] == "off":
                kb["mode"] = "static"
            self.cfg["enabled"] = True
            self._sync_master_button()
            self.kb_canvas.queue_draw()
            self.schedule_apply("keyboard")

    def _on_kb_c1_picked(self, btn: Gtk.ColorDialogButton, _pspec) -> None:
        if not self._syncing:
            self._set_kb_primary_color(_hex_from_rgba(btn.get_rgba()))

    def _on_kb_c1_hex(self, entry: Gtk.Entry) -> None:
        raw = entry.get_text().strip()
        rgba = Gdk.RGBA()
        if rgba.parse(raw if raw.startswith("#") else "#" + raw):
            self._set_kb_primary_color(_hex_from_rgba(rgba))

    def _on_kb_swatch(self, hx: str) -> None:
        self._set_kb_primary_color(hx)

    def _on_kb_c2_picked(self, btn: Gtk.ColorDialogButton, _pspec) -> None:
        if self._syncing:
            return
        hx = _hex_from_rgba(btn.get_rgba())
        self.cfg["keyboard"]["color2"] = hx
        self._syncing = True
        self.kb_c2_hex.set_text(hx.upper())
        self._syncing = False
        self.kb_canvas.queue_draw()
        self.schedule_apply("keyboard")

    def _on_kb_c2_hex(self, entry: Gtk.Entry) -> None:
        raw = entry.get_text().strip()
        rgba = Gdk.RGBA()
        if rgba.parse(raw if raw.startswith("#") else "#" + raw):
            hx = _hex_from_rgba(rgba)
            self.cfg["keyboard"]["color2"] = hx
            self._syncing = True
            self.kb_c2_btn.set_rgba(rgba)
            self.kb_c2_hex.set_text(hx.upper())
            self._syncing = False
            self.kb_canvas.queue_draw()
            self.schedule_apply("keyboard")

    def _on_kb_paint_group(self, _btn, lids: tuple[int, ...]) -> None:
        kb = self.cfg["keyboard"]
        kb["mode"] = "per_key"
        for lid in lids:
            kb["keys"][str(lid)] = self.kb_brush_color
        self.cfg["enabled"] = True
        self._sync_master_button()
        self.sync_keyboard_controls()
        self.kb_canvas.queue_draw()
        self.schedule_apply("keyboard", immediate=True)

    def _on_kb_fill_all(self, _btn, clear: bool) -> None:
        kb = self.cfg["keyboard"]
        kb["mode"] = "per_key"
        col = "#000000" if clear else self.kb_brush_color
        kb["keys"] = {str(lid): col for lid in ALL_KB_LEDS}
        self.kb_canvas.queue_draw()
        self.schedule_apply("keyboard", immediate=True)

    def _on_kb_seed_mode(self, _btn, base_mode: str) -> None:
        tmp = copy.deepcopy(self.cfg)
        tmp["keyboard"]["mode"] = base_mode
        cmap = compute_keyboard_led_map(tmp)
        self.cfg["keyboard"]["mode"] = "per_key"
        self.cfg["keyboard"]["keys"] = {str(lid): rgb_to_hex(rgb) for lid, rgb in cmap.items()}
        self.sync_keyboard_controls()
        self.kb_canvas.queue_draw()
        self.schedule_apply("keyboard", immediate=True)

    # =======================================================================
    # PAGE 3: CHASSIS (41 LEDs — 6 ZONES + PER-LED CONTROL)
    # =======================================================================

    def _build_chassis_page(self) -> Gtk.ScrolledWindow:
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)

        clamp = Adw.Clamp()
        clamp.set_maximum_size(1060)
        clamp.set_margin_top(14)
        clamp.set_margin_bottom(24)
        clamp.set_margin_start(18)
        clamp.set_margin_end(18)
        scroll.set_child(clamp)

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        clamp.set_child(root)

        hint = Gtk.Label(
            label="Click any laptop zone to customize it. In “Per-LED” mode you can paint every individual LED on the Rear Light Bar (27) or RGB Touchpad (10).",
            xalign=0,
        )
        hint.add_css_class("muted")
        hint.set_wrap(True)
        root.append(hint)

        # Interactive chassis schematic
        self.chassis_canvas = ChassisCanvas(self)
        root.append(self.chassis_canvas)

        # Lower split: Left = Zone selector list, Right = Zone Inspector
        split = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        root.append(split)

        # Left column: Zone selector
        zlist_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        zlist_card.add_css_class("card-panel")
        zlist_card.set_size_request(310, -1)
        split.append(zlist_card)

        zlbl = Gtk.Label(label="CHASSIS ZONES (41 LEDs TOTAL)", xalign=0)
        zlbl.add_css_class("section-title")
        zlist_card.append(zlbl)

        self.zone_buttons: dict[str, Gtk.Button] = {}
        self.zone_dots: dict[str, Gtk.Box] = {}
        self._zone_dot_providers: dict[str, Gtk.CssProvider] = {}
        self.zone_sublabels: dict[str, Gtk.Label] = {}

        for z in CHASSIS_ZONES:
            btn = Gtk.Button()
            btn.add_css_class("zone-btn")
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            dot = Gtk.Box()
            dot.set_size_request(14, 14)
            dot.set_valign(Gtk.Align.CENTER)
            dot_prov = Gtk.CssProvider()
            dot.get_style_context().add_provider(dot_prov, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
            self._zone_dot_providers[z.key] = dot_prov
            col_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
            col_box.set_hexpand(True)
            t = Gtk.Label(label=f"{z.title} ({len(z.leds)})", xalign=0)
            s = Gtk.Label(label="", xalign=0)
            s.add_css_class("muted")
            col_box.append(t)
            col_box.append(s)
            row.append(dot)
            row.append(col_box)
            btn.set_child(row)
            btn.connect("clicked", lambda _b, zk=z.key: self.select_chassis_zone(zk))
            zlist_card.append(btn)
            self.zone_buttons[z.key] = btn
            self.zone_dots[z.key] = dot
            self.zone_sublabels[z.key] = s

        sync_all_z = Gtk.Button(label="Copy Style to All Chassis Zones")
        sync_all_z.set_margin_top(6)
        sync_all_z.connect("clicked", self._on_copy_zone_to_all_chassis)
        zlist_card.append(sync_all_z)

        # Right column: Selected zone inspector
        insp = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=11)
        insp.add_css_class("card-panel")
        insp.set_hexpand(True)
        split.append(insp)

        ihdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        insp.append(ihdr)
        it_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        it_box.set_hexpand(True)
        self.ch_zone_title = Gtk.Label(label="", xalign=0)
        self.ch_zone_title.add_css_class("title-large")
        self.ch_zone_sub = Gtk.Label(label="", xalign=0)
        self.ch_zone_sub.add_css_class("muted")
        it_box.append(self.ch_zone_title)
        it_box.append(self.ch_zone_sub)
        ihdr.append(it_box)

        self.ch_zone_switch = Gtk.Switch()
        self.ch_zone_switch.set_valign(Gtk.Align.CENTER)
        self.ch_zone_switch.connect("notify::active", self._on_ch_zone_enabled)
        ihdr.append(self.ch_zone_switch)

        # Mode + Speed row
        r1 = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        insp.append(r1)

        mb = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        mb.set_hexpand(True)
        ml = Gtk.Label(label="ZONE MODE", xalign=0)
        ml.add_css_class("section-title")
        self._ch_mode_keys: list[str] = []
        self.ch_mode_dd = Gtk.DropDown()
        self.ch_mode_dd.connect("notify::selected", self._on_ch_mode_changed)
        mb.append(ml)
        mb.append(self.ch_mode_dd)
        r1.append(mb)

        sb = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        sl = Gtk.Label(label="SPEED", xalign=0)
        sl.add_css_class("section-title")
        self.ch_speed_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        self.ch_speed_box.add_css_class("linked")
        self.ch_speed_btns: dict[str, Gtk.ToggleButton] = {}
        fb = None
        for spd in SPEED_ORDER:
            tb = Gtk.ToggleButton(label=SPEED_LABELS[spd])
            if fb is not None:
                tb.set_group(fb)
            else:
                fb = tb
            tb.connect("toggled", self._on_ch_speed_toggled, spd)
            self.ch_speed_box.append(tb)
            self.ch_speed_btns[spd] = tb
        sb.append(sl)
        sb.append(self.ch_speed_box)
        r1.append(sb)

        # Color pickers
        r2 = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
        insp.append(r2)

        c1b = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.ch_c1_lbl = Gtk.Label(label="PRIMARY COLOR", xalign=0)
        self.ch_c1_lbl.add_css_class("section-title")
        c1i = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.ch_c1_btn = Gtk.ColorDialogButton(dialog=Gtk.ColorDialog())
        self.ch_c1_btn.connect("notify::rgba", self._on_ch_c1_picked)
        self.ch_c1_hex = Gtk.Entry()
        self.ch_c1_hex.set_max_length(7)
        self.ch_c1_hex.set_width_chars(9)
        self.ch_c1_hex.connect("activate", self._on_ch_c1_hex)
        c1i.append(self.ch_c1_btn)
        c1i.append(self.ch_c1_hex)
        c1b.append(self.ch_c1_lbl)
        c1b.append(c1i)
        r2.append(c1b)

        self.ch_c2_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        c2l = Gtk.Label(label="SECONDARY COLOR", xalign=0)
        c2l.add_css_class("section-title")
        c2i = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.ch_c2_btn = Gtk.ColorDialogButton(dialog=Gtk.ColorDialog())
        self.ch_c2_btn.connect("notify::rgba", self._on_ch_c2_picked)
        self.ch_c2_hex = Gtk.Entry()
        self.ch_c2_hex.set_max_length(7)
        self.ch_c2_hex.set_width_chars(9)
        self.ch_c2_hex.connect("activate", self._on_ch_c2_hex)
        c2i.append(self.ch_c2_btn)
        c2i.append(self.ch_c2_hex)
        self.ch_c2_box.append(c2l)
        self.ch_c2_box.append(c2i)
        r2.append(self.ch_c2_box)

        insp.append(_make_swatch_grid(self._on_ch_swatch))

        # Per-LED tools (only for Thermal Shelf / Touchpad in per_led mode)
        self.ch_perled_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        insp.append(self.ch_perled_box)
        pl_lbl = Gtk.Label(label="PER-LED BRUSH TOOLS (CLICK OR DRAG ON THE SCHEMATIC ABOVE)", xalign=0)
        pl_lbl.add_css_class("section-title")
        self.ch_perled_box.append(pl_lbl)

        pl_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.ch_perled_box.append(pl_row)
        for text, action in (
            ("Fill Zone", "fill"),
            ("Left→Right Gradient", "gradient"),
            ("Static Aurora", "aurora"),
            ("Clear Zone", "clear"),
        ):
            b = Gtk.Button(label=text)
            b.connect("clicked", self._on_ch_perled_tool, action)
            pl_row.append(b)

        # Dedicated Power Button persistent slot controls (only when zone == 'power')
        self.ch_power_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        insp.append(self.ch_power_box)
        pw_lbl = Gtk.Label(label="ADVANCED POWER BUTTON CONTROL (LED 27 — AC / BATTERY SLOTS)", xalign=0)
        pw_lbl.add_css_class("section-title")
        pw_desc = Gtk.Label(
            label="The Power button can follow hardware AC/Battery states. To persist your color across power states, save it to the hardware slots or restore Dell's factory defaults.",
            xalign=0,
        )
        pw_desc.add_css_class("muted")
        pw_desc.set_wrap(True)
        pw_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        pw_save_btn = Gtk.Button(label="Save Color to AC/Battery Slots")
        pw_save_btn.add_css_class("suggested-action")
        pw_save_btn.connect("clicked", self._on_power_save_slots)
        pw_reset_btn = Gtk.Button(label="Restore Factory (Cyan/Amber)")
        pw_reset_btn.connect("clicked", self._on_power_restore_factory)
        pw_row.append(pw_save_btn)
        pw_row.append(pw_reset_btn)
        self.ch_power_box.append(pw_lbl)
        self.ch_power_box.append(pw_desc)
        self.ch_power_box.append(pw_row)

        # Dedicated Touchpad Backlight Always-On / Auto-Off firmware control (only when zone == 'touchpad')
        self.ch_touchpad_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        insp.append(self.ch_touchpad_box)
        tp_lbl = Gtk.Label(label="TOUCHPAD BACKLIGHT BEHAVIOR (BIOS / WMI — ALWAYS ON)", xalign=0)
        tp_lbl.add_css_class("section-title")
        self.ch_tp_status_lbl = Gtk.Label(label="", xalign=0)
        self.ch_tp_status_lbl.add_css_class("muted")
        self.ch_tp_status_lbl.set_wrap(True)
        self.ch_tp_btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.ch_tp_mode_btns: dict[str, Gtk.Button] = {}
        for mkey, (mlbl, _sv, _wc) in TP_MODES.items():
            b = Gtk.Button(label=mlbl)
            if mkey == "always_on":
                b.add_css_class("suggested-action")
            b.connect("clicked", self._on_touchpad_fw_mode, mkey)
            self.ch_tp_btn_row.append(b)
            self.ch_tp_mode_btns[mkey] = b
        tp_probe_btn = Gtk.Button(label="Check BIOS/WMI")
        tp_probe_btn.connect("clicked", self._on_touchpad_fw_probe)
        self.ch_tp_btn_row.append(tp_probe_btn)
        self.ch_touchpad_box.append(tp_lbl)
        self.ch_touchpad_box.append(self.ch_tp_status_lbl)
        self.ch_touchpad_box.append(self.ch_tp_btn_row)

        return scroll

    def select_chassis_zone(self, zone_key: str) -> None:
        self.selected_zone = zone_key
        self.chassis_brush_color = self.cfg["chassis"]["parts"][zone_key]["color"]
        self.sync_chassis_inspector()
        self.chassis_canvas.queue_draw()

    def _allowed_modes_for_zone(self, zkey: str) -> list[str]:
        zdef = CHASSIS_ZONE_MAP[zkey]
        out = []
        for mk, (_lbl, _cn, _sp, multi_only) in CHASSIS_MODES.items():
            if mk == "firmware" and not zdef.is_power:
                continue
            if multi_only and not zdef.multi_led:
                continue
            out.append(mk)
        return out

    def sync_chassis_inspector(self) -> None:
        self._syncing = True
        # Update left zone list indicators
        for z in CHASSIS_ZONES:
            part = self.cfg["chassis"]["parts"][z.key]
            btn = self.zone_buttons[z.key]
            btn.remove_css_class("zone-btn-selected")
            if z.key == self.selected_zone:
                btn.add_css_class("zone-btn-selected")
            mode = part.get("mode", "color")
            on = bool(part.get("enabled", True)) and mode != "off"
            mode_lbl = CHASSIS_MODES.get(mode, (mode,))[0]
            self.zone_sublabels[z.key].set_text(mode_lbl if on else "Off")
            col = part["color"] if on else "#2a3240"
            if on and mode in ("aurora", "rainbow_wave", "spectrum"):
                css = "box { background: linear-gradient(135deg, #00ff88, #00e5ff, #b026ff); border-radius: 7px; }"
            else:
                css = f"box {{ background-color: {col}; border-radius: 7px; border: 1px solid rgba(255,255,255,0.25); }}"
            self._zone_dot_providers[z.key].load_from_data(css.encode("utf-8"))

        zdef = CHASSIS_ZONE_MAP[self.selected_zone]
        part = self.cfg["chassis"]["parts"][self.selected_zone]
        mode = part.get("mode", "color")

        self.ch_zone_title.set_text(zdef.title)
        self.ch_zone_sub.set_text(f"{zdef.subtitle}  •  LED ID: {zdef.leds[0]}–{zdef.leds[-1]}" if len(zdef.leds) > 1 else f"{zdef.subtitle}  •  LED ID: {zdef.leds[0]}")
        self.ch_zone_switch.set_active(bool(part.get("enabled", True)))

        allowed = self._allowed_modes_for_zone(self.selected_zone)
        if allowed != self._ch_mode_keys:
            self._ch_mode_keys = allowed
            self.ch_mode_dd.set_model(Gtk.StringList.new([CHASSIS_MODES[k][0] for k in allowed]))
        if mode in allowed:
            self.ch_mode_dd.set_selected(allowed.index(mode))
        else:
            self.ch_mode_dd.set_selected(0)

        c_needed, has_speed = CHASSIS_MODES.get(mode, ("", 1, False, False))[1:3]
        self.ch_speed_box.set_sensitive(has_speed)
        for spd, tb in self.ch_speed_btns.items():
            tb.set_active(spd == part.get("speed", "medium"))

        c1_show = self.chassis_brush_color if mode == "per_led" else part["color"]
        self.ch_c1_lbl.set_text("BRUSH COLOR (PER-LED)" if mode == "per_led" else "PRIMARY COLOR")
        self.ch_c1_btn.set_rgba(_rgba_from_hex(c1_show))
        self.ch_c1_hex.set_text(c1_show.upper())

        self.ch_c2_btn.set_rgba(_rgba_from_hex(part["color2"]))
        self.ch_c2_hex.set_text(part["color2"].upper())
        self.ch_c2_box.set_visible(c_needed >= 2)
        self.ch_perled_box.set_visible(zdef.multi_led and mode == "per_led")
        self.ch_power_box.set_visible(zdef.is_power)
        self.ch_touchpad_box.set_visible(zdef.key == "touchpad")
        if zdef.key == "touchpad":
            self._sync_touchpad_fw_ui()
        self._syncing = False

    def _sync_touchpad_fw_ui(self) -> None:
        info = self.tp_fw_info
        bios_v = info.get("bios_version", "?")
        if info.get("supported") is True:
            cur = info.get("mode")
            cur_lbl = TP_MODES[cur][0] if cur in TP_MODES else "Supported"
            self.ch_tp_status_lbl.set_text(
                f"Current state: {cur_lbl} (BIOS {bios_v} via {info.get('backend')}). "
                "Changes are applied to firmware immediately (requires administrator password)."
            )
            for mk, btn in self.ch_tp_mode_btns.items():
                btn.set_sensitive(True)
        elif info.get("supported") is False:
            self.ch_tp_status_lbl.set_text(
                f"Current BIOS ({bios_v}) automatically turns off the touchpad after ~10s of inactivity and does not expose an Always-On toggle yet. "
                "Update your Area-51 AA16250 BIOS to version 2.2.0 or newer (avoiding 2.7.0) and these buttons will unlock automatically."
            )
            for btn in self.ch_tp_mode_btns.values():
                btn.set_sensitive(False)
        else:
            self.ch_tp_status_lbl.set_text(
                f"Detected BIOS: {bios_v}. Click “Always On” or “Check BIOS/WMI” to probe firmware support (requires administrator password)."
            )
            for btn in self.ch_tp_mode_btns.values():
                btn.set_sensitive(True)

    def _on_touchpad_fw_probe(self, _btn) -> None:
        def _task():
            info = probe_touchpad_backlight()
            self.tp_fw_info = info
            GLib.idle_add(self._sync_touchpad_fw_ui)
            GLib.idle_add(self._refresh_hardware_info)
            if info.get("supported"):
                GLib.idle_add(self._toast, f"Touchpad Backlight control detected ({info.get('backend')})")
            else:
                GLib.idle_add(self._toast, f"BIOS {info.get('bios_version')}: Always-On toggle not present")
            return []

        self.worker.submit_task("Checking BIOS/WMI Touchpad", _task)

    def _on_touchpad_fw_mode(self, _btn, mode: str) -> None:
        lbl = TP_MODES[mode][0]

        def _task():
            info = set_touchpad_backlight(mode)
            self.tp_fw_info = info
            GLib.idle_add(self._sync_touchpad_fw_ui)
            GLib.idle_add(self._refresh_hardware_info)
            GLib.idle_add(self._toast, f"Touchpad Backlight set to: {lbl}")
            return []

        self.worker.submit_task(f"Touchpad → {lbl}", _task)

    def _on_ch_zone_enabled(self, sw: Gtk.Switch, _pspec) -> None:
        if self._syncing:
            return
        self.cfg["chassis"]["parts"][self.selected_zone]["enabled"] = sw.get_active()
        self.sync_chassis_inspector()
        self.chassis_canvas.queue_draw()
        self.schedule_apply("chassis")

    def _on_ch_mode_changed(self, dd: Gtk.DropDown, _pspec) -> None:
        if self._syncing:
            return
        idx = dd.get_selected()
        if idx >= len(self._ch_mode_keys):
            return
        new_mode = self._ch_mode_keys[idx]
        part = self.cfg["chassis"]["parts"][self.selected_zone]
        zdef = CHASSIS_ZONE_MAP[self.selected_zone]
        if new_mode == "per_led" and not part.get("leds"):
            part["leds"] = {str(lid): part["color"] for lid in zdef.leds}
        part["mode"] = new_mode
        if new_mode != "off":
            part["enabled"] = True
            self.cfg["enabled"] = True
            self._sync_master_button()
        self.sync_chassis_inspector()
        self.chassis_canvas.queue_draw()
        self.schedule_apply("chassis")

    def _on_ch_speed_toggled(self, btn: Gtk.ToggleButton, spd: str) -> None:
        if self._syncing or not btn.get_active():
            return
        self.cfg["chassis"]["parts"][self.selected_zone]["speed"] = spd
        self.schedule_apply("chassis")

    def _set_ch_primary_color(self, hx: str) -> None:
        part = self.cfg["chassis"]["parts"][self.selected_zone]
        self.chassis_brush_color = hx
        self._syncing = True
        self.ch_c1_btn.set_rgba(_rgba_from_hex(hx))
        self.ch_c1_hex.set_text(hx.upper())
        self._syncing = False
        if part["mode"] != "per_led":
            part["color"] = hx
            if part["mode"] in ("off", "firmware"):
                part["mode"] = "color"
            part["enabled"] = True
            self.cfg["enabled"] = True
            self._sync_master_button()
            self.sync_chassis_inspector()
            self.chassis_canvas.queue_draw()
            self.schedule_apply("chassis")

    def _on_ch_c1_picked(self, btn: Gtk.ColorDialogButton, _pspec) -> None:
        if not self._syncing:
            self._set_ch_primary_color(_hex_from_rgba(btn.get_rgba()))

    def _on_ch_c1_hex(self, entry: Gtk.Entry) -> None:
        raw = entry.get_text().strip()
        rgba = Gdk.RGBA()
        if rgba.parse(raw if raw.startswith("#") else "#" + raw):
            self._set_ch_primary_color(_hex_from_rgba(rgba))

    def _on_ch_swatch(self, hx: str) -> None:
        self._set_ch_primary_color(hx)

    def _on_ch_c2_picked(self, btn: Gtk.ColorDialogButton, _pspec) -> None:
        if self._syncing:
            return
        hx = _hex_from_rgba(btn.get_rgba())
        self.cfg["chassis"]["parts"][self.selected_zone]["color2"] = hx
        self._syncing = True
        self.ch_c2_hex.set_text(hx.upper())
        self._syncing = False
        self.chassis_canvas.queue_draw()
        self.schedule_apply("chassis")

    def _on_ch_c2_hex(self, entry: Gtk.Entry) -> None:
        raw = entry.get_text().strip()
        rgba = Gdk.RGBA()
        if rgba.parse(raw if raw.startswith("#") else "#" + raw):
            hx = _hex_from_rgba(rgba)
            self.cfg["chassis"]["parts"][self.selected_zone]["color2"] = hx
            self._syncing = True
            self.ch_c2_btn.set_rgba(rgba)
            self.ch_c2_hex.set_text(hx.upper())
            self._syncing = False
            self.chassis_canvas.queue_draw()
            self.schedule_apply("chassis")

    def _on_ch_perled_tool(self, _btn, action: str) -> None:
        zdef = CHASSIS_ZONE_MAP[self.selected_zone]
        part = self.cfg["chassis"]["parts"][self.selected_zone]
        part["mode"] = "per_led"
        part["enabled"] = True
        n = len(zdef.leds)
        c1 = hex_to_rgb(self.chassis_brush_color)
        c2 = hex_to_rgb(part["color2"])
        if action == "fill":
            part["leds"] = {str(lid): self.chassis_brush_color for lid in zdef.leds}
        elif action == "clear":
            part["leds"] = {str(lid): "#000000" for lid in zdef.leds}
        elif action == "gradient":
            part["leds"] = {str(lid): rgb_to_hex(lerp_rgb(c1, c2, i / max(1, n - 1))) for i, lid in enumerate(zdef.leds)}
        elif action == "aurora":
            part["leds"] = {str(lid): rgb_to_hex(sample_palette(AURORA_PALETTE, i / max(1, n - 1))) for i, lid in enumerate(zdef.leds)}
        self.chassis_canvas.queue_draw()
        self.schedule_apply("chassis", immediate=True)

    def _on_copy_zone_to_all_chassis(self, _btn) -> None:
        src = self.cfg["chassis"]["parts"][self.selected_zone]
        for z in CHASSIS_ZONES:
            if z.key == self.selected_zone:
                continue
            dst = self.cfg["chassis"]["parts"][z.key]
            dst["enabled"] = src["enabled"]
            dst["color"] = src["color"]
            dst["color2"] = src["color2"]
            dst["speed"] = src["speed"]
            allowed = self._allowed_modes_for_zone(z.key)
            if src["mode"] in allowed:
                dst["mode"] = src["mode"]
            elif src["mode"] == "rainbow_wave":
                dst["mode"] = "spectrum"
            else:
                dst["mode"] = "color"
        self.sync_chassis_inspector()
        self.chassis_canvas.queue_draw()
        self.schedule_apply("chassis", immediate=True)
        self._toast("Style copied to all 6 chassis zones")

    def _on_power_save_slots(self, _btn) -> None:
        part = self.cfg["chassis"]["parts"]["power"]
        ac_hex = part["color"]
        part["enabled"] = True
        part["mode"] = "color"
        save_config(self.cfg)
        self.worker.submit_task(
            f"Saving Power Button ({ac_hex.upper()})",
            lambda c=ac_hex: apply_power_button_persistent(c, c),
        )

    def _on_power_restore_factory(self, _btn) -> None:
        part = self.cfg["chassis"]["parts"]["power"]
        part["enabled"] = True
        part["mode"] = "firmware"
        save_config(self.cfg)
        self.sync_chassis_inspector()
        self.chassis_canvas.queue_draw()
        self.worker.submit_task("Restoring Factory Power Button", restore_factory_power_button)

    # =======================================================================
    # PAGE 4: SCENES & PROFILES
    # =======================================================================

    def _build_scenes_page(self) -> Gtk.ScrolledWindow:
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)

        clamp = Adw.Clamp()
        clamp.set_maximum_size(920)
        clamp.set_margin_top(16)
        clamp.set_margin_bottom(24)
        clamp.set_margin_start(18)
        clamp.set_margin_end(18)
        scroll.set_child(clamp)

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        clamp.set_child(root)

        # Save scene card
        scard = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        scard.add_css_class("card-panel")
        root.append(scard)

        slbl = Gtk.Label(label="SAVE CURRENT LIGHTING AS A SCENE", xalign=0)
        slbl.add_css_class("section-title")
        scard.append(slbl)

        srow = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        scard.append(srow)
        self.scene_name_entry = Gtk.Entry()
        self.scene_name_entry.set_placeholder_text("e.g. Gaming, Work, Night, Cinema...")
        self.scene_name_entry.set_hexpand(True)
        self.scene_name_entry.connect("activate", self._on_save_scene)
        save_btn = Gtk.Button(label="Save Scene")
        save_btn.add_css_class("suggested-action")
        save_btn.connect("clicked", self._on_save_scene)
        srow.append(self.scene_name_entry)
        srow.append(save_btn)

        # Saved scenes list card
        lcard = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        lcard.add_css_class("card-panel")
        root.append(lcard)

        llbl = Gtk.Label(label="SAVED SCENES", xalign=0)
        llbl.add_css_class("section-title")
        lcard.append(llbl)

        self.scenes_list_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        lcard.append(self.scenes_list_box)

        # Maintenance / CLI Info card
        icard = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        icard.add_css_class("card-panel")
        root.append(icard)

        ilbl = Gtk.Label(label="QUICK ACTIONS & CLI AUTOMATION", xalign=0)
        ilbl.add_css_class("section-title")
        icard.append(ilbl)

        arow = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        icard.append(arow)

        off_btn = Gtk.Button(label="Turn All LEDs Off")
        off_btn.connect("clicked", lambda _b: self._quick_power(False))
        on_btn = Gtk.Button(label="Turn All LEDs On")
        on_btn.connect("clicked", lambda _b: self._quick_power(True))
        reset_btn = Gtk.Button(label="Reset Defaults (Aurora)")
        reset_btn.connect("clicked", self._on_reset_defaults)
        arow.append(on_btn)
        arow.append(off_btn)
        arow.append(reset_btn)

        cli_info = Gtk.Label(
            label=(
                "Automatic lighting restore on login and resume is enabled (user service alienrgb-monitor).\n"
                "Quick CLI commands for terminal or desktop shortcuts:\n"
                "  alienrgb color ff0080       •  alienrgb theme aurora       •  alienrgb toggle\n"
                "  alienrgb zone fan1 00ff88   •  alienrgb led 13 ff0000      •  alienrgb key w ff0000\n"
                "  alienrgb brightness 50      •  alienrgb scene Gaming       •  alienrgb touchpad-backlight always-on"
            ),
            xalign=0,
        )
        cli_info.add_css_class("muted")
        cli_info.set_selectable(True)
        cli_info.set_wrap(True)
        icard.append(cli_info)

        return scroll

    def _rebuild_scenes_list(self) -> None:
        while child := self.scenes_list_box.get_first_child():
            self.scenes_list_box.remove(child)
        scenes = self.cfg.get("scenes", {})
        if not scenes:
            empty = Gtk.Label(label="No saved scenes yet. Create your first scene above!", xalign=0)
            empty.add_css_class("muted")
            self.scenes_list_box.append(empty)
            return
        for name in sorted(scenes.keys()):
            sc = scenes[name]
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            row.add_css_class("zone-btn")
            kb_col = sc.get("keyboard", {}).get("color", "#00e5ff")
            sh_col = sc.get("chassis", {}).get("parts", {}).get("shelf", {}).get("color", "#7b2fff")
            dot = Gtk.Box()
            dot.set_size_request(22, 22)
            dot.set_valign(Gtk.Align.CENTER)
            p = Gtk.CssProvider()
            p.load_from_data(f"box {{ background: linear-gradient(135deg, {kb_col}, {sh_col}); border-radius: 6px; }}".encode("utf-8"))
            dot.get_style_context().add_provider(p, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

            lbl = Gtk.Label(label=name, xalign=0)
            lbl.set_hexpand(True)

            load_btn = Gtk.Button(label="Load")
            load_btn.add_css_class("suggested-action")
            load_btn.connect("clicked", self._on_load_scene, name)

            del_btn = Gtk.Button(label="Delete")
            del_btn.add_css_class("destructive-action")
            del_btn.connect("clicked", self._on_delete_scene, name)

            row.append(dot)
            row.append(lbl)
            row.append(load_btn)
            row.append(del_btn)
            self.scenes_list_box.append(row)

    def _on_save_scene(self, *_args) -> None:
        name = self.scene_name_entry.get_text().strip()
        if not name:
            self._toast("Enter a name for the scene")
            return
        save_scene(self.cfg, name)
        save_config(self.cfg)
        self.scene_name_entry.set_text("")
        self._rebuild_scenes_list()
        self._toast(f"Scene “{name}” saved")

    def _on_load_scene(self, _btn, name: str) -> None:
        if load_scene(self.cfg, name):
            self._sync_all_ui()
            self.schedule_apply("all", immediate=True)
            self._toast(f"Scene “{name}” loaded")

    def _on_delete_scene(self, _btn, name: str) -> None:
        self.cfg["scenes"].pop(name, None)
        save_config(self.cfg)
        self._rebuild_scenes_list()
        self._toast(f"Scene “{name}” deleted")

    def _quick_power(self, on: bool) -> None:
        self.cfg["enabled"] = on
        self._sync_master_button()
        self.kb_canvas.queue_draw()
        self.chassis_canvas.queue_draw()
        self.schedule_apply("all", immediate=True)

    def _on_reset_defaults(self, _btn) -> None:
        scenes = copy.deepcopy(self.cfg.get("scenes", {}))
        self.cfg = default_config()
        self.cfg["scenes"] = scenes
        self._sync_all_ui()
        self.schedule_apply("all", immediate=True)
        self._toast("Default settings restored")

    # =======================================================================
    # Full UI synchronization
    # =======================================================================

    def _sync_all_ui(self) -> None:
        self._sync_master_button()
        self._syncing = True
        self.ov_br_scale.set_value(self.cfg["brightness"])
        self.ov_br_val.set_text(f"{self.cfg['brightness']}%")
        self.link_br_check.set_active(self.cfg["link_brightness"])
        self.sep_br_box.set_visible(not self.cfg["link_brightness"])
        self.ov_kb_br_scale.set_value(self.cfg["keyboard_brightness"])
        self.ov_kb_br_val.set_text(f"{self.cfg['keyboard_brightness']}%")
        self.ov_ch_br_scale.set_value(self.cfg["chassis_brightness"])
        self.ov_ch_br_val.set_text(f"{self.cfg['chassis_brightness']}%")
        self.ov_color_btn.set_rgba(_rgba_from_hex(self.cfg["keyboard"]["color"]))
        self.ov_hex_entry.set_text(self.cfg["keyboard"]["color"].upper())
        self._syncing = False

        self.sync_keyboard_controls()
        self.sync_chassis_inspector()
        self._rebuild_scenes_list()
        self.kb_canvas.queue_draw()
        self.chassis_canvas.queue_draw()


class AlienRGBApp(Adw.Application):
    def __init__(self) -> None:
        GLib.set_prgname(APP_ID)
        GLib.set_application_name(APP_NAME)
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.NON_UNIQUE)

    def do_startup(self) -> None:
        Adw.Application.do_startup(self)
        Adw.StyleManager.get_default().set_color_scheme(Adw.ColorScheme.FORCE_DARK)
        Gtk.Window.set_default_icon_name(APP_ID)
        provider = Gtk.CssProvider()
        provider.load_from_data(CSS.encode("utf-8"))
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )

    def do_activate(self) -> None:
        win = self.props.active_window
        if not win:
            win = MainWindow(self)
        win.present()


def run_gui() -> int:
    app = AlienRGBApp()
    return app.run([])
