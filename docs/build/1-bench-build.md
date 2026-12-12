<p align="center"><img src="../../brand/ngs-patch.svg" width="72" alt="The NEDAP Ground Station (NGS) patch"><br><sub>NEDAP Ground Station (NGS) · © 2026 Malcolm Syme · <a href="mailto:mcsyme11@gmail.com">mcsyme11@gmail.com</a></sub></p>

# Build guide 1: the bench build

Written Dec 7, 2026; updated Dec 8, 2026 (six radio labels and the USB ports, the radio's name as the V4L, step 10: each radio's settings) and Dec 11, 2026 (serials
NGS-R1 to NGS-R6; R6's sample rate and gain rule). The first job once the parts arrive: the station computer, the radios and the software set up on
a desk, then each receiving chain tested with its antenna on a stand, all before anything goes on the house. Each step
ends with a **check**; a step is done only when its check passes. If a check fails, stop and note what was seen.

Never write the station's position, pass times or anything about the house in this repository (`docs/PRIVACY.md`).
Test logs with times go in the private repository.

## What is needed

- The station computer: a mini PC with an Intel N150 processor, 16 GB of memory and a 500 GB SSD, with its power
  supply (`station/DESIGN.md`, "Shared set-up", decided Dec 7, 2026).
- For the one-time setup only: a USB stick of 8 GB or more (it is erased), a screen with an HDMI input and a USB
  keyboard. After setup the computer runs without them.
- The four RTL-SDR Blog V4L radios (six once the additions are bought, with a powered USB 3 hub), the two external bias tees and their 5 V supply, the F-to-SMA adapters and short
  SMA jumpers, a few short lengths of RG6 with connectors fitted (for the bench).
- The antennas and their amplifiers (LNAs).
- The developer's computer on the home network, to log in from, and a network cable to the router (or the powerline
  adapters).
- Painter's tape and a marker, to label each radio and cable.

## Safety rules for the whole guide

1. **A bias tee is turned on only when an amplifier (LNA) or the dish feed is connected.** Never with an antenna
   connected straight to the radio: the QFH and the EggNOGS loops are a DC short, and a bias tee into a short for a long
   time can permanently damage the radio (RTL-SDR Blog, V4 and V4L guides).
2. **Coax is connected and disconnected only with the bias tees off** and the external 5 V supply unplugged.
3. Outdoor tests only on a dry day, with the stand weighed down against wind, and nothing near power lines.

## Step 1: Debian on the station computer

The mini PC comes with Windows. It is replaced by Debian 13 "trixie" (64-bit, no desktop); Windows is not started and
no Microsoft account is used.

1. On the developer's computer, download Debian's small installer, the **netinst ISO for amd64**, from
   `debian.org/distrib/netinst`, and write it to the USB stick with Rufus (`rufus.ie`; on Windows) or balenaEtcher.
   Writing erases the stick.
2. Connect the mini PC to the screen, the keyboard and the network cable, put in the USB stick, then the power. Press
   the boot-menu key shown at start-up (F7 on Beelink models) and choose the USB stick.
3. In the installer, choose **Install** (the text installer), then:
   - language, country and keyboard as wanted; time zone any (it is set to UTC later);
   - hostname `ngs`, domain empty;
   - **root password left empty**, so the user below gets administrator rights through `sudo`;
   - user `ngs`, with a strong password, written down and kept safely, never in a repository;
   - partitioning: **Guided, use entire disk**, the internal SSD, all files in one partition. This erases Windows;
   - software selection: **untick** "Debian desktop environment" and "GNOME"; **tick** "SSH server" and "standard
     system utilities".
4. Take out the USB stick when asked, and let it restart. Log in on the screen as `ngs`, then:

```
sudo apt update && sudo apt full-upgrade -y
sudo apt install -y avahi-daemon        # lets the developer's computer find it as ngs.local
sudo timedatectl set-timezone UTC       # the station works in UTC, like its data
```

**Check:** `cat /etc/os-release` shows **trixie** (Debian 13), `lsblk` shows the internal SSD holding `/`, and `date`
ends in UTC.

## Step 2: run it from the developer's computer, and after power cuts

From here on, the mini PC is used only from the developer's computer, over the home network (SSH: a text window that
types into the station). On Windows, open **Terminal** (or PowerShell):

```
ssh-keygen -t ed25519                   # only if this computer has no SSH key yet; press Enter at each question
type $env:USERPROFILE\.ssh\id_ed25519.pub | ssh ngs@ngs.local "mkdir -p ~/.ssh && cat >> ~/.ssh/authorized_keys"
ssh ngs@ngs.local                       # should now log in without asking for the password
```

Then, logged in to the station, allow key login only:

```
echo 'PasswordAuthentication no' | sudo tee /etc/ssh/sshd_config.d/ngs.conf
sudo systemctl restart ssh
```

Finally, so the station starts again by itself after a power cut: restart it, press the firmware-settings key at
start-up (Delete on Beelink models), find the power setting (often "Restore on AC Power Loss" or "Power On after Power
Fail", under Chipset or Power), set it to **Power On**, then save and exit. The screen and keyboard can now be put away.

**Check:** `ssh ngs@ngs.local` from the developer's computer logs in with no password asked; unplugging the mini PC's
power and plugging it back in makes it start again and reachable by SSH within two minutes; `sensors` (after
`sudo apt install -y lm-sensors`) shows the processor below 80 °C.

## Step 3: correct time

```
sudo apt install -y chrony
```

**Check:** `chronyc tracking` shows "Leap status: Normal" and a system time offset under 0.01 s.

## Step 4: the radio driver

Exactly as the RTL-SDR Blog V4 and V4L guides give it (checked Dec 7 and Dec 8, 2026): remove the old driver, build the current one,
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

**Check:** with **one** radio plugged in, `rtl_test -t` lists it as `RTLSDRBlog, Blog V4L` and reports no "PLL not
locked". Stop it with Ctrl+C.

## Step 5: one serial number per radio

So each program always opens the right radio, each gets its own serial and a matching label. With **only one radio
plugged in** at a time:

| Label | Serial | Chain |
|---|---|---|
| R1 | NGS-R1 | GOES (dish) |
| R2 | NGS-R2 | Meteor (QFH) |
| R3 | NGS-R3 | ISS (EggNOGS 145.9 MHz) |
| R4 | NGS-R4 | SatNOGS (EggNOGS 436.5 MHz) |
| R5 | NGS-R5 | ADS-B (1090 MHz), with the additions |
| R6 | NGS-R6 | Meteor radar (FM Yagi), with the additions |

```
rtl_eeprom -d 0 -s NGS-R1        # answer y; then unplug and plug the radio back in
```

Only the serial is changed: the manufacturer and product strings (`RTLSDRBlog`, `Blog V4L`) are never touched,
because the driver reads them to recognise the radio (RTL-SDR Blog, V4L guide). Put the label on the radio and on its
cable. The station's programs open each radio by its serial (`-d NGS-R1`), not by its place in the list, which can
change after a restart. A serial must contain a letter: the radio tools first read `-d` as a place in the list if
it can be read as a number, so a serial of digits only (such as `00000001`) would open whichever radio is in that
place (librtlsdr, `verbose_device_search`; decided Dec 9, 2026). The label on each radio reads the same as its serial.

Where each radio plugs in (decided Dec 8, 2026, with the drawing set):

| Port on the mini PC | First build (four radios) | With the additions (six radios) |
|---|---|---|
| USB-A 1, 2 and 3 | R1, R2 and R3, each by a short USB extension | The same |
| USB-C (with a USB-C to USB-A adapter) | R4 | The powered USB 3 hub, carrying R4, R5 and R6 |

R1, the GOES radio, runs all the time at the highest sample rate, so it keeps a port of its own. Before relying on the
USB-C port, confirm on the computer bought that it carries data (some carry only power or a screen).

**Check:** with all four plugged in as in the table, `rtl_test` lists four devices with serials NGS-R1 to
NGS-R4, and `sudo dmesg | grep -i over-current` prints nothing.

## Step 6: the amplifiers and their power

For each chain, on the bench, with a short RG6 jumper between the radio and its amplifier, and the antenna connected
to the amplifier's input:

| Chain | Power for its amplifier | Turn on |
|---|---|---|
| Meteor (R2, SAWbird NOAA) | Its radio's bias tee | `rtl_biast -d <index of R2> -b 1` |
| SatNOGS (R4, Uputronics preamp) | Its radio's bias tee | `rtl_biast -d <index of R4> -b 1` |
| ISS (R3, RTL-SDR Blog Wideband LNA V2 with a 144–148 MHz filter) | External bias tee on the 5 V supply | Plug in the 5 V supply |
| GOES (R1, dish feed) | External bias tee on the 5 V supply | Plug in the 5 V supply |

On the ISS chain the 144–148 MHz filter goes between the antenna and the amplifier's input, so FM broadcast and
other strong signals are removed before they reach the amplifier.

The index of a radio is its position in the `rtl_test` list. Turn each radio bias tee off again with `-b 0` before
disconnecting anything.

**Check:** the SAWbird NOAA's power light comes on when its power is turned on. The Wideband LNA V2, the Uputronics
preamp and the dish feed are confirmed in step 9, where their signal must appear. Note what was seen in the
private test log. (The voltage at the far end of each long run is measured on installation day.)

## Step 7: SatDump

Build SatDump as its documentation says for Debian (docs.satdump.org, "Building", Linux), using the current stable
release.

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
4. **SatNOGS (R4):** Docker installed (`sudo apt install -y docker.io docker-compose`), then the SatNOGS client's
   official Docker image installed and the station registered as `station/DESIGN.md` says (position rounded to one decimal or coarser,
   `docs/PRIVACY.md`). **Check:** a first test observation is scheduled and shows a waterfall on the SatNOGS network.

## Step 10: each radio's settings

Each radio's working **gain** and **sample rate** are found with its antenna, during or right after its test in
step 9, and written in the private test log. The station's programs are set from them (by the station software's
set-up, `station/config.example.toml` and `station/goes/systemd/ngs-goes.service`).

**Sample rate** (how many samples a second the radio reads): start from the value the station's programs use.

| Radio | Chain | Sample rate to test | Where it is used |
|---|---|---|---|
| R1 | GOES | 2,400,000 | `station/goes/systemd/ngs-goes.service` |
| R2 | Meteor | 1,024,000 | The Meteor chain in `station/config.example.toml` |
| R3 | ISS (packet radio and SSTV) | 240,000 | The ISS chain and idle listening in `station/config.example.toml` |
| R4 | SatNOGS | The value the SatNOGS client's set-up uses | The SatNOGS client's settings |
| R5 | ADS-B (additions) | 2,400,000 | `station/adsb/README.md` |
| R6 | Meteor radar (additions) | 250,000 (the radio takes 225,001 to 300,000 at this low range) | `station/radar/`; tuned about 70 kHz below the channel's middle, the channel kept privately |

**Gain** (how much the radio amplifies before sampling), found by these rules:

1. Use only the gain values the radio lists: `rtl_test -d <serial>` prints them on its "Supported gain values" line.
2. Always set the gain by hand (`-g`). Without `-g` the radio uses automatic gain, which is not used at the station.
3. Start at a middle value (about 30 dB), then raise it one listed step at a time, watching the chain's measure:
   SatDump's SNR for GOES and Meteor; for ISS and SatNOGS, the signal against the noise floor in the waterfall.
4. Stop at the first step where the measure no longer improves, or where the noise floor rises as much as the
   signal, or where false signals appear across the band (the radio overloaded). Go back one step: that is the
   working gain.
5. With an amplifier (LNA) in front of the radio, the working gain is usually lower than without one.
6. R6 (meteor radar, with the additions) has no signal to watch most of the time: its gain is set so the empty
   channel's noise sits just above the radio's own noise (antenna disconnected), and the value is noted in the
   private test log (decided Dec 11, 2026, with the echo logger).

| Radio | Chain | Sample rate | Working gain (dB) | Bias tee | Measure at that gain |
|---|---|---|---|---|---|
| R1 | GOES | | | External, BT-1 | |
| R2 | Meteor | | | Radio's own, on | |
| R3 | ISS | | | External, BT-3 | |
| R4 | SatNOGS | | | Radio's own, on | |

**Check:** the table is filled in the private test log for the four radios; then all four run together at their
sample rates for 10 minutes, each in its own terminal (`rtl_test -d <serial> -s <sample rate>`), and none reports
lost samples. The values are then sent to the station software's set-up by handoff.

## When it is done

All ten checks passed, the readings and versions are in the private test log, and the developer has looked at the
first pictures. Next is build guide 2, the outdoor ground assembly (the mast, the antennas on it and the sealed boxes):
`docs/build/2-ground-assembly.md`.

## Sources

- RTL-SDR Blog, V4 user guide (driver install, the bias tee's 4.5 V and 180 mA, the warning about DC-shorted
  antennas, the EEPROM strings), checked Dec 7, 2026; RTL-SDR Blog, V4L (Lite) user guide (the same driver install
  on Debian, the EEPROM strings `RTLSDRBlog` and `Blog V4L`, IF AGC not used, the 4.5 V bias tee up to 180 mA),
  checked Dec 8, 2026.
- Debian, "Getting Debian" and the installation guide for amd64 (netinst image, guided partitioning, task
  selection); Docker Hub, `librespace/satnogs-client` (images for linux/amd64), checked Dec 7, 2026. The firmware
  keys and the name of the power setting differ by maker and are checked on the computer bought.
- `station/DESIGN.md` (Dec 6, 2026) and `docs/SOURCES.md` in this repository.
