# Alienware RGB Studio (`alienrgb`)

<p align="center">
  <img src="packaging/icons/256x256/dev.alienrgb.Studio.png" alt="Alienware RGB Studio Icon" width="128" height="128">
</p>

Native Linux **GTK 4 + Libadwaita + Cairo** desktop application and CLI for full RGB LED control on **Alienware** laptops equipped with **AW-ELC** chassis controllers (`187c:0550` / `187c:0551`) and **Darfon** per-key RGB keyboards (`0d62:*`) — communicating directly over `hidraw` without detaching kernel drivers (`usbhid`).

Designed and verified on **Alienware 16 Area-51 (AA16250)** — all **134 RGB LEDs** (93 per-key LEDs + 41 chassis LEDs) — running Pop!_OS 24.04 LTS / Ubuntu 24.04+ (Wayland & X11).

---

## Key Features

- **Per-Key RGB Keyboard (93 LEDs — Darfon `0d62:1bbc`)**
  - Interactive live keyboard preview (**US ANSI** & **IT/EU ISO** layouts) with click-and-drag per-key painting (left-click to paint, right-click to turn off a key).
  - Quick key-group brushes (`WASD`, `QWER`, `F1–F12`, `Numbers`, `Arrows`, `Media`, `Modifiers`).
  - Hardware & software modes: *Static Color*, *2-Color Gradient*, *Northern Lights (Aurora)*, *Per-Key*, *Breathing*, *Spectrum*, *Rainbow Wave*, *Single-Color Wave*, *Morph*, *Pulse*, *2-Color Pulse*, *Scanner*.
- **Full Chassis Lighting (41 LEDs — AW-ELC `187c:0551`)**
  - Interactive clickable laptop schematic covering all 6 zones:
    - **Rear Light Bar / Thermal Shelf** (27 individual LEDs, ID `0–26`)
    - **RGB Touchpad** (10 individual LEDs, ID `31–40`)
    - **Alienhead Lid Logo** (ID `28`)
    - **Left Fan / Fan 1** (ID `30`) and **Right Fan / Fan 2** (ID `29`)
    - **Power Button Alienhead** (ID `27`, free control or persistent AC/Battery hardware slots with Dell Cyan/Amber factory reset)
  - *Per-LED* mode to paint every individual segment of the rear light bar and touchpad, plus official Dell hardware recipes (*Rainbow Wave*, *Rainbow Wave Touchpad*, *Scanner*) and hardware *Northern Lights (Aurora)*.
- **Overview, Themes & Saved Scenes**
  - 8 curated one-click full-PC themes (*Northern Lights*, *Alien Cyan*, *Cyberpunk Neon*, *Full Rainbow*, *Crimson Lava*, *Matrix*, *Studio White*, *Stealth Red*).
  - Linked global brightness or independent Keyboard / Chassis sliders, plus a master On/Off toggle.
  - Save and reload named **Scenes** (`~/.config/alienrgb/config.json`).
  - Live CPU/GPU temperatures and fan RPM telemetry via `alienware_wmi`.
- **Automatic Restore Daemon (`systemd --user`)**
  - Lightweight `alienrgb-monitor.service` automatically restores your lighting on login and after suspend/resume (`org.freedesktop.login1` `PrepareForSleep`).
- **Always-On Touchpad Backlight Control (BIOS / WMI)**
  - Built-in control under **Chassis → RGB Touchpad** and CLI (`alienrgb touchpad-backlight always-on`) supporting both Linux `dell-wmi-sysman` (`TouchpadBacklight`) and Dell's `AWCCWmiMethodFunction.TouchpadBacklightStatus` via dynamic BMOF parsing + `acpi_call`.

---

## Installation

### Option 1 — Debian Package (`.deb`) *(Recommended for Pop!_OS / Ubuntu / Debian)*

Download `alienware-rgb-studio_1.1.0_all.deb` (or build it yourself with `./packaging/build-deb.sh`) and install:

```bash
sudo apt install ./alienware-rgb-studio_1.1.0_all.deb
```

This automatically installs the `/usr/bin/alienrgb` binary, application launcher and multi-resolution icon (`dev.alienrgb.Studio`), `udev` rules (reloaded immediately — no reboot needed), `alienrgb-monitor.service`, and required GTK4/Cairo dependencies.

To uninstall:
```bash
sudo apt remove alienware-rgb-studio
```

### Option 2 — From Source / Git *(Any Linux Distro)*

Runtime dependencies (most are pre-installed on Pop!_OS / Ubuntu desktops):
- **Pop!_OS / Ubuntu / Debian:** `python3 python3-gi python3-cairo gir1.2-gtk-4.0 gir1.2-adw-1 gir1.2-graphene-1.0`
- **Fedora:** `python3 python3-gobject python3-cairo gtk4 libadwaita`
- **Arch Linux:** `python python-gobject python-cairo gtk4 libadwaita`

```bash
git clone https://github.com/simoneanedda/alienware-rgb-studio.git
cd alienware-rgb-studio
./install.sh
```

To uninstall a source install:
```bash
./uninstall.sh          # keeps ~/.config/alienrgb
./uninstall.sh --purge  # also removes saved user configuration
```

---

## Usage (GUI & CLI)

Open **Alienware RGB Studio** from your application launcher, or run `alienrgb` from a terminal.

### CLI Quick Reference

```bash
alienrgb probe                              # Detect connected USB HID controllers
alienrgb status                             # Show LEDs, BIOS, temps, and fan RPMs
alienrgb color 00e5ff                       # Set a single color on all 134 LEDs
alienrgb theme aurora                       # Apply a curated full-PC theme
alienrgb brightness 70                      # Global brightness (0-100)
alienrgb brightness 50 --target keyboard    # Brightness for keyboard or chassis only
alienrgb on | off | toggle                  # Turn all LEDs on / off / toggle
alienrgb zone shelf ff0080 --mode breathing # Configure a single zone
alienrgb led 13 ff0000                      # Paint a single chassis LED (0..40)
alienrgb key w 00ff66                       # Paint a single keyboard key
alienrgb power-led 00e5ff --battery ff9000  # Persist AC/Battery colors on Power Button
alienrgb power-led factory                  # Restore Dell Cyan/Amber on Power Button
alienrgb scene Gaming --save                # Save current setup as a named scene
alienrgb scene Gaming                       # Load a saved scene
alienrgb touchpad-backlight always-on       # Touchpad backlight: always-on / auto-off / disabled / status
```

---

## Touchpad Backlight Always-On Note (Area-51 AA16250)

Early Area-51 AA16250 BIOS releases (such as `1.8.0`) automatically turn off the RGB touchpad backlight after ~10 seconds of inactivity and do not expose an override toggle yet. Dell introduced **Touchpad Backlight: Always On** starting with **BIOS 2.2.0+** *(avoid the pulled `2.7.0` release which had a known GPU TGP bug; use the latest stable BIOS from Dell Support)*.

You can flash the BIOS without Windows by copying Dell's official `.exe` onto a FAT32 USB drive and selecting **`F12 → BIOS Flash Update`** at boot. Once updated, you can enable **Always On** either directly in **Alienware RGB Studio → Chassis → RGB Touchpad** (`alienrgb touchpad-backlight always-on`) or in BIOS Setup (`F2 → Advanced → Integrated Devices → Touchpad Backlight`).

---

## Building the `.deb` Package

```bash
./packaging/build-deb.sh
# Output: dist/alienware-rgb-studio_1.1.0_all.deb
```

---

## Hardware Compatibility

- **Fully verified:** Alienware 16 Area-51 (`AA16250`, platform `0x1303_Upsell`, 41-zone AW-ELC `187c:0551` + 93-key Darfon `0d62:1bbc`).
- **Other Alienware models:** The low-level drivers in [`alienrgb/hardware.py`](alienrgb/hardware.py) support AW-ELC (`187c:0550` / `0551`) and Darfon per-key keyboards (`0d62:*`). For models with a different chassis zone count or key matrix, update the layout definitions in [`alienrgb/aa16250.py`](alienrgb/aa16250.py).

## License

MIT — see [LICENSE](LICENSE).
