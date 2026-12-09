# READ ME - TEAM 3 - Combinatorial mixing

**Authors:** Mingyu Pan · Tianshu Wang · Ben Flowers · Alina Legostaeva

## 1. Overview

`24.py` is an OT-2 ready protocol that prepares X combinations from a set of Y stocks in
destination tubes (1.5 or 2 mL). Each destination receives

1. its own subset of the stocks at operator-specified volumes, and
2. a shared diluent bringing it to a specified final volume.

The operator calculates per-stock transfer volumes outside the protocol and supplies two
input CSV files:

1. a source table containing stock identities, locations and starting volumes;
2. a recipe table containing destination positions, final volumes and per-stock transfer
   volumes.

The protocol calculates the diluent as the remainder:

```
diluent volume = final volume − sum of stock transfer volumes
```

The operator loads the stock sources, the robot dispenses diluent first and then each stock
in turn. The operator caps and mixes the completed tubes by hand.

**Script prioritises:** getting the right components into the right destination matters more than
the last few percent of volume accuracy.

The worked example throughout this document, and the source of every real number in it, is the run it was built for: 24 combinatorial Agrobacterium co-infiltration mixes, 3 or 4 strains each from a panel of 19, each tube topped to 1500 µL with agroinfiltration buffer. **Other recipes must remain within the configured labware and pipette limits.**

**What it does for you**

- Reads the whole run from two CSVs, so changing the experiment means editing a table, not
  the code.
- Derives the diluent as the remainder, no need to calculate yourself.
- Validates the tables and the loaded volumes before the actual run.

**Status:** simulated and validated on hardware with fluorescent dyes. Not yet run with live Agrobacterium.

---

## 2. What you change

Five settings, all in the first block of the script, otherwise script won't run. Nothing below that block needs editing
to change the experiment.

| Setting | Meaning | Example | When to change |
| --- | --- | --- | --- |
| `SOURCES_CSV` | full path to Source CSV on the lab PC | `r"C:\Users\...\source_new.csv"` | file added, moves or renamed |
| `RECIPES_CSV` | full path to Recipe table | `r"C:\Users\...\recipes_24.csv"` | as above |
| `ROBOT_IP` | the robot's wired address| `"169.254.66.38"` | using a new robot |
| `CSV_VERSION` | input revision marker | `1` | increment after CSV edits, then re-import |
| `WATER` | diluent well and how much is actually in it, in µL | `("B4", 40000)` | well or loaded volume changes|

**To change the experiment -> change CSVs**
Templates and a guide are in
Templates and a guide:
[`sources_19_template.csv`](sources_19_template.csv),
[`recipes_24_template.csv`](recipes_24_template.csv),
[`HOW_TO_FILL_IN.md`](HOW_TO_FILL_IN.md).


**Change with care**: · Labware · pipettes · the liquid-handling heights & speeds.

---

## 3. Labware setup

- **P300 Single-Channel GEN2 on the right**
- **P1000 Single-Channel GEN2 on the left**
- 2 ml and 1.5 ml destinations tube can both be used. However, in 1,500 µL recipes liquid reached 1.5 ml tube brim as pipette tip displaces the liquid.
- The configured starting diluent volume is 40,000 µL.

| Slot | Labware | JSON Name |
| --- | --- | --- |
| 1 | Opentrons 300 µL tip rack | `opentrons_96_tiprack_300ul` |
| 2 | 24-position rack, Eppendorf 2 mL Safe-Lock | `opentrons_24_tuberack_eppendorf_2ml_safelock_snapcap` | 
| 3 | Ritter 24-well source plate | `ritter430010066_24_wellplate_10000ul` | 
| 4 | Opentrons 1000 µL tip rack | `opentrons_96_tiprack_1000ul` |
| 5 | Falcon rack, 4 × 50 mL + 6 × 15 mL | `opentrons_10_tuberack_falcon_4x50ml_6x15ml_conical` |

**Diluent placed in slot 5** to avoid the left-mounted P1000 reaching limit in slot 3

**Slot 3 used custom labware definition [`ritter430010066_24_wellplate_10000ul`](ritter430010066_24_wellplate_10000ul.json)**. Must be imported into the Opentron app 

<img width="2220" height="2407" alt="image" src="https://github.com/user-attachments/assets/5da2d0cf-94f6-453e-96d6-e96742f9a287" />
Figure 1. Example labware setup. Deck as you face the robot.

### Source fills
1000 µL fill will be refused by the "stock-sufficiency check", because Ritter plate's geometry sets a minimum usable fill of 1.5 mL per stock.

---

## 4. What you do: setup and run

1. **Produce two CSVs.** The suggested route: give an AI assistant 1) wherever the per-stock transfer volumes were calculated, 2) whatever file holds
   the map of which stock sits in which source well, and 3) the templates  [`sources_19_template.csv`](sources_19_template.csv) and
   [`recipes_24_template.csv`](recipes_24_template.csv), and 4) the guide
   [`HOW_TO_FILL_IN.md`](HOW_TO_FILL_IN.md). Have it return the source and recipe CSVs
   in the template format.
2. Save CSVs on the PC connected to the OT-2, in a dedicated folder.
3. Copy Paste their complete paths into `SOURCES_CSV` and `RECIPES_CSV` near the top of the protocol script. **Keep the `r` before the quotes**, without it the path breaks invisibly to the checks.
4. In the Opentrons app, open Devices → Robot settings → Networking. Copy the wired IP into ROBOT_IP.
5. Set the remaining values in [§2](#2-what-you-change).
6. **Load the deck** as in [§3](#3-labware-setup).
7. **Import the protocol** in the app. The protocol uploads both CSVs.
   during analysis and verifies them.
8. **Run.** Complete the app's setup checks and start.
9. **Cap every destination tube and invert it five or six times**
   before sampling or measurement.

---

## 5. What the robot does

### Checks before any movement

The script checks for: CSVs access · destination tubes listed twice· final volume fits tubes · stock transfer within pipette limits · each source hold enough stock. 

Each failure names the destination or stock at fault.

You correct the errors. For a missing-file error, correct the full path and filename. For an upload error, check the
connection and wired IP. For a volume or source-sufficiency error, correct the recipe or
loaded volume.

### Limits

-**The robot doesn't actually measure the liquid levels**. So for the checks are arithmetic, estimated them based on volumes you supply (`fill` column in Source CSV and the number in `WATER`). Declare less volume - run stops. Declare more - checkes are passed but tips will draw air though the run.

-**Proof-read input files** because blank or negative entries in CSVs are omitted rather than rejected.  

-**One P300 tip is kept per stock and returns to its source** after visiting multiple destinations. For live cultures this may be a contamination risk. The tip draws headspace air from each open tube and blows it back into the shared stock. Though we have set high dispence height, this is not a guaranteed prevention. Consider switch tips per culture transfer.

