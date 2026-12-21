"""BIOS / ACPI WMI firmware controls for Alienware Touchpad Backlight (Always On / Auto Off / Disabled).

Supports BOTH official Dell firmware interfaces automatically:
  1. Linux kernel `dell-wmi-sysman` attribute `TouchpadBacklight`
     (/sys/class/firmware-attributes/dell-wmi-sysman/attributes/TouchpadBacklight)
  2. Dell AWCC WMI method `AWCCWmiMethodFunction.TouchpadBacklightStatus`
     (GUID A70591CE-A997-11DA-B012-B622A1EF5492, ACPI WMAX via `acpi_call`),
     with dynamic WmiMethodId discovery directly from the BIOS binary MOF (bmof).
"""

from __future__ import annotations

import glob
import json
import os
import re
import shutil
import struct
import subprocess
from typing import Any

from .config import CONFIG_DIR

FIRMWARE_ATTR_DIR = "/sys/class/firmware-attributes/dell-wmi-sysman/attributes"
SYSMAN_TP_DIR = os.path.join(FIRMWARE_ATTR_DIR, "TouchpadBacklight")
WMAX_GUID = "A70591CE-A997-11DA-B012-B622A1EF5492"
CACHE_PATH = os.path.join(CONFIG_DIR, "firmware_cache.json")

# Canonical mode keys <-> labels <-> Dell sysman values <-> AWCC WMI state codes
TP_MODES: dict[str, tuple[str, str, int]] = {
    "always_on": ("Sempre accesa", "AlwaysOn", 1),
    "auto_off":  ("Auto-off (10s)", "AutoOff", 2),
    "disabled":  ("Disabilitata", "Disabled", 0),
}
_SYSMAN_TO_MODE = {v[1]: k for k, v in TP_MODES.items()}
_WMI_CODE_TO_MODE = {v[2]: k for k, v in TP_MODES.items()}

_CLI_BIN = os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))),
    "bin",
    "alienrgb",
)


def _read_text(path: str) -> str | None:
    try:
        with open(path, encoding="utf-8") as fh:
            return fh.read().strip()
    except OSError:
        return None


def get_bios_info() -> dict[str, str]:
    return {
        "version": _read_text("/sys/class/dmi/id/bios_version") or "?",
        "date": _read_text("/sys/class/dmi/id/bios_date") or "",
        "model": _read_text("/sys/class/dmi/id/product_name") or "Alienware",
    }


# ---------------------------------------------------------------------------
# Pure-Python BMOF (FOMB / DriveSpace DS-1) method-ID extractor
# ---------------------------------------------------------------------------

def decompress_bmof(raw: bytes) -> bytes:
    """Decompress a Linux WMI `bmof` binary blob (FOMB + DriveSpace DS-1)."""
    if len(raw) < 20 or raw[:4] != b"FOMB":
        return b""
    _comp_sz, uncomp_sz = struct.unpack("<II", raw[8:16])
    if raw[16:20] != b"DS\x00\x01":
        return b""
    src = raw[20:]
    bit_pos = 0

    def rd_bits(n: int) -> int:
        nonlocal bit_pos
        val = 0
        for i in range(n):
            bi = bit_pos >> 3
            if bi >= len(src):
                return 0
            val |= (((src[bi] >> (bit_pos & 7)) & 1) << i)
            bit_pos += 1
        return val

    out = bytearray()
    while len(out) < uncomp_sz and (bit_pos >> 3) < len(src):
        tag = rd_bits(2)
        if tag == 1:
            out.append(rd_bits(7) | 0x80)
        elif tag == 2:
            out.append(rd_bits(7))
        else:
            if tag == 0:
                off = rd_bits(6)
                if off == 0:
                    break
            else:
                if rd_bits(1) == 0:
                    off = rd_bits(8) + 64
                else:
                    off = rd_bits(12) + 320
                    if off == 4415:
                        continue  # DS-1 512-byte sector boundary
            if rd_bits(1) == 1:
                length = 2
            else:
                nbits = 1
                while rd_bits(1) == 0 and nbits < 16:
                    nbits += 1
                length = (1 << nbits) + rd_bits(nbits) + 1
            for _ in range(length):
                if off <= len(out):
                    out.append(out[-off])
                else:
                    return bytes(out)
    return bytes(out)


def parse_bmof_methods(raw: bytes) -> dict[str, int]:
    """Return {WMI method name: WmiMethodId} parsed directly from a BIOS bmof file."""
    buf = decompress_bmof(raw)
    if not buf:
        return {}
    methods: dict[str, int] = {}
    wmi_pat = "WmiMethodId\0".encode("utf-16le")
    pos = 0
    while True:
        idx = buf.find(b"\x0d\x20\x00\x00\x00\x00\x00\x00", pos)
        if idx == -1 or idx < 4:
            break
        rec_start = idx - 4
        rec_len, _mtype, _unk, name_len, _data_off = struct.unpack("<5I", buf[rec_start : rec_start + 20])
        if 20 < rec_len <= len(buf) - rec_start and 2 <= name_len <= 256 and (name_len % 2) == 0:
            name_bytes = buf[rec_start + 20 : rec_start + 20 + name_len]
            rec = buf[rec_start : rec_start + rec_len]
            widx = rec.find(wmi_pat)
            if widx != -1 and widx + len(wmi_pat) + 4 <= len(rec):
                mname = name_bytes.decode("utf-16le", "ignore").rstrip("\x00")
                mid = struct.unpack("<I", rec[widx + len(wmi_pat) : widx + len(wmi_pat) + 4])[0]
                if mname and mname.isidentifier():
                    methods[mname] = mid
                    pos = rec_start + rec_len
                    continue
        pos = idx + 4
    return methods


# ---------------------------------------------------------------------------
# WMAX ACPI path & sibling BMOF discovery
# ---------------------------------------------------------------------------

def find_wmax_info() -> dict[str, str | None]:
    """Locate the Alienware WMAX WMI bus device, sibling bmof path, and ACPI method path."""
    wmax_link = f"/sys/bus/wmi/devices/{WMAX_GUID}"
    if not os.path.exists(wmax_link):
        return {"bmof": None, "acpi_method": None}
    wmax_real = os.path.realpath(wmax_link)
    bus_dir = os.path.dirname(wmax_real)
    obj_id = _read_text(os.path.join(wmax_real, "object_id")) or "AX"
    fw_path = _read_text(os.path.join(bus_dir, "device", "firmware_node", "path"))
    acpi_method = None
    if fw_path:
        # Normalize padded ACPI root/segments like \_SB_.AMWW -> \_SB.AMWW.WMAX
        clean = fw_path.replace("\\_SB_", "\\_SB")
        acpi_method = f"{clean}.WM{obj_id}"
    bmofs = sorted(glob.glob(os.path.join(bus_dir, "05901221-D566-11D1-B2F0-00A0C9062910*", "bmof")))
    return {"bmof": bmofs[0] if bmofs else None, "acpi_method": acpi_method}


def _eval_acpi_call(call_str: str) -> int:
    """Invoke an ACPI method via /proc/acpi/call (requires root & acpi_call module)."""
    if not os.path.exists("/proc/acpi/call"):
        res = subprocess.run(["modprobe", "acpi_call"], capture_output=True, text=True)
        if res.returncode != 0 or not os.path.exists("/proc/acpi/call"):
            raise RuntimeError(
                "Modulo kernel acpi_call non disponibile (installa acpi-call-dkms o verifica Secure Boot)."
            )
    with open("/proc/acpi/call", "w", encoding="utf-8") as fh:
        fh.write(call_str)
    raw = open("/proc/acpi/call", "r", encoding="utf-8").read().replace("\x00", "").strip()
    if raw.lower().startswith("error"):
        raise RuntimeError(f"Errore ACPI WMAX: {raw}")
    if raw.startswith("0x") or raw.startswith("0X"):
        return int(raw, 16)
    if raw.startswith("{"):
        bs = [int(x.strip(), 16) for x in raw.strip("{}").split(",") if x.strip()]
        return int.from_bytes(bytes(bs[:4]), "little")
    return int(raw, 0)


# ---------------------------------------------------------------------------
# Root-level operations (run directly when uid == 0, or via pkexec helper)
# ---------------------------------------------------------------------------

def sysman_has_touchpad_backlight() -> bool:
    pv = _read_text(os.path.join(SYSMAN_TP_DIR, "possible_values")) or ""
    return bool(pv)


def root_probe_touchpad_backlight() -> dict[str, Any]:
    """Full probe (must run as root to inspect BMOF and current_value)."""
    bios = get_bios_info()
    # 1. Preferred: dell-wmi-sysman TouchpadBacklight attribute
    if sysman_has_touchpad_backlight():
        cur_raw = _read_text(os.path.join(SYSMAN_TP_DIR, "current_value")) or ""
        return {
            "supported": True,
            "backend": "dell-wmi-sysman",
            "mode": _SYSMAN_TO_MODE.get(cur_raw),
            "raw_value": cur_raw,
            "bios_version": bios["version"],
            "bios_date": bios["date"],
            "method_id": None,
            "acpi_method": None,
        }

    # 2. AWCC WMI method: AWCCWmiMethodFunction.TouchpadBacklightStatus
    wmax = find_wmax_info()
    bmof_path = wmax["bmof"]
    acpi_method = wmax["acpi_method"]
    method_id: int | None = None
    if bmof_path and os.path.exists(bmof_path):
        try:
            methods = parse_bmof_methods(open(bmof_path, "rb").read())
            method_id = methods.get("TouchpadBacklightStatus")
        except OSError:
            method_id = None

    if method_id is not None and acpi_method:
        mode = None
        err = None
        try:
            # CMD_GET = 0x01 -> buffer [0x01, 0x00, 0x00, 0x00]
            res = _eval_acpi_call(f"{acpi_method} 0 0x{method_id:x} b01000000")
            if (res & 0xFF) == 1:
                mode = _WMI_CODE_TO_MODE.get((res >> 8) & 0xFF)
        except Exception as exc:
            err = str(exc)
        return {
            "supported": True,
            "backend": "awcc-wmi",
            "mode": mode,
            "bios_version": bios["version"],
            "bios_date": bios["date"],
            "method_id": method_id,
            "acpi_method": acpi_method,
            "error": err,
        }

    return {
        "supported": False,
        "backend": "none",
        "mode": None,
        "bios_version": bios["version"],
        "bios_date": bios["date"],
        "method_id": None,
        "acpi_method": acpi_method,
    }


def root_set_touchpad_backlight(mode: str) -> dict[str, Any]:
    """Set touchpad backlight mode ('always_on', 'auto_off', 'disabled') as root."""
    if mode not in TP_MODES:
        raise ValueError(f"Modalità touchpad non valida: {mode!r}")
    _label, sysman_val, wmi_code = TP_MODES[mode]
    info = root_probe_touchpad_backlight()
    if not info["supported"]:
        raise RuntimeError(
            f"Controllo TouchpadBacklight non presente nel BIOS {info['bios_version']} "
            "(Dell ha aggiunto il supporto su Area-51 AA16250 dal BIOS 2.2.0+)."
        )

    if info["backend"] == "dell-wmi-sysman":
        with open(os.path.join(SYSMAN_TP_DIR, "current_value"), "w", encoding="utf-8") as fh:
            fh.write(sysman_val)
        info["mode"] = mode
        return info

    if info["backend"] == "awcc-wmi":
        acpi_method = info["acpi_method"]
        method_id = info["method_id"]
        # CMD_SET = 0x02, state byte in byte 1 -> arg2 = (state << 8) | 0x02
        buf_hex = f"02{wmi_code:02x}0000"
        res = _eval_acpi_call(f"{acpi_method} 0 0x{method_id:x} b{buf_hex}")
        if (res & 0xFF) != 1:
            raise RuntimeError(f"Il firmware ha rifiutato il comando WMI TouchpadBacklightStatus (risposta: 0x{res:x})")
        info["mode"] = mode
        return info

    raise RuntimeError("Backend firmware sconosciuto")


# ---------------------------------------------------------------------------
# User-space cache & privilege escalation wrapper (pkexec)
# ---------------------------------------------------------------------------

def load_firmware_cache() -> dict[str, Any]:
    try:
        with open(CACHE_PATH, encoding="utf-8") as fh:
            data = json.load(fh)
            if isinstance(data, dict) and data.get("bios_version") == get_bios_info()["version"]:
                return data
    except (OSError, ValueError):
        pass
    return {}


def save_firmware_cache(info: dict[str, Any]) -> None:
    try:
        os.makedirs(CONFIG_DIR, exist_ok=True)
        tmp = f"{CACHE_PATH}.{os.getpid()}.tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(info, fh, indent=2)
        os.replace(tmp, CACHE_PATH)
    except OSError:
        pass


def quick_touchpad_backlight_info() -> dict[str, Any]:
    """Non-blocking, zero-password status check suitable for GUI startup."""
    bios = get_bios_info()
    if sysman_has_touchpad_backlight():
        cached = load_firmware_cache()
        return {
            "supported": True,
            "checked": True,
            "backend": "dell-wmi-sysman",
            "mode": cached.get("mode"),
            "bios_version": bios["version"],
            "bios_date": bios["date"],
        }
    cached = load_firmware_cache()
    if cached:
        out = dict(cached)
        out["checked"] = True
        return out
    return {
        "supported": None,  # Not yet probed via root BMOF on this BIOS version
        "checked": False,
        "backend": "unknown",
        "mode": None,
        "bios_version": bios["version"],
        "bios_date": bios["date"],
    }


def _run_privileged(action: str, mode: str | None = None) -> dict[str, Any]:
    if os.geteuid() == 0:
        if action == "probe":
            return root_probe_touchpad_backlight()
        if action == "set" and mode:
            return root_set_touchpad_backlight(mode)
        raise ValueError(f"Azione non valida: {action}")

    pkexec = shutil.which("pkexec")
    if not pkexec:
        raise RuntimeError("pkexec non trovato: esegui il comando con sudo dal terminale.")
    cmd = [pkexec, _CLI_BIN, "_fw-touchpad", action]
    if mode:
        cmd.append(mode)
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "").strip()
        if proc.returncode in (126, 127) or "dismissed" in err.lower() or "not authorized" in err.lower():
            raise RuntimeError("Autorizzazione amministratore annullata.")
        raise RuntimeError(err or f"Comando privilegiato fallito (codice {proc.returncode})")
    data = json.loads(proc.stdout.strip())
    if "error_fatal" in data:
        raise RuntimeError(data["error_fatal"])
    save_firmware_cache(data)
    return data


def probe_touchpad_backlight() -> dict[str, Any]:
    """Run privileged BIOS/WMI probe and cache result for the current BIOS version."""
    info = _run_privileged("probe")
    info["checked"] = True
    return info


def set_touchpad_backlight(mode: str) -> dict[str, Any]:
    """Apply touchpad backlight mode ('always_on', 'auto_off', 'disabled') via BIOS/WMI."""
    info = _run_privileged("set", mode)
    info["checked"] = True
    return info
