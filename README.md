# Alienware RGB Studio (`alienrgb`)

Applicazione nativa Linux (**GTK 4 + Libadwaita + Cairo**) e strumento da riga di comando per il controllo completo dei LED RGB sui laptop **Alienware** con controller chassis **AW-ELC** (`187c:0550` / `187c:0551`) e tastiera per-key **Darfon** (`0d62:*`), senza staccare i driver del kernel (`usbhid`).

Progettata e verificata su **Alienware 16 Area-51 (AA16250)** — tutti i **134 LED RGB** (93 tasti per-key + 41 LED chassis) — su Pop!_OS 24.04 LTS / Ubuntu 24.04+ (Wayland & X11).

---

## Funzionalità principali

- **Tastiera Per-Key (93 LED — Darfon `0d62:1bbc`)**
  - Anteprima interattiva della tastiera (layout **US ANSI** e **IT / EU ISO**) con pittura per singolo tasto via clic o trascinamento (clic destro per spegnere un tasto).
  - Gruppi rapidi (`WASD`, `QWER`, `F1–F12`, `Numeri`, `Frecce`, `Media`, `Modificatori`).
  - Effetti hardware e software: *Colore Statico*, *Gradiente 2 Colori*, *Aurora Boreale*, *Per-Tasto*, *Respiro*, *Spettro*, *Onda Arcobaleno*, *Onda Monocolore*, *Morph*, *Pulse*, *Impulso 2 Colori*, *Scanner*.
- **Chassis completo (41 LED — AW-ELC `187c:0551`)**
  - Schema interattivo cliccabile per tutte le 6 zone:
    - **Barra Posteriore Aurora** (27 LED individuali, ID `0–26`)
    - **Touchpad RGB** (10 LED individuali, ID `31–40`)
    - **Logo Alienhead Coperchio** (ID `28`)
    - **Ventola Sinistra / Fan 1** (ID `30`) e **Ventola Destra / Fan 2** (ID `29`)
    - **Tasto Power Alienhead** (ID `27`, controllo libero oppure salvataggio permanente negli stati AC/Batteria del controller, con ripristino Ciano/Ambra di fabbrica)
  - Modalità *Per-LED* per dipingere ogni singolo segmento della barra posteriore e del touchpad, più ricette ufficiali Dell (*Onda Arcobaleno*, *Onda Touchpad*, *Scanner*) e *Aurora Boreale* hardware.
- **Panoramica, Temi & Scene**
  - 8 temi completi pronti all'uso (*Aurora Boreale*, *Onda Arcobaleno*, *Cyberpunk*, *Alien Green*, *Nebulosa*, *Fuoco Solare*, *Ghiaccio*, *Stealth*).
  - Luminosità globale o separata tra Tastiera e Chassis, pulsante master Accendi/Spegni.
  - Salvataggio e caricamento di **Scene** personalizzate (`~/.config/alienrgb/config.json`).
  - Telemetria live di temperature CPU/GPU e RPM ventole tramite `alienware_wmi`.
- **Ripristino automatico (systemd user service)**
  - Il servizio leggero `alienrgb-monitor.service` riapplica automaticamente la configurazione salvata al login e al risveglio dallo sleep (`org.freedesktop.login1` `PrepareForSleep`).
- **Luce Touchpad Sempre Accesa (BIOS / WMI)**
  - Controllo integrato in **Chassis → Touchpad RGB** e via CLI (`alienrgb touchpad-backlight always-on`) con rilevamento automatico sia di `dell-wmi-sysman` (`TouchpadBacklight`) sia di `AWCCWmiMethodFunction.TouchpadBacklightStatus` via BMOF/`acpi_call`.

---

## Installazione

### Metodo 1 — Pacchetto `.deb` *(Consigliato su Pop!_OS / Ubuntu / Debian)*

```bash
sudo apt install ./alienware-rgb-studio_1.0.0_all.deb
```

Il pacchetto installa eseguibile (`/usr/bin/alienrgb`), icona e voce nel menu applicazioni, regole `udev` (con ricarica immediata, senza riavvio) e servizio utente `alienrgb-monitor.service`.

Per disinstallare:
```bash
sudo apt remove alienware-rgb-studio
```

### Metodo 2 — Da sorgente / Git *(Qualsiasi distro Linux)*

Dipendenze richieste (già preinstallate sulla maggior parte dei desktop Pop!_OS/Ubuntu):
- **Ubuntu / Pop!_OS / Debian:** `python3 python3-gi python3-cairo gir1.2-gtk-4.0 gir1.2-adw-1 gir1.2-graphene-1.0`
- **Fedora:** `python3 python3-gobject python3-cairo gtk4 libadwaita`
- **Arch Linux:** `python python-gobject python-cairo gtk4 libadwaita`

```bash
git clone https://github.com/simoneanedda/alienware-rgb-studio.git
cd alienware-rgb-studio
./install.sh
```

Per disinstallare un'installazione fatta con `install.sh`:
```bash
./uninstall.sh          # mantiene ~/.config/alienrgb
./uninstall.sh --purge  # rimuove anche la configurazione utente
```

---

## Uso rapido (GUI e CLI)

Apri **Alienware RGB Studio** dal menu applicazioni oppure esegui `alienrgb` da terminale.

### Comandi CLI principali

```bash
alienrgb probe                              # Verifica i controller USB HID collegati
alienrgb status                             # Stato LED, BIOS, temperature e ventole
alienrgb color 00e5ff                       # Colore unico su tutti i 134 LED
alienrgb theme aurora                       # Applica un tema completo
alienrgb brightness 70                      # Luminosità globale (0-100)
alienrgb brightness 50 --target keyboard    # Luminosità solo tastiera o chassis
alienrgb on | off | toggle                  # Accendi / spegni / alterna tutti i LED
alienrgb zone shelf ff0080 --mode breathing # Controlla una singola zona
alienrgb led 13 ff0000                      # Colora un singolo LED dello chassis (0..40)
alienrgb key w 00ff66                       # Colora un singolo tasto della tastiera
alienrgb power-led 00e5ff --battery ff9000  # Salva colori AC/Batteria sul tasto Power
alienrgb power-led factory                  # Ripristina Ciano/Ambra Dell sul tasto Power
alienrgb scene Gaming --save                # Salva scena attuale
alienrgb scene Gaming                       # Carica scena salvata
alienrgb touchpad-backlight always-on       # Luce touchpad: always-on / auto-off / disabled / status
```

---

## Nota sulla luce del Touchpad sempre accesa (Area-51 AA16250)

Sui laptop Alienware 16 Area-51 con BIOS iniziali (es. `1.8.0`), il firmware spegne automaticamente la retroilluminazione del touchpad dopo ~10 secondi di inattività e non espone ancora il comando di override. Dell ha introdotto il controllo **Touchpad Backlight: Always On** a partire dal **BIOS 2.2.0+** (evitare la vecchia release `2.7.0`, sostituita da Dell per un bug TGP GPU).

Dopo l'aggiornamento del BIOS (possibile anche senza Windows copiando il file `.exe` Dell su chiavetta USB FAT32 e avviando `F12 → BIOS Flash Update`), è possibile attivare **Sempre accesa** direttamente da **Alienware RGB Studio → Chassis → Touchpad RGB** oppure con `alienrgb touchpad-backlight always-on` (e/o da `F2 → Advanced → Integrated Devices → Touchpad Backlight`).

---

## Generare il pacchetto `.deb`

```bash
./packaging/build-deb.sh
# Output: dist/alienware-rgb-studio_1.0.0_all.deb
```

---

## Compatibilità hardware

- **Verificato completamente:** Alienware 16 Area-51 (`AA16250`, platform `0x1303_Upsell`, 41 zone AW-ELC `187c:0551` + 93 tasti Darfon `0d62:1bbc`).
- **Altri modelli Alienware:** i driver low-level in [alienrgb/hardware.py](alienrgb/hardware.py) supportano nativamente i controller AW-ELC (`187c:0550` / `0551`) e tastiere Darfon per-key (`0d62:*`). Per modelli con un numero diverso di zone chassis, è sufficiente adattare la mappa zone in [alienrgb/aa16250.py](alienrgb/aa16250.py).

## Licenza

MIT — vedi [LICENSE](LICENSE).
