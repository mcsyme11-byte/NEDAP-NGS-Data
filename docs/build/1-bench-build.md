<p align="center"><img src="../../brand/ngs-patch.svg" width="72" alt="The NEDAP Ground Station (NGS) patch"><br><sub>NEDAP Ground Station (NGS) · © 2026 Malcolm Syme · <a href="mailto:mcsyme11@gmail.com">mcsyme11@gmail.com</a></sub></p>

# Build guide 1: the bench build

Written Dec 7, 2026. The first job once the parts arrive: the station computer, the radios and the software set up on
a desk, then each receiving chain tested with its antenna on a stand, all before anything goes on the house. Each step
ends with a **check**; a step is done only when its check passes. If a check fails, stop and note what was seen.

Never write the station's position, pass times or anything about the house in this repository (`docs/PRIVACY.md`).
Test logs with times go in the private repository.

## What is needed

- The Raspberry Pi 5 kit (board, case, power supply, microSD card) and the Raspberry Pi SSD Kit
  (`station/DESIGN.md`, "Storage", decided Dec 7, 2026).
- The four RTL-SDR Blog V4L radios, the two external bias tees and their 5 V supply, the F-to-SMA adapters and short
  SMA jumpers, a few short lengths of RG6 with connectors fitted (for the bench).
- The antennas and their amplifiers (LNAs).
- A computer on the home network to log in from, and a network cable to the router (or the powerline adapters).
- Painter's tape and a marker, to label each radio and cable.

## Safety rules for the whole guide

1. **A bias tee is turned on only when an amplifier (LNA) or the dish feed is connected.** Never with an antenna
   connected straight to the radio: the QFH and the EggNOGS loops are a DC short, and a bias tee into a short for a long
   time can permanently damage the radio (RTL-SDR Blog, V4 guide).
2. **Coax is connected and disconnected only with the bias tees off** and the external 5 V supply unplugged.
3. Outdoor tests only on a dry day, with the stand weighed down against wind, and nothing near power lines.

## Step 1: the station computer

1. Assemble the Pi 5 in its case with its cooler, as the kit's leaflet shows. Fit the SSD kit's M.2
   HAT+ on top with the 16 mm stacking header and spacers that come with it.
2. On the other computer, open Raspberry Pi Imager and write **Raspberry Pi OS (Legacy, 64-bit) Lite** to the
   microSD card. That is the Debian 12 "bookworm" version, which the SatNOGS client needs; Imager's first entry is now
   the newer Debian 13 "trixie" version (October 2026 release), which is not the one to use.
   In its settings (the gear): hostname `ngs`, user `ngs` with a strong password, **SSH on, with public-key login
   only** (Imager can use the other computer's existing SSH key; if it has none, create one first with
   `ssh-keygen -t ed25519`), and Wi-Fi left empty. The time zone is set to UTC after the first login, with
   `sudo timedatectl set-timezone UTC` (the station works in UTC, like its data).
3. Put the card in the Pi, connect the network cable, then the power.

**Check:** from the other computer, `ssh ngs@ngs.local` logs in, `cat /etc/os-release` shows **bookworm** (Debian 12;
the SatNOGS client needs it, `station/DESIGN.md`), and after the time-zone command `date` ends in UTC.

## Step 2: up to date, and booting from the SSD

```
sudo apt update && sudo apt full-upgrade -y && sudo reboot
```

Log in again and check that `lsblk` lists `nvme0n1`. Copy the running system to it with rpi-clone (Jeff
Geerling's maintained version, which supports NVMe; the original is no longer maintained), then set the Pi to boot
from it:

```
git clone https://github.com/geerlingguy/rpi-clone.git
cd rpi-clone && sudo cp rpi-clone rpi-clone-setup /usr/local/sbin && cd ..
sudo rpi-clone nvme0n1                 # answer the questions; it copies the whole system and makes it bootable
sudo raspi-config                      # Advanced Options → Boot Order → NVMe/USB Boot; then Finish and reboot
```

Keep the microSD card as a recovery copy, labelled with the date.

**Check:** `findmnt /` shows `/dev/nvme0n1p2` (the SSD; `/dev/mmcblk0p2` means it still started from the
microSD card, so the boot order is checked again), and
`vcgencmd get_throttled` prints `throttled=0x0` (no power or heat problem).

## Step 3: correct time

```
sudo apt install -y chrony
```

**Check:** `chronyc tracking` shows "Leap status: Normal" and a system time offset under 0.01 s.

## Step 4: the radio driver

Exactly as the RTL-SDR Blog V4 guide gives it (checked Dec 7, 2026): remove the old driver, build the current one,
and block the TV driver that otherwise takes the radios and turns their bias tees on.

```
sudo apt purge ^librtlsdr
sudo rm -rvf /usr/lib/librtlsdr* /usr/include/rtl-sdr* /usr/local/lib/librtlsdr* /usr/local/include/rtl-sdr* /usr/local/include/rtl_* /usr/local/bin/rtl_*
sudo apt-get install -y libusb-1.0-0-dev git cmake pkg-config build-essential
git clone https://github.com/osmocom/rtl-sdr
cd rtl-sdr && mkdir build && cd build
cmake ../ -DINSTALL_UDEV_RULES=ON
make
sudo make install
sudo cp ../rtl-sdr.rules /etc/udev/rules.d/
sudo ldconfig
echo 'blacklist dvb_usb_rtl28xxu' | sudo tee --append /etc/modprobe.d/blacklist-dvb_usb_rtl28xxu.conf
sudo reboot
```

**Check:** with **one** radio plugged in, `rtl_test -t` names the radio as a Blog V4 and reports no "PLL not locked".
Stop it with Ctrl+C.

## Step 5: one serial number per radio

So each program always opens the right radio, each gets its own serial and a matching label. With **only one radio
plugged in** at a time:

| Label | Serial | Chain |
|---|---|---|
| R1 | 00000001 | GOES (dish) |
| R2 | 00000002 | Meteor (QFH) |
| R3 | 00000003 | ISS (EggNOGS 145.9 MHz) |
| R4 | 00000004 | SatNOGS (EggNOGS 436.5 MHz) |

```
rtl_eeprom -d 0 -s 00000001      # answer y; then unplug and plug the radio back in
```

Only the serial is changed: the manufacturer and product strings are never touched, because the driver reads them to
recognise a V4 (RTL-SDR Blog, V4 guide). Put the label on the radio and on its cable.

**Check:** with all four plugged in, `rtl_test` lists four devices with serials 00000001 to 00000004, and
`vcgencmd get_throttled` still prints `throttled=0x0`.

## Step 6: the amplifiers and their power

For each chain, on the bench, with a short RG6 jumper between the radio and its amplifier, and the antenna connected
to the amplifier's input:

| Chain | Power for its amplifier | Turn on |
|---|---|---|
| Meteor (R2, SAWbird NOAA) | Its radio's bias tee | `rtl_biast -d <index of R2> -b 1` |
| SatNOGS (R4, Uputronics preamp) | Its radio's bias tee | `rtl_biast -d <index of R4> -b 1` |
| ISS (R3, SAWbird+ 2m) | External bias tee on the 5 V supply | Plug in the 5 V supply |
| GOES (R1, dish feed) | External bias tee on the 5 V supply | Plug in the 5 V supply |

The index of a radio is its position in the `rtl_test` list. Turn each radio bias tee off again with `-b 0` before
disconnecting anything.

**Check:** each SAWbird's power light comes on when its power is turned on. The Uputronics preamp and the dish feed
have no light to look at; they are confirmed in step 9, where their signal must appear. Note what was seen in the
private test log. (The voltage at the far end of each long run is measured on installation day.)

## Step 7: SatDump

Build SatDump as its documentation says for Debian (docs.satdump.org, "Building", Linux), using the current stable
release. Building takes a while on a Pi.

**Check:** `satdump version` prints the version; note it in the test log.

## Step 8: the upload

```
git clone https://github.com/mcsyme11-byte/NEDAP-NGS-Data.git ~/NEDAP-NGS-Data
sudo apt install -y python3-pil git
cd ~/NEDAP-NGS-Data/station/upload && python3 -m unittest discover -s tests
cp ~/NEDAP-NGS-Data/station/config.example.toml ~/NEDAP-NGS-Data/station/config.local.toml
python3 -m ngs_upload --config ../config.local.toml --dry-run
```

**Check:** the tests end with `OK` (13 tests), and the dry run ends with "Publishing skipped (dry run)."

The **deploy key**, which lets the station write to the data repository and nothing else, is made on the station:

```
ssh-keygen -t ed25519 -f ~/.ssh/ngs_data_deploy -N "" -C "NGS station"
cat ~/.ssh/ngs_data_deploy.pub
```

The developer adds the printed **public** key on GitHub (NEDAP-NGS-Data → Settings → Deploy keys → Add, with "Allow
write access"). The private key never leaves the station and is never copied, emailed or pasted anywhere. The timer is
switched on only after step 9 (`station/upload/README.md`, "Installing on the station").

## Step 9: each chain with its antenna on a stand

Outdoors or at an open window, with the antenna on a weighted stand and the bench station connected by the short RG6
jumpers. One chain at a time, in this order:

1. **GOES (R1):** the dish on its stand, facing the GOES satellite's direction from the sky check (kept in the private
   repository), at its elevation. Start SatDump's GOES HRIT live mode on R1 (`station/DESIGN.md`, "The four chains").
   Turn the dish slowly in small steps, waiting a few seconds at each, toward the highest signal-to-noise ratio (SNR).
   **Check:** SatDump shows a steady lock and an SNR of a few dB or more, and a full-disk picture arrives within the
   hour.
2. **Meteor (R2):** the QFH upright with a clear sky. Find the next pass with a pass-prediction program on the computer
   (never published), and start SatDump's Meteor LRPT live mode on R2 at 137.900 MHz (`docs/SOURCES.md`).
   **Check:** a picture comes out of the pass. If nothing decodes, try 137.100 MHz on the next pass.
3. **ISS (R3):** the 145.9 MHz EggNOGS upright. On any ISS pass, listen on 145.825 MHz (packet radio).
   **Check:** packet bursts are heard and counted. SSTV is tested at the next announced ARISS event.
4. **SatNOGS (R4):** installed and registered as `station/DESIGN.md` says (position rounded to one decimal or coarser,
   `docs/PRIVACY.md`). **Check:** a first test observation is scheduled and shows a waterfall on the SatNOGS network.

## When it is done

All nine checks passed, the readings and versions are in the private test log, and the developer has looked at the
first pictures. Next is build guide 2, the outdoor ground assembly (the mast, the antennas on it and the sealed boxes),
written before that work starts.

## Sources

- RTL-SDR Blog, V4 user guide (driver install, the bias tee's 4.5 V and 180 mA, the warning about DC-shorted
  antennas, the EEPROM strings), checked Dec 7, 2026.
- Raspberry Pi OS downloads page (the Legacy Lite image is bookworm, 64-bit; the current one trixie), checked Dec 7,
  2026; Raspberry Pi documentation (Imager, raspi-config boot order), the Raspberry Pi SSD Kit's product page, and
  rpi-clone (github.com/geerlingguy/rpi-clone; Jeff Geerling, "NVMe SSD boot with the Raspberry Pi 5").
- `station/DESIGN.md` (Dec 6, 2026) and `docs/SOURCES.md` in this repository.
