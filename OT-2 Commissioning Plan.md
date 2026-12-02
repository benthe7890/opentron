# OT-2 Commissioning Plan

From the dye array to combinatorial Agrobacterium co-infiltration, Kourelis lab

Dec 2, 2026 · @Emzar Gugunishvili

## What the kit list changes

Three things in the hackathon materials affect this plan, and the first one blocks it.

**The P1000 is not standard equipment.** Every robot carries a P300 multi-channel, a P300 single and a P20 single. The P1000 single channel sits on the reservation list, and this protocol needs one on the right mount, because the buffer is 1400 µL a well. Reserve it before anything else; only two appear on the list.

If you cannot get one, the protocol still runs on the P300 alone, but it costs you. Buffer becomes five loads of 280 µL per well instead of two of 700, which is about 30 trough trips for six wells, and mixing falls back to 300 µL strokes in a 1500 µL well. That weak mixing is the first thing we fixed. Tolerable for the dye test, wrong for the real protocol.

**The dyes are named, and two pairs beat one.** For the visual gradient, orange against bromophenol blue reads clearly across A1 to A6. For a number rather than an impression, fluorescein and rhodamine are the better pair: their excitation and emission are far enough apart to read both in one well without unmixing, so you get a measured ratio per well. Make the fluorescein up in the run's own buffer, since it dims below pH 7.

**Modules occupy slots.** The protocol uses slots 1 to 4 and the trash, so nothing collides with a Thermocycler Gen1 at 7, 8, 10 and 11. But a temperature module or mag deck left on the deck by the previous team changes what position check sees. Clear the deck first and confirm it.

## Before you touch the robot

Everything here happens on your laptop and catches the errors that are expensive to find on the deck.

- [ ] Install the current Opentrons App (free, macOS, no account and no robot needed).
- [ ] Add both custom definitions: Labware, then Import, then the two 4titude JSON files. The robot receives them with the protocol; it does not have them already.
- [ ] Import `matrix_mixing_p1000.py` and let the app analyse it. The deck map should show the 4ti0136 plate in slot 2 and the 4ti0131 trough in slot 3, named as such.
- [ ] Read the plan table the protocol prints before anything moves, and check every row against the spreadsheet it came from.
- [ ] Note the fills it asks for: 1330 µL dye1 in A1, 1270 µL dye2 in A2, 9400 µL buffer in A3. Those already include 1000 µL per channel that the pipette cannot reach.

If the app reports an analysis error, nothing below is worth attempting. The simulator here and the app's analyser run the same code, so the two should agree.

## Deck setup and position check

The deck layout is fixed by the constants at the top of the protocol. Lay it out exactly this way, or change the constants.

| Slot | Labware |
| --- | --- |
| 1 | Opentrons 300 µL tip rack |
| 2 | 4ti0136 96-well plate, 2200 µL |
| 3 | 4ti0131 12-channel trough, 21 mL |
| 4 | Opentrons 1000 µL tip rack |
| 12 | Fixed trash |

- [ ] Confirm the pipettes match the mounts: P300 single gen2 on the left, P1000 single gen2 on the right. A swapped mount is the most common first-run failure and the protocol cannot detect it.
- [ ] Run pipette calibration and tip length calibration for both racks if this robot has not had them.
- [ ] Run Labware Position Check for all four labware and save the offsets.

Position check matters more than usual here. The app ships no factory offsets for custom definitions, so the 4titude plate and trough rely entirely on what you measure. Repeat it whenever a labware changes slot.

## Stage 1: dry run, nothing in the labware

Empty plate, empty trough, full tip racks. You are watching heights and travel, not liquid.

- [ ] Tips seat properly on both pipettes, and the P1000 picks up from slot 4 rather than slot 1.
- [ ] At the trough, the tip descends to 1 mm above the bottom of the V without touching it. This is the height most likely to be wrong after position check.
- [ ] At the plate, the tip stops 2 mm below the rim and never enters the well during dispensing.
- [ ] During mixing, the tip goes down to 2 mm and comes up to 9.5 mm, both well inside a 36.1 mm well.
- [ ] The gantry reaches the trash and drops tips into it cleanly.

Stop the run if a tip visibly bottoms out, if the gantry stalls, or if anything scrapes. A dry run costs five minutes and is the only stage where a collision is free.

Expect 9 tips, 15 trips to the trough and 15 to the trash.

## Stage 2: water run, weighed

Water in all three channels, at the fills the protocol printed. This stage answers one question: does each well receive the volume the table promised?

Weigh the empty plate, run, weigh it again. Water is about 0.998 g/mL at 20 °C, so six wells at 1500 µL should add roughly 9.0 g, and a well-by-well check needs the plate weighed between components.

| Check | Target | Acceptable |
| --- | --- | --- |
| Whole plate, after the run | 9.0 g | 8.6 to 9.4 g |
| One well, if weighed alone | 1.50 g | 1.43 to 1.58 g |

The lab has said 5% error is not a problem, which is the band above. Read a failure by its pattern rather than its size. Every well low together points at the trough height or the air gap; one well low points at that row in the table; a steady shortfall of roughly 20 µL per dispense points at the air gap being dispensed somewhere it should not be.

Also look for liquid anywhere other than A1 to A6, and for droplets on the plate between wells. Either means the tip is carrying liquid on its outside, which matters much more in the strain protocol than here.

## Stage 3: dye validation

Orange in A1 and bromophenol blue in A2, water as buffer, or fluorescein and rhodamine if you are reading the plate rather than looking at it. This is the stage the lab described, and it tests the thing they actually care about: that the right liquids reached the right wells.

The six wells hold a deliberate gradient. Dye1 climbs 30, 40, 50, 60, 70, 80 µL across A1 to A6 while dye2 falls 70, 60, 50, 40, 30, 20 µL, so the plate should read as a smooth colour ramp. A well out of sequence is visible instantly, which is the point of running it this way rather than with equal volumes.

- [ ] Photograph the plate against white, from directly above.
- [ ] Check the ramp is monotonic. Any well that breaks the sequence is a mapping error, not a volume error.
- [ ] Check mixing by sampling: draw 100 µL from the top of a well and 100 µL from the bottom, and compare them. They should match.
- [ ] With fluorescein and rhodamine, transfer 200 µL to a flat 96-well plate and read both channels. A 1500 µL deep well is too deep to read directly. The ratio per well should track the table, and both dyes read in one well without unmixing.

What this proves: the combination map, the mixing, and that nothing crossed between wells. What it does not prove is absolute volume, which is stage 2's job. Run both.

## Stage 4: surrogate strain panel

No live Agrobacterium is allowed at the hackathon, so this stage changes shape. That is not a downgrade. With fluorescent dyes standing in for strains you can measure every component in every well, which culture does not let you do at all.

- [ ] Treat three dyes as three strains: fluorescein, rhodamine and cascade blue, one channel each, plus buffer. Check the plate reader can excite near 400 nm for cascade blue; if not, use bromophenol blue as the third and read it by absorbance at 590 nm.
- [ ] Build a genuine combinatorial design on the 24-well plate, each well a different subset at different volumes, driven by the same CSV the real protocol will read. A wrong combination shows as a wrong colour before anything is measured.
- [ ] Include single-dye wells and a dilution series of each dye, so you can correct the bleed between fluorescein and rhodamine and convert readings into volumes.
- [ ] Report volume delivered per component per well. Across 24 wells that is a far stronger accuracy claim than a weighed plate, and it is the claim the lab actually cares about.
- [ ] Repeat one plate with 50% glycerol as the buffer, and one with ethanol, to see how the protocol copes with a viscous liquid and with a low surface tension one.

Expect the glycerol run to need lower flow rates and a longer pause in the source; ethanol wets plastic and drips, which is exactly what the air gap exists for. Both are worth running because the lab's own glycerol stocks behave this way, and because a protocol that survives them will not be troubled by culture, which handles like water.

What the surrogates cannot show: cells settling between visits, foaming if the buffer carries a surfactant, and whether the OD arithmetic lands. Those wait for a run with real cultures in the lab, where what gets handed over is the CSV, not the code. Say so plainly in the write-up. A result that names its own limits is worth more than one that does not.

## What the client's spreadsheet settles

The experiment sheet from 24 November 2026 answers most of the open questions, and corrects one thing we had wrong.

| Quantity | Value from the sheet |
| --- | --- |
| Combinations | 24, of 3 or 4 strains each |
| Distinct strains | 19 |
| Strain dose | 24 to 44 µL, constant per strain across every well it appears in |
| Largest single strain requirement | 0.594 mL for the whole run |
| Buffer | 33.15 mL across the 24 tubes |
| Target | OD600 0.2 for the mixture |

**The OD target is for the mixture, not for each strain.** Every volume in the sheet is `(0.2 / 4 × 1.5 mL) / corrected OD`, which puts each strain slot at OD 0.05 so that four of them sum to 0.2. All 93 volumes match that formula exactly. We had it the other way round, which would have produced volumes four times too large had the arithmetic been ours. It is theirs, so no harm done.

**One question for the lab.** Five combinations use three strains rather than four, and the divisor stays at four, so those mixtures come out at OD 0.15 rather than 0.2. That is defensible if the point is to keep each component at the same OD across every combination, but it is worth confirming rather than assuming.

**The source must be keyed by strain, not by column.** The same strain sits in different P1 to P4 slots in different rows: pDC-A2K-0060 is P3 in combination 1 and P2 in combination 3. A CSV that maps the four columns to four source wells would give one strain several channels and reuse a tip across different cultures. Key on the strain identifier, assign each a source position, and have each tip visit every well that strain appears in.

**The trough is now out of the question for strains.** Nineteen strains do not fit twelve channels, and more decisively, no strain needs more than 0.6 mL for the entire run, which is less than the 1 mL a trough channel keeps as dead volume. Tubes or the 24-well stock plate, with the buffer's 33 mL in a 50 mL Falcon or two trough channels.

**The run is cheaper than feared.** Because a strain's dose is the same in every well it appears in, one P300 load of 280 µL covers about nine wells. Tips come to 19 for strains plus 24 for mixing, and the deck needs five slots: two tip racks, the destination rack, the strain source, and the buffer.

## Scaling to the real protocol

The code was written to be extended this way, so most of the change is in the editable block rather than the logic.

**Destination.** The client would rather have tubes than a plate, because tubes are easier to label; a second 24 deep-well plate is the fallback. Either works, because `PLATE` is one constant and everything geometric is read from the definition. One trap: do not use 1.5 mL Eppendorfs for a 1.5 mL final volume. The tube is then full to the brim and the mixing tip displaces enough liquid to overflow it. Use 2.0 mL tubes in the same 24-position rack, which keeps the labelling and leaves 500 µL of headroom. The protocol now refuses the 1.5 mL case rather than running it.

**Sources.** Strains are grown in 24 deep-well plates, so the stock plate can serve as the source and the trough is needed only for buffer. That is the right way round: it avoids pouring culture into a channel that keeps 1000 µL of it. The code currently assumes one source labware for everything, so this is the first thing to generalise when the CSV reader goes in.

**Pipettes.** Strain volumes of 24 to 50 µL sit in P300 territory, and buffer at roughly 1.4 mL a well is P1000 work. That is exactly the two mounts, with no P20 needed, so the reservation list still only costs you the P1000.

**Volumes.** `FINAL_VOLUME` stays at 1500 µL. The buffer stops being typed and becomes the remainder once the strains are summed, which removes the class of error the 1500 µL check currently catches.

**Two CSVs**, as the lab asked, replacing the `VOLUMES` table:

| File | Columns | Purpose |
| --- | --- | --- |
| `strains.csv` | strain, reservoir well | Which channel holds which culture |
| `plate.csv` | destination well, strain, volume in µL | One row per strain per well |

The checks to add are small and all belong before the first tip: every strain in `plate.csv` exists in `strains.csv`, no strain appears twice in one well, and no well's strains exceed the final volume.

**Budgets at 24 wells.** Tips come to the number of strains plus 24 for mixing, so one 1000 µL rack covers any realistic run. The trough has 12 channels, which caps you at 11 strains plus buffer; beyond that, add a second trough in slot 5 or 6, or use a 96-well plate as the source with the P300. Slots 5 to 11 are free, so the deck is not the constraint.

**Source vessels are worth reconsidering.** The trough loses 1000 µL a channel to dead volume, which is cheap for buffer and expensive for culture: eleven strains means eleven millilitres of Agrobacterium poured away. The kit includes 1.5 and 2.0 mL Eppendorfs and 15 mL Falcons, where the dead volume is a fraction of that. Tubes for the strains and the trough for buffer is probably the better arrangement, and it is worth testing before the first full plate rather than after it.

**Buffer will outgrow one channel.** Twenty-four wells at 1.5 mL is 36 mL of mixture; if strains are a third of that, buffer is around 25 mL against a channel that holds 21 mL. Plan for two channels or a 50 mL Falcon. The protocol refuses to start when a channel cannot hold what the run needs, so this appears as an error at the start rather than as a dry aspirate halfway through, but it is better to lay it out correctly.

## What to watch as it scales

**Travel path.** This is the one that matters. In the dye run every well receives every component, so a stray drop lands somewhere that was getting it anyway. With strains, a tip carrying one strain passes over wells that must not receive it, and a drop is exactly the wrong-combination failure the lab is trying to eliminate. The air gap and the drain pause help; ordering each strain's destinations so the tip travels the shortest path helps more; a touch-off on the destination wall is available because the plate, unlike the trough, permits it.

**Settling.** Agrobacterium settles in minutes, so the source mix before each load is not optional at scale, where a channel may sit for an hour between visits.

**Foaming.** If the infiltration buffer carries a surfactant such as Silwet L-77, 800 µL mixing strokes will foam, and foam ruins both the mixing and the volume. Worth asking the lab whether the surfactant is in the buffer the robot handles or added afterwards. If it is in the buffer, drop the flow rate and the stroke count.

**Evaporation.** A 1.5 mL volume in a deep well loses little over two or three hours, but cover the plate between stages if the room is dry.

**More than one plate.** Use `protocol.pause()` with a message naming the plate to swap, so the run blocks until someone confirms rather than filling a plate that is already full.

**The printed plan.** Keep reading it before each run. It is the cheapest check in the whole chain and the only one that catches a spreadsheet pasted into the wrong place.
