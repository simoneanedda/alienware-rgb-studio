"""Low-level Linux hidraw drivers for Alienware AW-ELC (187c:0551) and Darfon RGB Keyboard (0d62:1bbc)."""

from __future__ import annotations

import contextlib
import fcntl
import glob
import os
import select
import time
from dataclasses import dataclass

RGB = tuple[int, int, int]

_IOC_RW = 3


def _ioc(nr: int, size: int) -> int:
    return (_IOC_RW << 30) | (size << 16) | (ord("H") << 8) | nr


def HIDIOCSFEATURE(size: int) -> int:
    return _ioc(0x06, size)


def HIDIOCGFEATURE(size: int) -> int:
    return _ioc(0x07, size)


def HIDIOCGINPUT(size: int) -> int:
    return _ioc(0x0A, size)


def HIDIOCSOUTPUT(size: int) -> int:
    return _ioc(0x0B, size)


class DeviceNotFound(RuntimeError):
    pass


class DeviceAccessError(RuntimeError):
    pass


def find_hidraw(vendor: int, products: tuple[int, ...] | None = None) -> tuple[str, int]:
    """Return (/dev/hidrawN, product_id) for the first matching USB HID device."""
    for uevent in sorted(glob.glob("/sys/class/hidraw/hidraw*/device/uevent")):
        try:
            with open(uevent, encoding="utf-8") as handle:
                fields = dict(line.strip().split("=", 1) for line in handle if "=" in line)
            bus, vid, pid = (int(part, 16) for part in fields["HID_ID"].split(":"))
        except (OSError, KeyError, ValueError):
            continue
        if bus == 0x03 and vid == vendor and (products is None or pid in products):
            return "/dev/" + uevent.split("/")[4], pid
    raise DeviceNotFound(f"No USB HID device {vendor:04x}:* found")


def runtime_dir() -> str:
    fallback = f"/run/user/{os.getuid()}"
    return os.environ.get("XDG_RUNTIME_DIR") or (fallback if os.path.isdir(fallback) else "/tmp")


@contextlib.contextmanager
def device_lock():
    """Serialize multi-packet HID sequences across CLI, GUI, and background monitor."""
    lock_path = os.path.join(runtime_dir(), f"alienrgb-devices-{os.getuid()}.lock")
    handle = open(lock_path, "w", encoding="utf-8")
    try:
        fcntl.flock(handle, fcntl.LOCK_EX)
        yield
    finally:
        handle.close()


class HidRaw:
    def __init__(self, path: str) -> None:
        self.path = path
        try:
            self.fd = os.open(path, os.O_RDWR | os.O_NONBLOCK)
        except PermissionError as err:
            raise DeviceAccessError(
                f"Insufficient permissions on {path}. Check udev rules in /usr/lib/udev/rules.d/70-alienrgb.rules or /etc/udev/rules.d/70-alienrgb.rules"
            ) from err

    def close(self) -> None:
        if self.fd >= 0:
            os.close(self.fd)
            self.fd = -1

    def __enter__(self) -> "HidRaw":
        return self

    def __exit__(self, *args) -> None:
        self.close()

    def set_feature(self, data: bytes) -> None:
        fcntl.ioctl(self.fd, HIDIOCSFEATURE(len(data)), bytearray(data))

    def get_feature(self, report_id: int, size: int) -> bytes:
        buf = bytearray(size)
        buf[0] = report_id
        fcntl.ioctl(self.fd, HIDIOCGFEATURE(size), buf)
        return bytes(buf)

    def set_output(self, data: bytes) -> None:
        fcntl.ioctl(self.fd, HIDIOCSOUTPUT(len(data)), bytearray(data))

    def get_input(self, report_id: int, size: int) -> bytes:
        buf = bytearray(size)
        buf[0] = report_id
        fcntl.ioctl(self.fd, HIDIOCGINPUT(size), buf)
        return bytes(buf)

    def write(self, data: bytes) -> None:
        os.write(self.fd, data)

    def read(self, size: int, timeout: float) -> bytes:
        ready, _, _ = select.select([self.fd], [], [], timeout)
        return os.read(self.fd, size) if ready else b""

    def drain(self) -> None:
        while self.read(64, 0):
            pass


# ---------------------------------------------------------------------------
# Alienware AW-ELC Chassis Controller (187c:0550 / 187c:0551) — API v4
# ---------------------------------------------------------------------------

ELC_VENDOR = 0x187C
ELC_PRODUCTS = (0x0550, 0x0551)
ELC_REPORT_SIZE = 33
ELC_ZONES_PER_PACKET = 28
ELC_ONE_COLOR_ZONES = 26

CMD_REPORT = 0x20
CMD_USER_ANIMATION = 0x21
CMD_POWER_ANIMATION = 0x22
CMD_SELECT_ZONES = 0x23
CMD_ADD_ACTION = 0x24
CMD_DIM = 0x26
CMD_SET_ONE_COLOR = 0x27

ANIM_NEW = 0x0001
ANIM_FINISH_SAVE = 0x0002
ANIM_FINISH_PLAY = 0x0003
ANIM_REMOVE = 0x0004
ANIM_PLAY = 0x0005

SLOT_VOLATILE = 0xFFFF

MODE_COLOR = 0
MODE_PULSE = 1
MODE_MORPH = 2


@dataclass(frozen=True)
class ELCAction:
    mode: int
    duration: int  # ms
    tempo: int
    color: RGB


class ELCController:
    """Alienware AW-ELC controller for chassis LEDs (41 zones on Area-51 AA16250)."""

    def __init__(self) -> None:
        path, self.product = find_hidraw(ELC_VENDOR, ELC_PRODUCTS)
        self.dev = HidRaw(path)
        self._use_ioctl = True
        self.platform = 0
        self.zone_count = 0

    def close(self) -> None:
        self.dev.close()

    def __enter__(self) -> "ELCController":
        return self

    def __exit__(self, *args) -> None:
        self.close()

    def transfer(self, payload: bytes, delay: float = 0.008, expect_reply: bool = True) -> bytes:
        report = bytes([0]) + payload.ljust(ELC_REPORT_SIZE, b"\0")
        if self._use_ioctl:
            try:
                self.dev.set_output(report)
                if delay > 0:
                    time.sleep(delay)
                if expect_reply:
                    return self.dev.get_input(0, ELC_REPORT_SIZE + 1)[1:]
                return b""
            except OSError:
                self._use_ioctl = False
        self.dev.drain()
        self.dev.write(report)
        if delay > 0:
            time.sleep(delay)
        if expect_reply:
            return self.dev.read(ELC_REPORT_SIZE, 0.5)
        return b""

    def firmware(self) -> str:
        r = self.transfer(bytes((0x03, CMD_REPORT, 0x00)), delay=0.01)
        return f"{r[3]}.{r[4]}.{r[5]}" if len(r) > 5 else "?"

    def configuration(self) -> tuple[int, int]:
        r = self.transfer(bytes((0x03, CMD_REPORT, 0x02)), delay=0.01)
        if len(r) < 6 or r[1] != CMD_REPORT or not r[5]:
            raise RuntimeError(f"Unexpected AW-ELC configuration response: {r[:8].hex()}")
        self.platform = (r[3] << 8) | r[4]
        self.zone_count = r[5]
        return self.platform, self.zone_count

    def _anim_cmd(self, cmd: int, sub: int, slot: int, delay: float = 0.008) -> bytes:
        return self.transfer(
            bytes((0x03, cmd, sub >> 8, sub & 0xFF, slot >> 8, slot & 0xFF)),
            delay=delay,
        )

    def _select_zones(self, zones: list[int]) -> None:
        for page, start in enumerate(range(0, len(zones), ELC_ZONES_PER_PACKET)):
            chunk = zones[start : start + ELC_ZONES_PER_PACKET]
            self.transfer(
                bytes((0x03, CMD_SELECT_ZONES, 0x01, page, len(chunk))) + bytes(chunk),
                delay=0.002,
                expect_reply=False,
            )

    def _add_actions(self, actions: tuple[ELCAction, ...]) -> None:
        for start in range(0, len(actions), 3):
            payload = bytearray((0x03, CMD_ADD_ACTION))
            for act in actions[start : start + 3]:
                dur = max(1, min(65535, int(act.duration)))
                tempo = max(1, min(65535, int(act.tempo)))
                r, g, b = (max(0, min(255, int(v))) for v in act.color)
                payload += bytes((act.mode, dur >> 8, dur & 0xFF, tempo >> 8, tempo & 0xFF, r, g, b))
            self.transfer(bytes(payload), delay=0.002, expect_reply=False)

    def _set_one_color(self, zones: list[int], color: RGB) -> None:
        r, g, b = (max(0, min(255, int(v))) for v in color)
        for start in range(0, len(zones), ELC_ONE_COLOR_ZONES):
            chunk = zones[start : start + ELC_ONE_COLOR_ZONES]
            self.transfer(
                bytes((0x03, CMD_SET_ONE_COLOR, r, g, b, 0x00, len(chunk))) + bytes(chunk),
                delay=0.002,
                expect_reply=False,
            )

    def play(self, groups: list[tuple[list[int], tuple[ELCAction, ...]]]) -> None:
        """Upload and immediately start a volatile animation (slot 0xFFFF)."""
        # Consolidate pure single-color groups sharing the same RGB to cut packet count drastically
        static_by_rgb: dict[RGB, list[int]] = {}
        animated: list[tuple[list[int], tuple[ELCAction, ...]]] = []

        for zones, actions in groups:
            clean_zones = sorted({z for z in zones if 0 <= z <= 255})
            if not clean_zones or not actions:
                continue
            if len(actions) == 1 and actions[0].mode == MODE_COLOR:
                static_by_rgb.setdefault(actions[0].color, []).extend(clean_zones)
            else:
                animated.append((clean_zones, actions))

        self._anim_cmd(CMD_USER_ANIMATION, ANIM_REMOVE, SLOT_VOLATILE, delay=0.005)
        self._anim_cmd(CMD_USER_ANIMATION, ANIM_NEW, SLOT_VOLATILE, delay=0.005)

        for color, zones in static_by_rgb.items():
            uniq = sorted(set(zones))
            # Use standard zone+action when mixing with animated groups or pure 0x27 when static-only
            if not animated:
                self._set_one_color(uniq, color)
            else:
                self._select_zones(uniq)
                self._add_actions((ELCAction(MODE_COLOR, 1000, 100, color),))

        for zones, actions in animated:
            self._select_zones(zones)
            self._add_actions(actions)

        self._anim_cmd(CMD_USER_ANIMATION, ANIM_FINISH_PLAY, SLOT_VOLATILE, delay=0.03)

    def set_brightness(self, percent: int, zones: list[int]) -> None:
        dim = 100 - max(0, min(100, int(percent)))
        uniq = sorted({z for z in zones if 0 <= z <= 255})
        for page, start in enumerate(range(0, len(uniq), ELC_ZONES_PER_PACKET)):
            chunk = uniq[start : start + ELC_ZONES_PER_PACKET]
            self.transfer(
                bytes((0x03, CMD_DIM, dim, page, len(chunk))) + bytes(chunk),
                delay=0.005,
            )

    def set_power_button_states(
        self,
        led_id: int,
        ac_color: RGB,
        dc_color: RGB | None = None,
    ) -> None:
        """Configure the controller's AC/Battery power button slots (0x5B..0x60)."""
        dc = dc_color if dc_color is not None else ac_color
        black: RGB = (0, 0, 0)
        slot_specs: dict[int, tuple[ELCAction, ...]] = {
            0x5B: (ELCAction(MODE_MORPH, 1000, 100, ac_color), ELCAction(MODE_MORPH, 1000, 100, black)),
            0x5C: (ELCAction(MODE_COLOR, 1000, 100, ac_color),),
            0x5D: (ELCAction(MODE_MORPH, 1000, 100, ac_color), ELCAction(MODE_MORPH, 1000, 100, dc)),
            0x5E: (ELCAction(MODE_MORPH, 1000, 100, dc), ELCAction(MODE_MORPH, 1000, 100, black)),
            0x5F: (ELCAction(MODE_COLOR, 1000, 100, dc),),
            0x60: (ELCAction(MODE_PULSE, 1000, 500, dc),),
        }
        for slot, actions in slot_specs.items():
            self._anim_cmd(CMD_POWER_ANIMATION, ANIM_REMOVE, slot, delay=0.008)
            self._anim_cmd(CMD_POWER_ANIMATION, ANIM_NEW, slot, delay=0.008)
            self._select_zones([led_id])
            self._add_actions(actions)
            self._anim_cmd(CMD_POWER_ANIMATION, ANIM_FINISH_SAVE, slot, delay=0.015)
        self._anim_cmd(CMD_USER_ANIMATION, ANIM_PLAY, 0x0061, delay=0.02)

    def restore_factory_power_button(self, led_id: int = 27) -> None:
        """Restore Dell's official AA16250 AC (Cyan #00F0F0) / Battery (Amber #FF9000) power states."""
        self.set_power_button_states(led_id, (0, 0xF0, 0xF0), (0xFF, 0x90, 0x00))


# ---------------------------------------------------------------------------
# Darfon Per-Key RGB Keyboard Controller (0d62:1bbc) — API v5
# ---------------------------------------------------------------------------

KB_VENDOR = 0x0D62
KB_REPORT_ID = 0xCC
KB_REPORT_SIZE = 64
KB_COLUMNS = 20
KB_MAX_KEY_ID = 139
KB_MODE_CUSTOM = 0x8C

# Hardware effect code -> (opcode, rainbow_flag, colors_used, ((fast_spd, fast_p), (med_spd, med_p), (slow_spd, slow_p)))
KB_HW_EFFECTS: dict[str, tuple[int, int, int, tuple[tuple[int, int], tuple[int, int], tuple[int, int]]]] = {
    "static":       (0x01, 0, 1, ((1, 1), (1, 1), (1, 1))),
    "breathing":    (0x02, 0, 1, ((1, 2), (7, 5), (9, 6))),
    "rainbow_wave": (0x03, 1, 0, ((2, 2), (5, 5), (9, 6))),
    "color_wave":   (0x03, 0, 1, ((2, 2), (5, 5), (9, 6))),
    "morph":        (0x04, 0, 2, ((2, 2), (5, 5), (9, 6))),
    "pulse":        (0x08, 0, 1, ((2, 2), (5, 5), (9, 6))),
    "mix_pulse":    (0x09, 0, 2, ((2, 2), (5, 5), (9, 6))),
    "scanner":      (0x0A, 0, 1, ((4, 5), (7, 6), (0x0F, 7))),
    "spectrum":     (0x0E, 1, 0, ((2, 4), (6, 1), (7, 2))),
}
KB_SPEEDS = ("fast", "medium", "slow")


class DarfonKeyboard:
    """Darfon per-key RGB keyboard controller via hidraw feature report 0xCC."""

    def __init__(self) -> None:
        path, self.product = find_hidraw(KB_VENDOR)
        self.dev = HidRaw(path)

    def close(self) -> None:
        self.dev.close()

    def __enter__(self) -> "DarfonKeyboard":
        return self

    def __exit__(self, *args) -> None:
        self.close()

    def _write(self, *command: int, at: dict[int, bytes] | None = None) -> None:
        report = bytearray(KB_REPORT_SIZE)
        report[0] = KB_REPORT_ID
        report[1 : 1 + len(command)] = bytes(command)
        for pos, data in (at or {}).items():
            report[pos : pos + len(data)] = data
        self.dev.set_feature(bytes(report))

    def _query(self, command: int) -> bytes:
        self._write(command)
        time.sleep(0.015)
        return self.dev.get_feature(KB_REPORT_ID, KB_REPORT_SIZE)

    def status(self) -> int:
        return self._query(0x94)[2]

    def _prepare(self) -> None:
        if self.status() == KB_MODE_CUSTOM:
            self._write(0x8C, 0x10)
            for slot in (1, 2, 5, 8, 9, 0x0E):
                self._write(0x8C, 0x01, slot)

    def _set_brightness(self, percent: int, color: RGB = (0, 0, 0)) -> None:
        percent = max(0, min(100, int(percent)))
        level = percent * 255 // 100
        self._write(0x8B, 0x01, level, 0x00, *color)
        self._write(0x83, 0x38, 0x9C, min(level, 0xFE))

    def set_effect(
        self,
        name: str,
        speed: str,
        color1: RGB,
        brightness: int,
        color2: RGB | None = None,
    ) -> None:
        self._prepare()
        opcode, flag, _, paces = KB_HW_EFFECTS.get(name, KB_HW_EFFECTS["static"])
        speed_idx = KB_SPEEDS.index(speed) if speed in KB_SPEEDS else 1
        pace = paces[speed_idx]
        c2 = color2 if color2 is not None else color1
        report = bytearray(21)
        report[0:8] = bytes((opcode, pace[0], 0, 0, 1, 1, 1, flag))
        report[8:14] = bytes((*color1, *c2))
        report[14] = pace[1]
        self._write(0x80, at={2: bytes(report)})
        self._set_brightness(brightness)

    def set_colors(self, colors: dict[int, RGB], brightness: int) -> None:
        """Apply per-key RGB map: {led_id (0..139): (r, g, b)}."""
        self._prepare()
        self._query(0x93)
        clean = {
            int(led): (max(0, min(255, int(c[0]))), max(0, min(255, int(c[1]))), max(0, min(255, int(c[2]))))
            for led, c in colors.items()
            if 0 <= int(led) <= KB_MAX_KEY_ID
        }
        enabled = bytearray(KB_MAX_KEY_ID + 1)
        for led in clean:
            enabled[led] = 1
        for cmd, start in ((0x05, 0), (0x06, 60), (0x07, 120)):
            self._write(0x8C, cmd, 0x00, at={4: bytes(enabled[start : start + 60])})
        first = next(iter(clean.values()), (0, 0, 0))
        self._write(
            0x8C, 0x01, 0x01, 0x01, 0x00, 0x00, 0x01, 0x01, 0x01,
            at={11: bytes((*first, *first, 1))},
        )
        items = list(clean.items())
        for start in range(0, len(items), 15):
            blocks = b"".join(bytes((led + 1, *rgb)) for led, rgb in items[start : start + 15])
            self._write(0x8C, 0x02, 0x00, at={4: blocks})
        self._write(0x8C, 0x13)
        self._set_brightness(brightness, first)


# ---------------------------------------------------------------------------
# Read-only telemetry (alienware_wmi hwmon + DMI)
# ---------------------------------------------------------------------------

def _read_text(path: str) -> str | None:
    try:
        with open(path, encoding="utf-8") as fh:
            return fh.read().strip()
    except OSError:
        return None


def system_info() -> dict:
    model = _read_text("/sys/class/dmi/id/product_name") or "Alienware"
    hwmon = None
    for p in glob.glob("/sys/class/hwmon/hwmon*/name"):
        if _read_text(p) == "alienware_wmi":
            hwmon = os.path.dirname(p)
            break
    temps: dict[str, float] = {}
    fans: list[dict] = []
    if hwmon:
        for p in sorted(glob.glob(f"{hwmon}/temp*_input")):
            lbl = _read_text(p.replace("_input", "_label")) or os.path.basename(p)
            val = _read_text(p)
            if val:
                temps[lbl] = int(val) / 1000.0
        for p in sorted(glob.glob(f"{hwmon}/fan*_input")):
            pref = p[: -len("_input")]
            lbl = _read_text(pref + "_label") or os.path.basename(pref)
            rpm = int(_read_text(p) or 0)
            fans.append({"label": lbl, "rpm": rpm})
        # Disambiguate duplicate fan labels (CPU Fan 1/2, GPU Fan 1/2)
        seen: dict[str, int] = {}
        totals: dict[str, int] = {}
        for f in fans:
            totals[f["label"]] = totals.get(f["label"], 0) + 1
        for f in fans:
            base = f["label"]
            if totals[base] > 1:
                seen[base] = seen.get(base, 0) + 1
                f["label"] = f"{base} {seen[base]}"
    return {"model": model, "temps": temps, "fans": fans}
