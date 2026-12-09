# OT-2 combinatorial mixing

**Protocol file:** `24.py` · **Version:** 3 pm build, 8 December 2026 · **Robot:** Opentrons OT-2

**Authors:** Mingyu Pan · Tianshu Wang · Ben Flowers · Alina Legostaeva

> ### Corrections to the 3 pm draft
>
> Three corrections and two additions were made to this version. Each is tagged inline
> with **[corrected]** or **[added]** so you can find it. Delete this box once you have
> read them.
>
> 1. **The retained tip** (§6, under *Sequence* and again under *Limits*). The draft noted
>    that carry-over "needs checking". It is more specific than that: the tip going back to
>    its source after visiting destinations is a path from open destination tubes into a
>    stock, which is the identity error the client calls unacceptable. The behaviour is
>    documented as it stands and named as a deviation from the protocol's one hard rule,
>    with the fix.
> 2. **Two numbers** (§6 *Sequence*, §4 *Source fills*). 39.1 mm is the full depth of a
>    2 mL Safe-Lock tube, i.e. the rim, not a height above the liquid — flagged for
>    verification against the file. And the 2000 µL source fills conflict with the client's
>    1 mL, which the Ritter plate makes worse.
> 3. **The missing-row hole** (§6 *Limits*). "Zero or blank means omit that stock" is true
>    and is also the one input error nothing catches, because the derived diluent absorbs
>    it. Added beside the duplicate-ID and negative-entry notes, with its detector.
>
> Additions: why the sources sit in slot 3 (§4), and the plate-reader result for the
> earlier version in the status note (§2).

---

## 2. Overview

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

**The priority:** getting the right components into the right destination matters more than
the last few percent of volume accuracy.

The worked example throughout this document, and the source of every real number in it, is
the run it was built for: 24 combinatorial *Agrobacterium* co-infiltration mixes, 3 or 4
strains each from a panel of 19, each tube topped to 1500 µL with agroinfiltration buffer.
The current setup prepares those 24 in 2 mL tubes; using 1.5 mL tubes requires checking and
updating the labware, capacities and liquid-handling heights.

**What it does for you**

- Reads the whole run from two CSVs, so changing the experiment means editing a table, not
  the code.
- Derives the diluent as the remainder, so no second number can disagree with your sheet.
- Validates the tables and the loaded volumes **before the first tip is picked up**, and
  prints a plan of every destination for you to check.
- Dispenses diluent first into empty tubes, which keeps one tip's worth of contact between
  the shared diluent and anything else.

**Status. [corrected]** Earlier builds in this family simulate clean and were validated on
hardware with fluorescent dyes — fluorescein within ±5 % of target in all 24 tubes, 1.8 %
spread, no carry-over — but this exact file's own simulation and run are not on record, and
none has been run with live *Agrobacterium*. Simulate it with its CSVs and real labware
before release.

---

## 3. What you change

Four settings, all in the commented block at the top of the script. The file as published
will not run anywhere else until all four are set. Nothing below that block needs editing
to change the experiment.

| Setting | Meaning | Reference value | When to change it |
| --- | --- | --- | --- |
| `SOURCES_CSV` | full path to the source table on the lab PC | `r"C:\Users\...\source_new.csv"` | every time the file moves or is renamed. **Keep the `r` prefix**, or the backslashes are read as escape characters and the path breaks invisibly. |
| `RECIPES_CSV` | full path to the recipe table | `r"C:\Users\...\recipes_24.csv"` | as above |
| `ROBOT_IP` | the robot's wired address, from Devices → Robot settings → Networking | `"169.254.66.38"` | **read it fresh every run.** That tested value is a link-local address assigned over a direct cable and does not persist. |
| `CSV_VERSION` | defeats the app's analysis cache | `1` | increment by one after every CSV edit, then re-import, or the robot keeps the copy it already has. |
| `WATER` | diluent well in the Falcon rack, and how much is actually in it, in µL | `("B4", 40000)` | whenever the well or the loaded volume changes. 24 destinations at 1500 µL need ≈ 33 mL plus trip overhead. The protocol refuses to start if the number is short of what the recipes demand. |

**The experiment itself is not in the code.** Which stocks exist, where they sit, which
combination gets which of them, and in what volume — all of that lives in the two CSVs.
Blank templates, a worked example and a plain-language guide are in
[`client_templates/`](client_templates/); start from
[`HOW_TO_FILL_IN.md`](client_templates/HOW_TO_FILL_IN.md).

| File | Fields |
| --- | --- |
| **Source CSV** | `mix` unique stock ID · `well` source position · `fill` starting volume in µL. Extra columns are ignored. |
| **Recipe CSV** | `tube` destination position · `final` final volume in µL · one column per stock, named exactly as its `mix` ID, holding transfer volumes in µL. Blank or zero omits that stock. **No diluent column and no notes columns** — any unrecognised column stops the run. |

### How the two tables become a tube

```mermaid
flowchart LR
    SRC["<b>Source CSV</b><br/>one row per stock<br/>mix · well · fill"]
    REC["<b>Recipe CSV</b><br/>one row per destination<br/>tube · final · one column per stock"]
    RACK["Source rack, slot 3<br/>each stock in its own well"]
    FAL["Falcon B4, slot 5<br/>the shared diluent"]
    TUBE["Destination tube, slot 2<br/>filled to <i>final</i>"]
    SRC -->|"where to draw each stock from"| RACK
    REC -->|"how much of each stock"| RACK
    RACK -->|"P300, stock by stock"| TUBE
    REC -->|"final − sum of volumes"| FAL
    FAL -->|"P1000, first, into the empty tube"| TUBE
```

One recipe row, read across, is one tube:

```
recipe row   tube=A1  final=1500   S01=31.3  S02=32.1  S03=32.9  S04=24   (rest blank)
                                      |         |         |        |
source CSV   S01→A1  S02→A2  S03→A3  S04→A4  …  gives the well each volume is drawn from
                                      |         |         |        |
tube A1      1379.7 µL diluent  +  31.3  +  32.1  +  32.9  +  24   =  1500.0 µL
             └── derived, never typed ──┘
```

### Changes requiring additional checks

Changing the labware, the pipettes or the liquid-handling heights is not a rename. The
destination definition and the stock dispense height go together; the source rack sets the
fill the sufficiency check demands; and the diluent draw height sets how much must be in
the Falcon. Change any of them and re-read [§4](#4-labware-setup) and
[§6](#6-what-the-robot-does) before running, then simulate.

---

## 4. Labware setup

OT-2 with a **P300 Single-Channel GEN2 on the right** and a **P1000 Single-Channel GEN2 on
the left**. The script requests API level 2.26; use compatible robot and app software, and
make the Ritter labware definition available during analysis and simulation.

| Slot | Labware | Load name | Contents |
| --- | --- | --- | --- |
| 1 | Opentrons 300 µL tip rack | `opentrons_96_tiprack_300ul` | 19 tips used for this example |
| 2 | 24-position rack, Eppendorf 2 mL Safe-Lock | `opentrons_24_tuberack_eppendorf_2ml_safelock_snapcap` | **destinations** A1–D6, empty and uncapped |
| 3 | Ritter 24-well source plate | `ritter430010066_24_wellplate_10000ul` | the stocks, at the positions in the source CSV |
| 4 | Opentrons 1000 µL tip rack | `opentrons_96_tiprack_1000ul` | one tip used |
| 5 | Falcon rack, 4 × 50 mL + 6 × 15 mL | `opentrons_10_tuberack_falcon_4x50ml_6x15ml_conical` | 40 000 µL of diluent in a 50 mL tube at B4 |

Deck as you face the robot. Leave every unlisted position clear.

```
   back     ┌──────────────┬──────────────┬──────────────┐
            │      10      │      11      │    TRASH     │
            │              │              │      12      │
            ├──────────────┼──────────────┼──────────────┤
            │       7      │       8      │       9      │
            │              │              │              │
            ├──────────────┼──────────────┼──────────────┤
            │   TIPS 1000  │   SOURCES    │   DILUENT    │
            │       4      │       3      │       5      │
            ├──────────────┼──────────────┼──────────────┤
            │   TIPS 300   │ DESTINATIONS │              │
            │       1      │       2      │       6      │
   front    └──────────────┴──────────────┴──────────────┘
```

**[added] The sources are in slot 3 because only the P300 goes there.** On the left mount a
P1000 cannot reach all of slot 3 — a touch-tip on its far column needs the gantry past the
+X hard limit and crashes. The diluent therefore lives in slot 5 and the P1000 never visits
slot 3.

Keep the full labware names in the script aligned with the physical items.

### Source fills

**[corrected] The 2000 µL source fills need a decision before a run with cultures.** The
client states the stocks arrive at **1 mL**. The sufficiency check demands
`needed + stir + (draw height + 0.5) × well area`, and the Ritter plate's wells are
16 × 16 mm, so in slot 3 it works out at roughly **1.5 mL per stock** whatever the recipe
says — a 1 mL fill is refused for the busiest stocks. A narrower source vessel is the lever,
not more liquid: in a 24-position 1.5 mL Eppendorf rack the same run passes at about 1 mL.
Either raise the fills in the Ritter plate, or change the source labware.

### Destination tubes

2 mL Safe-Lock, not 1.5 mL. At 1500 µL a 1.5 mL tube is full to the rim by definition, and
inserting a tip makes it overflow; in a 2 mL tube the same volume stands about 29 mm with
roughly 9 mm of clearance. Same rack, same well names, same slot.

---

## 5. What you do: setup and run

1. **Produce your two CSVs.** The recommended route is to hand an AI assistant three
   things — wherever the per-stock transfer volumes were calculated, whatever file holds
   the map of which stock sits in which source well, and the blank templates from
   [`client_templates/`](client_templates/) — and have it return the source and recipe CSVs
   in the template format. The files in this repository are the worked example, not your
   run.
2. **Check the CSVs before you use them**, however they were written: stock IDs and source
   positions are unique, each destination appears once, the IDs in the two files match
   exactly, and every intended stock has a volume. Save as comma-separated UTF-8, numbers
   without units. Keep the record of what each stock ID actually contains outside these
   files.
3. Save both CSVs on the Windows PC connected to the OT-2, in a dedicated folder rather
   than Downloads, which may be redirected to OneDrive and give a path other than the one
   you expect. If you downloaded anything from GitHub, use **Download raw file** and do not
   open and re-save it in Notepad — Notepad's Save As defaults to Text Documents and will
   silently make it `.csv.txt`.
4. Set the four values in [§3](#3-what-you-change), with the robot switched on and
   connected to the PC.
5. **Load the deck** as in [§4](#4-labware-setup): tips in slots 1 and 4, destination tubes
   empty and uncapped in slot 2, stocks at their CSV positions in slot 3, diluent in Falcon
   B4 in slot 5.
6. **Import the protocol** in the Windows app. On Windows the script uploads both CSVs
   during analysis and verifies the copied bytes; on the robot it reads them from
   `/var/lib/jupyter/notebooks`. Resolve any upload or analysis error before proceeding.
7. **Read the printed plan.** Check every destination's line against the intended recipe,
   and in particular **count the components on each line** — a missing CSV row is the one
   error the protocol cannot see (see [§6, Limits](#limits)). Confirm stock identities,
   deck positions, starting volumes, pipettes and available tips. Three things in that
   section decide whether to start at all: the retained tip if you are running live
   cultures, the source fill volumes, and that component count.
8. Complete the app's setup checks and the required simulation, then run the protocol.
9. When the robot finishes, **cap every destination tube and invert it five or six times**
   before sampling or measurement. Nothing is mixed by the robot.

---

## 6. What the robot does

```mermaid
flowchart TD
    A["Read both CSVs"] --> B["Run every check<br/>nothing has moved yet"]
    B -->|"a check fails"| X["Stop, naming the destination<br/>or stock at fault"]
    B -->|"all checks pass"| C["Print the plan: every destination<br/>and everything going into it"]
    C --> D["<b>Diluent phase</b><br/>one P1000 tip, into every destination<br/>while they are still empty"]
    D --> E["<b>Next stock</b>"]
    E --> F["Mix its source 3 × 200 µL"]
    F --> G["Draw this trip's volumes"]
    G --> H["Dispense into each destination of the trip,<br/>above the liquid, with a 10 µL air gap"]
    H -->|"more trips for this stock"| F
    H -->|"more stocks to do"| E
    H -->|"last stock done"| I["Operator caps each tube<br/>and inverts it 5–6 times"]
```

### Sequence

Diluent goes into every destination first, on one P1000 tip, while the tubes are still
empty. Each stock then follows on one P300 tip, kept for all of that stock's loading trips,
with the source mixed three times at 200 µL before every load. On shared trips the protocol
draws a 40 µL allowance, returns 20 µL before the first destination and returns the
remaining excess to the same source at the end. Stock is dispensed above the liquid, so the
tip never enters the mixture, and **the tip returns to its source between trips** — a
deviation from the protocol's one hard rule, listed under [Limits](#limits).

**[corrected] Check the stock dispense height against the file before release.** 39.1 mm
is the full depth of an Eppendorf 2 mL Safe-Lock tube, which makes it the rim rather than a
height above the liquid; the value 2 mm below the rim is 37. At 1500 µL the liquid stands
about 29 mm, so either clears it, but a dispense set at the rim leaves no margin for tube
seating or a tip that is not perfectly straight.

### Checks before movement

Before picking up a tip, the script checks duplicate destinations, unknown stock columns,
final volumes, transfer limits and predicted source sufficiency. Each failure stops the run
before any movement and names the destination or stock at fault. Liquid levels are geometric
estimates based on planned volumes; the robot does not measure the actual contents.

For a missing-file error, correct the full path and filename. For an upload error, check the
connection and wired IP. For a volume or source-sufficiency error, correct the recipe or
loaded volume; **do not lower aspiration heights simply to bypass the check.**

### Limits

**[corrected] A missing recipe row is the one input error nothing catches.** "Zero or blank
means omit that stock" is what makes the table easy to fill in, and it is also why a
four-stock destination given only three entries runs clean: the derived diluent absorbs the
shortfall, the tube still reaches exactly its final volume, and nothing in the CSV says how
many stocks that destination was supposed to have. **The detector is the printed plan**:
check the number of components on each destination's line against the expected count (4 for
combinations 1–19, 3 for 20–24, per `combination_numbers.csv`). This is the error the
client calls unacceptable, and a human reading the plan is the only thing that sees it.

**[corrected] One P300 tip is retained across all of a stock's loading trips, and returns
to the source after visiting destinations.** With dye that is merely a carry-over question.
With live cultures it is a path from open destination tubes back into a strain stock, and a
contaminated stock spoils every tube made from it, including the ones already finished.
**For a run with cultures, use a fresh tip per load** — the variant that does this costs
about four extra tips (23 instead of 19) and changes nothing else. Keep the retained tip
only for dye.

Input errors that still need manual review: duplicate source IDs can overwrite earlier rows,
repeated source positions are not rejected, and negative recipe entries are omitted rather
than rejected. The general CSV structure does not make this configuration suitable for
arbitrary liquids, volumes or labware.

Other limits worth knowing before a run:

- **Settling, foaming and the OD600 arithmetic have never been tested**, because validation
  used dye and water. A dye solution does not sediment; a culture does.
- **Diluent headroom is thin.** The run consumes about 33.2 mL and the sufficiency check
  needs about 39.6 mL of the declared 40 mL in the Falcon. A 25th destination or a higher
  final volume needs the diluent draw height lowered first.
- **Use a fresh 300 µL tip rack for each run.** A second run restarts at tip A1, so a
  part-used rack makes the pipette descend on empty positions and pipette air with no error.
- **Dispensing above the liquid is not hardware-validated** on this version — see the
  39.1 mm note above.

---

## 7. Supporting files

| File | What it is | Needed to run? |
| --- | --- | --- |
| `24.py` | the protocol | **yes** |
| your two CSVs | the experiment: stocks, positions, fills, volumes | **yes** |
| `labware/ritter430010066_24_wellplate_10000ul.json` | custom definition for the Ritter 24-well source plate; must be available to the app and to the simulator | **yes** |
| [`client_templates/`](client_templates/) | blank templates, `HOW_TO_FILL_IN.md`, a filled example, and `combination_numbers.csv` mapping combination numbers to tube positions | to prepare the CSVs, not at run time |
| Pseudocode document | high-level description of the protocol's logic, submitted separately | no — submission requirement |
| `run_24_1h31_results/` | fluorescence data and per-destination accuracy from the 7 December run of an earlier build | no — validation record |
| `quick_check_24/speedup/24_fast_sim.log` | simulation log of an earlier build, showing the printed plan and the full command stream | no — validation record |

No simulation log or hardware record exists for this build; see the status note in
[§2](#2-overview).
