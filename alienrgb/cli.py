"""Command-line interface for Alienware RGB Studio (alienrgb)."""

from __future__ import annotations

import argparse
import json
import re
import sys

from . import __version__
from .aa16250 import (
    ALL_CHASSIS_LEDS,
    CHASSIS_LED_NAMES,
    CHASSIS_MODES,
    CHASSIS_ZONE_MAP,
    CHASSIS_ZONES,
    FULL_THEMES,
    KEY_ID_TO_LEDS,
    KEYBOARD_MODES,
    SPEED_ORDER,
)
from .config import (
    apply_solid_color_to_config,
    apply_theme_to_config,
    load_config,
    load_scene,
    save_config,
    save_scene,
)
from .engine import (
    apply_all,
    apply_power_button_persistent,
    probe_hardware,
    restore_factory_power_button,
)
from .firmware import (
    TP_MODES,
    get_bios_info,
    probe_touchpad_backlight,
    quick_touchpad_backlight_info,
    root_probe_touchpad_backlight,
    root_set_touchpad_backlight,
    set_touchpad_backlight,
)
from .hardware import system_info

_HEX_RE = re.compile(r"^#?[0-9a-fA-F]{6}$")


def _parse_hex(val: str) -> str:
    if not _HEX_RE.match(val.strip()):
        raise argparse.ArgumentTypeError(f"Colore esadecimale non valido: {val!r} (esempio: 00e5ff o #ff0080)")
    return "#" + val.strip().lstrip("#").lower()


def _emit_errors(errors: list[str]) -> int:
    for err in errors:
        print(f"Errore: {err}", file=sys.stderr)
    return 1 if errors else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="alienrgb",
        description="Alienware RGB Studio — Controllo completo dei 134 LED di Alienware 16 Area-51 (AA16250)",
    )
    parser.add_argument("--version", action="version", version=f"alienrgb {__version__}")
    sub = parser.add_subparsers(dest="cmd")

    sub.add_parser("gui", help="Apri l'interfaccia grafica (predefinito se eseguito senza argomenti)")
    sub.add_parser("probe", help="Verifica i controller USB HID collegati")
    sub.add_parser("status", help="Mostra stato hardware, temperature, ventole e configurazione attuale")
    sub.add_parser("apply", help="Riapplica la configurazione salvata ai LED")
    sub.add_parser("on", help="Accendi tutti i LED")
    sub.add_parser("off", help="Spegni tutti i LED")
    sub.add_parser("toggle", help="Alterna accensione/spegnimento di tutti i LED")
    sub.add_parser("monitor", help="Avvia il demone leggero di ripristino automatico al login/risveglio")

    p_br = sub.add_parser("brightness", help="Imposta luminosità globale (0-100)")
    p_br.add_argument("percent", type=int, choices=range(0, 101), metavar="0-100")
    p_br.add_argument("--target", choices=("all", "keyboard", "chassis"), default="all")

    p_col = sub.add_parser("color", help="Imposta un colore statico su TUTTI i 134 LED del PC")
    p_col.add_argument("hex_color", type=_parse_hex, metavar="RRGGBB")

    p_theme = sub.add_parser("theme", help="Applica un tema completo a tastiera e chassis")
    p_theme.add_argument("name", choices=[t["id"] for t in FULL_THEMES])

    p_eff = sub.add_parser("effect", help="Imposta un effetto su tastiera e/o chassis")
    p_eff.add_argument("mode", choices=("static", "gradient", "aurora", "rainbow_wave", "spectrum", "breathing", "morph", "pulse", "scanner", "off"))
    p_eff.add_argument("--color", type=_parse_hex, default=None)
    p_eff.add_argument("--color2", type=_parse_hex, default=None)
    p_eff.add_argument("--speed", choices=SPEED_ORDER, default=None)
    p_eff.add_argument("--target", choices=("all", "keyboard", "chassis"), default="all")

    p_zone = sub.add_parser("zone", help="Configura una singola zona (keyboard, shelf, touchpad, logo, fan1, fan2, power)")
    p_zone.add_argument("zone_name", choices=("keyboard", *[z.key for z in CHASSIS_ZONES]))
    p_zone.add_argument("color", help="Colore esadecimale (es. ff0080) oppure 'off' oppure 'firmware' (solo power)")
    p_zone.add_argument("--mode", default=None, help="Modalità opzionale (color, gradient, aurora, rainbow_wave, breathing, spectrum, morph, pulse, scanner)")
    p_zone.add_argument("--color2", type=_parse_hex, default=None)
    p_zone.add_argument("--speed", choices=SPEED_ORDER, default=None)

    p_led = sub.add_parser("led", help="Imposta il colore di uno specifico LED dello chassis (0..40)")
    p_led.add_argument("led_id", type=int, choices=ALL_CHASSIS_LEDS, metavar="0-40")
    p_led.add_argument("hex_color", type=_parse_hex, metavar="RRGGBB")

    p_key = sub.add_parser("key", help="Imposta il colore di un singolo tasto della tastiera (es. w, esc, enter, f1)")
    p_key.add_argument("key_name", help="Nome tasto (es. w, a, s, d, esc, enter, f1..f12) oppure ID LED numerico (0..139)")
    p_key.add_argument("hex_color", type=_parse_hex, metavar="RRGGBB")

    p_pwr = sub.add_parser("power-led", help="Imposta in modo persistente il tasto Power (LED 27) negli stati AC/Batteria")
    p_pwr.add_argument("color", help="Colore AC esadecimale oppure 'factory' per ripristinare Ciano/Ambra Dell")
    p_pwr.add_argument("--battery", type=_parse_hex, default=None, help="Colore opzionale su batteria")

    p_tp = sub.add_parser("touchpad-backlight", help="Imposta comportamento luce touchpad via BIOS/WMI (always-on, auto-off, disabled, status)")
    p_tp.add_argument("state", nargs="?", default="status", choices=("status", "always-on", "auto-off", "disabled"))

    # Internal helper invoked via pkexec
    p_fw = sub.add_parser("_fw-touchpad", help=argparse.SUPPRESS)
    p_fw.add_argument("action", choices=("probe", "set"))
    p_fw.add_argument("mode", nargs="?", default=None)

    sub.add_parser("scenes", help="Elenca le scene salvate")
    p_sc = sub.add_parser("scene", help="Carica o salva una scena")
    p_sc.add_argument("name", help="Nome della scena")
    p_sc.add_argument("--save", action="store_true", help="Salva la configurazione corrente con questo nome")

    args = parser.parse_args(argv)

    if args.cmd in (None, "gui"):
        from .gui import run_gui

        return run_gui()

    if args.cmd == "monitor":
        from .monitor import run_monitor

        return run_monitor()

    if args.cmd == "_fw-touchpad":
        try:
            if args.action == "probe":
                res = root_probe_touchpad_backlight()
            else:
                res = root_set_touchpad_backlight(args.mode)
            print(json.dumps(res))
            return 0
        except Exception as err:
            print(json.dumps({"error_fatal": str(err)}))
            return 1

    if args.cmd == "touchpad-backlight":
        cli_map = {"always-on": "always_on", "auto-off": "auto_off", "disabled": "disabled"}
        try:
            if args.state == "status":
                info = probe_touchpad_backlight()
                if not info["supported"]:
                    print(
                        f"Touchpad Backlight: NON supportato dal BIOS attuale ({info['bios_version']}).\n"
                        "Dell ha aggiunto il controllo «Sempre accesa» su Alienware 16 Area-51 AA16250 dal BIOS 2.2.0+."
                    )
                    return 0
                mode_lbl = TP_MODES[info["mode"]][0] if info.get("mode") in TP_MODES else "Sconosciuto"
                print(f"Touchpad Backlight: {mode_lbl} (backend: {info['backend']}, BIOS {info['bios_version']})")
                return 0
            target_mode = cli_map[args.state]
            info = set_touchpad_backlight(target_mode)
            print(f"Touchpad Backlight impostato su: {TP_MODES[target_mode][0]} (backend: {info['backend']})")
            return 0
        except Exception as err:
            print(f"Errore: {err}", file=sys.stderr)
            return 1

    if args.cmd == "probe":
        info = probe_hardware()
        if info["chassis"]:
            c = info["chassis"]
            print(f"Chassis (AW-ELC): {c['path']}  {c['vid']}:{c['pid']}  fw={c['firmware']}  platform={c['platform']}  zone={c['zones']}")
        if info["keyboard"]:
            k = info["keyboard"]
            print(f"Tastiera (Darfon): {k['path']}  {k['vid']}:{k['pid']}  mode={k['mode']}")
        return _emit_errors(info["errors"])

    if args.cmd == "status":
        sysinfo = system_info()
        hw = probe_hardware()
        cfg = load_config()
        bios = get_bios_info()
        tp_fw = quick_touchpad_backlight_info()
        print(f"Modello:     {sysinfo['model']}  (BIOS {bios['version']})")
        if tp_fw["supported"] is True:
            tp_st = TP_MODES[tp_fw["mode"]][0] if tp_fw.get("mode") in TP_MODES else f"Supportato ({tp_fw['backend']})"
        elif tp_fw["supported"] is False:
            tp_st = f"Auto-off hardware (BIOS {bios['version']} — richiede BIOS 2.2.0+ per Sempre accesa)"
        else:
            tp_st = "Non verificato (esegui 'alienrgb touchpad-backlight status')"
        print(f"Touchpad BL: {tp_st}")
        print(f"Luci:        {'ACCESE' if cfg['enabled'] else 'SPENTE'}  (luminosità globale: {cfg['brightness']}%)")
        print(f"Tastiera:    mode={cfg['keyboard']['mode']}  colore={cfg['keyboard']['color']}")
        for z in CHASSIS_ZONES:
            p = cfg["chassis"]["parts"][z.key]
            st = "ON" if p["enabled"] else "OFF"
            print(f"  {z.key:10s} [{st}] mode={p['mode']:12s} color={p['color']} ({len(z.leds)} LED)")
        if hw["chassis"]:
            c = hw["chassis"]
            print(f"AW-ELC:      {c['path']} fw {c['firmware']} platform {c['platform']} ({c['zones']} zone)")
        if hw["keyboard"]:
            k = hw["keyboard"]
            print(f"Darfon KB:   {k['path']} pid {k['pid']} mode {k['mode']}")
        for lbl, val in sysinfo["temps"].items():
            print(f"Temp {lbl}:    {val:.0f} °C")
        for f in sysinfo["fans"]:
            print(f"{f['label']}:   {f['rpm']} RPM")
        return _emit_errors(hw["errors"])

    cfg = load_config()

    if args.cmd == "apply":
        return _emit_errors(apply_all(cfg, target="all"))

    if args.cmd == "on":
        cfg["enabled"] = True
        save_config(cfg)
        return _emit_errors(apply_all(cfg))

    if args.cmd == "off":
        cfg["enabled"] = False
        save_config(cfg)
        return _emit_errors(apply_all(cfg))

    if args.cmd == "toggle":
        cfg["enabled"] = not cfg["enabled"]
        save_config(cfg)
        return _emit_errors(apply_all(cfg))

    if args.cmd == "brightness":
        if args.target == "all":
            cfg["brightness"] = args.percent
            cfg["keyboard_brightness"] = args.percent
            cfg["chassis_brightness"] = args.percent
            cfg["link_brightness"] = True
            cfg["enabled"] = args.percent > 0
        elif args.target == "keyboard":
            cfg["link_brightness"] = False
            cfg["keyboard_brightness"] = args.percent
            if args.percent > 0:
                cfg["enabled"] = True
        else:
            cfg["link_brightness"] = False
            cfg["chassis_brightness"] = args.percent
            if args.percent > 0:
                cfg["enabled"] = True
        save_config(cfg)
        return _emit_errors(apply_all(cfg, target=args.target))

    if args.cmd == "color":
        apply_solid_color_to_config(cfg, args.hex_color)
        save_config(cfg)
        return _emit_errors(apply_all(cfg))

    if args.cmd == "theme":
        apply_theme_to_config(cfg, args.name)
        save_config(cfg)
        return _emit_errors(apply_all(cfg))

    if args.cmd == "effect":
        cfg["enabled"] = True
        if args.target in ("all", "keyboard"):
            kb_mode = args.mode if args.mode in KEYBOARD_MODES else "static"
            cfg["keyboard"]["mode"] = kb_mode
            if args.color:
                cfg["keyboard"]["color"] = args.color
            if args.color2:
                cfg["keyboard"]["color2"] = args.color2
            if args.speed:
                cfg["keyboard"]["speed"] = args.speed
        if args.target in ("all", "chassis"):
            ch_mode = "color" if args.mode == "static" else args.mode
            if ch_mode not in CHASSIS_MODES:
                ch_mode = "color"
            for z in CHASSIS_ZONES:
                part = cfg["chassis"]["parts"][z.key]
                part["enabled"] = ch_mode != "off"
                if ch_mode in ("rainbow_wave", "scanner", "gradient") and not z.multi_led:
                    part["mode"] = "spectrum" if ch_mode == "rainbow_wave" else "color"
                else:
                    part["mode"] = ch_mode
                if args.color:
                    part["color"] = args.color
                if args.color2:
                    part["color2"] = args.color2
                if args.speed:
                    part["speed"] = args.speed
        save_config(cfg)
        return _emit_errors(apply_all(cfg, target=args.target))

    if args.cmd == "zone":
        zname = args.zone_name
        val = args.color.strip().lower()
        cfg["enabled"] = True
        if zname == "keyboard":
            if val == "off":
                cfg["keyboard"]["mode"] = "off"
            else:
                cfg["keyboard"]["color"] = _parse_hex(val)
                cfg["keyboard"]["mode"] = args.mode if args.mode in KEYBOARD_MODES else "static"
            if args.color2:
                cfg["keyboard"]["color2"] = args.color2
            if args.speed:
                cfg["keyboard"]["speed"] = args.speed
            save_config(cfg)
            return _emit_errors(apply_all(cfg, target="keyboard"))
        else:
            part = cfg["chassis"]["parts"][zname]
            if val == "off":
                part["enabled"] = False
                part["mode"] = "off"
            elif val == "firmware" and zname == "power":
                part["enabled"] = True
                part["mode"] = "firmware"
            else:
                part["enabled"] = True
                part["color"] = _parse_hex(val)
                if args.mode and args.mode in CHASSIS_MODES:
                    part["mode"] = args.mode
                else:
                    part["mode"] = "color"
            if args.color2:
                part["color2"] = args.color2
            if args.speed:
                part["speed"] = args.speed
            save_config(cfg)
            return _emit_errors(apply_all(cfg, target="chassis"))

    if args.cmd == "led":
        lid = args.led_id
        # Find owning zone
        owner = next(z for z in CHASSIS_ZONES if lid in z.leds)
        part = cfg["chassis"]["parts"][owner.key]
        cfg["enabled"] = True
        part["enabled"] = True
        if owner.multi_led:
            part["mode"] = "per_led"
            part["leds"][str(lid)] = args.hex_color
        else:
            part["mode"] = "color"
            part["color"] = args.hex_color
        save_config(cfg)
        print(f"LED {lid} ({CHASSIS_LED_NAMES.get(lid, '?')}) -> {args.hex_color}")
        return _emit_errors(apply_all(cfg, target="chassis"))

    if args.cmd == "key":
        kname = args.key_name.strip().lower()
        if kname.isdigit():
            lids = (int(kname),)
        elif kname in KEY_ID_TO_LEDS:
            lids = KEY_ID_TO_LEDS[kname]
        else:
            print(f"Tasto sconosciuto: {kname!r}. Esempi validi: esc, f1..f12, w, a, s, d, enter, space, left, up", file=sys.stderr)
            return 2
        cfg["enabled"] = True
        cfg["keyboard"]["mode"] = "per_key"
        for lid in lids:
            cfg["keyboard"]["keys"][str(lid)] = args.hex_color
        save_config(cfg)
        return _emit_errors(apply_all(cfg, target="keyboard"))

    if args.cmd == "power-led":
        if args.color.strip().lower() == "factory":
            errs = restore_factory_power_button()
            if not errs:
                cfg["chassis"]["parts"]["power"]["mode"] = "firmware"
                save_config(cfg)
                print("Tasto Power ripristinato ai colori di fabbrica (Ciano AC / Ambra Batteria).")
            return _emit_errors(errs)
        ac_col = _parse_hex(args.color)
        errs = apply_power_button_persistent(ac_col, args.battery)
        if not errs:
            cfg["chassis"]["parts"]["power"]["enabled"] = True
            cfg["chassis"]["parts"]["power"]["mode"] = "color"
            cfg["chassis"]["parts"]["power"]["color"] = ac_col
            save_config(cfg)
            print(f"Tasto Power salvato su AC={ac_col}, Batteria={args.battery or ac_col}.")
        return _emit_errors(errs)

    if args.cmd == "scenes":
        names = sorted(cfg["scenes"].keys())
        if not names:
            print("Nessuna scena salvata. Usa 'alienrgb scene Nome --save' o l'interfaccia grafica.")
        else:
            for n in names:
                print(n)
        return 0

    if args.cmd == "scene":
        if args.save:
            save_scene(cfg, args.name)
            save_config(cfg)
            print(f"Scena {args.name!r} salvata.")
            return 0
        if not load_scene(cfg, args.name):
            print(f"Scena {args.name!r} non trovata.", file=sys.stderr)
            return 1
        save_config(cfg)
        return _emit_errors(apply_all(cfg))

    return 0
