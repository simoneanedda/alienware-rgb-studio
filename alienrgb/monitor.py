"""Lightweight background daemon: restores saved RGB lighting on login and after suspend/resume."""

from __future__ import annotations

import signal
import sys
import time

from .config import load_config
from .engine import apply_all


def _apply_saved(reason: str) -> None:
    cfg = load_config()
    errs = apply_all(cfg, target="all")
    if errs:
        print(f"[alienrgb-monitor] ({reason}) errori: {'; '.join(errs)}", file=sys.stderr, flush=True)
    else:
        print(f"[alienrgb-monitor] ({reason}) luci ripristinate.", flush=True)


def run_monitor() -> int:
    """Apply saved lighting immediately, then listen to logind PrepareForSleep for resume restore."""
    _apply_saved("startup")

    try:
        from gi.repository import Gio, GLib
    except Exception as err:
        print(f"[alienrgb-monitor] Gio/GLib non disponibile ({err}); solo ripristino iniziale.", file=sys.stderr)
        return 0

    loop = GLib.MainLoop()

    def _on_signal(*_args):
        loop.quit()

    signal.signal(signal.SIGTERM, _on_signal)
    signal.signal(signal.SIGINT, _on_signal)

    try:
        bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)

        def _on_prepare_for_sleep(_conn, _sender, _obj_path, _iface, _signal_name, params):
            try:
                going_to_sleep = bool(params.unpack()[0])
            except Exception:
                return
            if not going_to_sleep:
                # Resumed from sleep: wait briefly for USB HID controllers to re-initialize
                def _delayed():
                    _apply_saved("resume")
                    return False

                GLib.timeout_add(1500, _delayed)

        bus.signal_subscribe(
            "org.freedesktop.login1",
            "org.freedesktop.login1.Manager",
            "PrepareForSleep",
            "/org/freedesktop/login1",
            None,
            Gio.DBusSignalFlags.NONE,
            _on_prepare_for_sleep,
        )
    except Exception as err:
        print(f"[alienrgb-monitor] Impossibile sottoscrivere PrepareForSleep: {err}", file=sys.stderr, flush=True)
        # Keep alive? No need if DBus unavailable; exit cleanly after startup restore
        return 0

    loop.run()
    return 0
