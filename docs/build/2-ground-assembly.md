<p align="center"><img src="../../brand/ngs-patch.svg" width="72" alt="The NEDAP Ground Station (NGS) patch"><br><sub>NEDAP Ground Station (NGS) · © 2026 Malcolm Syme · <a href="mailto:mcsyme11@gmail.com">mcsyme11@gmail.com</a></sub></p>

# Build guide 2: the ground assembly of the mast and antennas

Written Dec 11, 2026, from the station's drawings (Rev C, kept privately) and the parts list (NEDAP
`ground-station/BUDGET.md`). This public copy leaves out every detail of the house; the drawings' positions and the
test log are kept privately.

Never write the station's position, pass times or anything about the house in this repository (`docs/PRIVACY.md`).

Everything that goes on the mast is built, fitted and sealed on the ground, on trestles, so that nothing is assembled
at height. Each step ends with a **check**; a step is done only when its check passes. If a
check fails, stop and note what was seen in the private test log.

The first build only: the GOES dish, the Meteor QFH, the two EggNOGS (ISS and SatNOGS) and their three amplifier
boxes. The sky camera, the ADS-B antenna and the meteor-radar Yagi are in guide 5 (the additions).

**Order with guide 1:** steps 1 and 2 here (the two EggNOGS) are done before guide 1's step 9, which tests each chain
with its antenna on a stand. The rest of this guide follows guide 1.

## What is needed

**Parts:**

- The galvanized mast pipe, 1-7/8 in. outside diameter (about 47.6 mm), 14 gauge, 10 ft.
- The crossarm (5 ft of the same pipe) and its two crossover clamps.
- The Diamond DP-KE137 QFH with its mounting hardware.
- The two EggNOGS kits (Halibut Electronics: 145.9 MHz and 436.5 MHz phasing boards, Type-F connector), and
  two lengths of 2 in. Schedule 40 PVC pipe for their masts.
- The loop wire for the two EggNOGS: for the 436.5 MHz loops, 14 AWG solid copper (the maker's choice for UHF); for the
  145.9 MHz loops, a stiffer material, because loops this size do not hold their shape in 14 AWG (the maker's note).
  The 2 m material is **to confirm** before ordering.
- The Discovery Dish with the L-band feed and its 6 m cable.
- Three IP65 boxes with gasketed lids (about 150 × 110 × 70 mm), six cable glands (M16 or PG9, taking 7–8 mm
  cable), three breather vents, three desiccant packs, nylon standoffs and screws, mounting plates and U-bolts.
- The amplifiers: the Nooelec SAWbird NOAA (137 MHz), the GPIO Labs 144–148 MHz bandpass filter and the RTL-SDR Blog
  Wideband LNA V2 (145 MHz), and the Uputronics 435 MHz preamp (**to confirm**: its variant and connectors, until
  Uputronics answers).
- The mast ground clamp.
- A jumper from the QFH's SO-239 socket to SMA (a PL-259 to SMA male jumper, 50 Ω, about 0.5 m), SMA male-to-male
  adapters, F-to-SMA adapters, compression F connectors, and a few metres of RG6 from the spool for the short jumpers.
- Electrical tape, self-amalgamating tape, UV-rated electrical tape, black UV-rated cable ties, UV-proof labels.

**Tools** (on hand): a soldering iron (a higher wattage helps with the connectors), solder, wire cutters and strippers
(14 and 22 AWG, or a way to strip RG-316), a No. 2 Phillips screwdriver, an 11/32 in. nut driver, a drill with a
5/64 in. (1.75 mm) bit and a step bit for the glands, a 7/16 in. wrench, an 8 mm wrench, the coax stripper and
compression tool, a multimeter, a tape measure, a marker, two trestles, and a bathroom scale.

## Safety rules for the whole guide

1. **Soldering:** connectors and boards stay very hot after soldering; let them cool before handling (the EggNOGS
   guide). Solder in a ventilated place.
2. **No power on any amplifier** during this guide, except in the final check, and then only by the rules of guide 1
   (a bias tee is turned on only with an amplifier connected; coax is connected and disconnected with it off).
3. **Lifting:** the mast with its antennas is long and heavy at one end. It is carried and turned by two people, and
   rests on trestles, never on an antenna, a box or a loop.
4. **Nothing is drilled or fitted on the house in this guide.** The mast goes up only on installation day (guide 4).

## Step 1: the two EggNOGS boards

For each kit, follow Halibut Electronics' "EggNOGS Assembly" (dated Dec 23, 2025): checking the phasing board, the
common-mode choke on the ferrite core, the Type-F socket, then the main and phasing boards soldered at right angles
with the jig, then the hardware stack through the PVC cap.

- On the 436.5 MHz phasing board, check the feed holes before soldering: early boards had plated feed holes that can
  short the shield and centre pads; if in doubt, drill them out as the maker's guide shows.
- Build both for **right-hand circular polarization**, which most amateur satellites use (the maker's guide).
- Keep the two shields of the choke separate, and never bend a soldered joint to correct an angle: reheat it.

**Check:** with the multimeter, the two shields of the choke are not connected to each other; every joint is shiny
and smooth; the boards sit at right angles; the four screws, sealing washers and nylon-locking nuts are tight through
the cap. Note in the private test log the polarization built and the date.

## Step 2: the EggNOGS loops

Two equal loops per antenna, at right angles, fixed to opposite bolts, each loop about 50 mm or more from the PVC
mast. Lengths from the maker's formula (top and bottom = 2938.9 ÷ f inches; sides = 3592.0 ÷ f inches), cut long
first by the maker's 7 % allowance, then trimmed:

| Antenna | Frequency | Top and bottom | Sides | Cut first (+7 %) |
|---|---|---|---|---|
| ISS | 145.9 MHz | 20.1 in. (511 mm) | 24.6 in. (625 mm) | 21.5 in. and 26.3 in. |
| SatNOGS | 436.5 MHz | 6.73 in. (171 mm) | 8.23 in. (209 mm) | 7.20 in. and 8.81 in. |

The two loops of one antenna are always the same size; unequal loops do not work with EggNOGS (the maker's guide).

**Check:** both loops of each antenna measure the same to within 2 mm, sit at right angles, and are firm when pushed
lightly. The lengths are written in the private test log. Guide 1's step 9 then confirms each antenna on the air; if a signal
is weak, the loops are trimmed a little at a time, both equally.

## Step 3: the EggNOGS masts

Each EggNOGS goes on its own 2 in. Schedule 40 PVC mast. The length of each PVC mast above the
crossarm is **to confirm**: it sets how far the loops stand above the steel crossarm.

1. Cut the two PVC masts square; push the EggNOGS cap on the top.
2. Close the bottom of each mast against animals and weather, with a small weep hole at the lowest point, so
   moisture can leave (the maker's guide).
3. Fix the antenna's feed line so nothing pulls on the solder joints: a short flexible jumper from the Type-F socket,
   held by a UV-rated tie to the mast about 150 mm below the feed point (the maker's guide).

**Check:** each mast is straight and the cap is fully seated; the weep hole is open; pulling gently on the jumper
moves nothing at the board.

## Step 4: the three amplifier boxes

One box per amplifier, all cables entering from underneath.

1. Drill the bottom face of each box: two holes for the cable glands, at the size printed on the gland's packet
   (about 16 mm), and one for the breather vent at the lowest point. Fit the glands and the vent.
2. Fix each amplifier on nylon standoffs, never resting on the box floor. The amplifier's input (IN) faces the
   antenna's gland and its output (OUT) the run's gland.
3. Fit the contents:

| Box | Label | Inside, from the antenna's gland to the run's gland | Power, up the run |
|---|---|---|---|
| 137 | R2 · LNA 137 | PL-259 to SMA jumper → SAWbird NOAA → SMA→F adapter | 4.5 V from radio R2 |
| 145 | R3 · LNA 145 | F→SMA adapter → 144–148 MHz filter → SMA barrel → Wideband LNA V2 → SMA→F adapter | 5 V from BT-3 |
| 436 | R4 · LNA 436 | F→SMA adapter → Uputronics preamp (**to confirm**) → SMA→F adapter | 4.5 V from radio R4 |

4. Tighten SMA connectors finger-tight, then a light touch with the 8 mm wrench.
5. Put a fresh desiccant pack in each box, fit the mounting plate and the two U-bolts for the mast, and stick the
   UV-proof label on the lid.
6. Close each lid evenly so the gasket seats all round.

On the 145 box, the filter is on the antenna side, so FM broadcast and other strong signals are removed before they
reach the amplifier; the Wideband LNA V2 is powered through its output, from BT-3.

**Check:** in each box nothing touches the floor or the lid; the gasket is unbroken and seated; every SMA joint is
tight; the vent is at the lowest point. With the multimeter, the box's output F connector shows no dead short between
centre and shield (the amplifier unpowered). Each box is photographed open and closed, for the record.

## Step 5: the QFH

Assemble the DP-KE137 by Diamond's instructions. Its clamp takes masts of 25–62 mm, so it fits the 47.6 mm mast.

**Check:** every element is seated and its screws tight; the QFH stands straight; its SO-239 socket points down.

## Step 6: the GOES dish

Assemble the Discovery Dish and fit the L-band feed by KrakenRF's instructions. Whether the dish's bracket clamps
directly on the 47.6 mm mast, or needs a short arm of smaller pipe and a crossover clamp (the "dish arm" in the parts
list), is **to confirm** from KrakenRF's instructions before ordering. The feed's own 6 m cable is kept whole; its
adapter to run R1 is sealed on installation day, where it joins the run.

**Check:** the reflector is undamaged and the feed seated as the maker shows; the bracket's bolts are tight; the
elevation scale reads freely (the dish is aimed on installation day, from the sky check kept privately).

## Step 7: the trial fit on the trestles

Everything is fitted to the mast on the trestles, in its final order and positions from the station's drawings,
from the top: QFH; crossarm (the two EggNOGS about 1 m apart); the 137, 145 and 436 boxes below their antennas; the
dish lowest.

1. Fit the crossarm with its two crossover clamps; fit each PVC mast to its end of the crossarm.
2. Fit the QFH and the three boxes. Connect each antenna's jumper to its box through the gland, tightening F
   connectors snug by hand, then 1/8 turn with the 7/16 in. wrench.
3. Fit the dish (step 6), and the mast ground clamp near the foot of the mast.
4. Mark every clamp's position on the mast with the marker, so each part can come off and go back exactly.
5. Leave a drip loop under every box, and point every outdoor connector down or sideways, never up.
6. Weigh the finished mast: weigh one person, then the same person holding one end of the mast with the other end on
   a trestle, and repeat at the other end; the two differences added give the mast's weight.

**Check:** every clamp is tight and marked; nothing turns when pushed by hand; every connector points down or
sideways; the drip loops are there. The weight and a photo of the whole mast are written in the private test log: guide 4
uses the weight to decide whether the mast goes up loaded, or bare with the parts refitted at their marks from the
scaffolding.

## Step 8: one more test of each chain

Before sealing, each finished chain is tested once more as it will run: the bench station from guide 1, a short RG6
jumper to each box's output, and its bias tee turned on by guide 1's rules (step 6 there).

**Check:** each chain receives as it did in guide 1's step 9 (the GOES lock, a Meteor picture or the ISS packet
bursts, a SatNOGS waterfall). Bias tees off and supplies unplugged before going on.

## Step 9: sealing every outdoor connector

Every outdoor connector is sealed in three layers: one half-overlapped layer of electrical tape; then
self-amalgamating tape stretched to about twice its length, half-overlapped, from 25 mm onto the cable up past the
joint; then UV-rated electrical tape, half-overlapped, wound from the lower end upward so each turn sheds water, the
last turn unstretched. Sealed this way: the F connectors at both EggNOGS phasing boards, the QFH's SO-239 joint, and
each jumper where it meets its gland. The glands themselves are tightened on the cable, not taped.

**Check:** every seal is smooth, with no gap or lifted edge, and starts and ends on the cable. The finished mast is
photographed from both sides and stored indoors, dry, until installation day. These photos are also the record a
refund claim would need (the fault record, kept privately).

## When it is done

All nine checks passed, the test log holds the loop lengths, the photos, the weight and the polarization, and the
mast lies ready for guide 4 (installation day). The RG6 runs are cut and connected on installation day, once the
route is measured.

## Sources

- Halibut Electronics, "EggNOGS Assembly", dated Dec 23, 2025 (kit contents, tools, the phasing-board check, the
  choke, polarization, the loop formula and the 7 % allowance, loop spacing, mounting, the weep hole, strain relief),
  https://halibut-electronics.github.io/EggNOGS/EggNOGS%20Assembly.pdf, checked Dec 11, 2026.
- Ham Radio Outlet, Diamond DP-KE137 listing (SO-239 connector, masts of 25–62 mm, 1.1 kg), checked Dec 11, 2026.
- The station's drawings (Rev C, kept privately) and NEDAP `ground-station/BUDGET.md`, Dec 11, 2026.
