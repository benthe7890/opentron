"""DRAFT: 24-well Agrobacterium mixing protocol for an Opentrons OT-2.

Preserves the original 19 source strains, 24 recipes and 1500 uL final volume.
Volumes are inputs, not OD calculations; verify them against the spreadsheet.

Preview without Opentrons installed:
    python3 agro_24_deepwell_mixing_amended.py
Simulate with the Opentrons package installed:
    opentrons_simulate agro_24_deepwell_mixing_amended.py

HARDWARE IS NOT YET SELECTED. The Corning flat-bottom plates and NEST reservoir
below are built-in placeholders for simulation, not a confirmed deep-well setup.
Replace definitions, capacities, residual volumes and heights together once the
actual labware is selected. Do not assume a 24-well plate is interchangeable
with another 24-well plate. Set HARDWARE_CONFIRMED only after checking the setup.

Paste CSV or tab-separated text with exactly these columns:
    SOURCE_CSV: strain, well (additional columns are ignored)
    MIXES_CSV: well, P1, P2, P3, P4, V1, V2, V3, V4
Keep empty cells. Blank/zero volume is allowed only for an absent component;
a named component requires a numeric volume (zero explicitly omits it).
Volumes below 1 uL, invalid rows and overfilled recipes stop the entire plan.
Units must be checked by the user: plausible numbers cannot prove correct units.

Each culture aliquot uses a fresh tip, including after a destination visit.
Buffer is added first with one dedicated tip per pipette. Final mixing uses a
fresh P300 tip per destination. Source homogenisation, final mixing performance,
flow rates and liquid recovery still need experimental validation.
"""

import csv
import io
import math

metadata = {
    "protocolName": "DRAFT Agro 24-well mixes - reviewed",
    "description": "Validated input planning; provisional labware, not yet bench validated.",
}
requirements = {"robotType": "OT-2", "apiLevel": "2.26"}

HARDWARE_CONFIRMED = False
FINAL_UL = 1500.0
VOLUME_UNITS = "mL"  # Explicitly check this against the pasted spreadsheet.
COMPONENTS_PER_MIX = 4

SOURCE_CSV = """
strain,            well
pDC-A2K-0055_new,  A1
pDC-A2K-0008,      B1
pDC-A2K-0057,      C1
pDC-A2K-0060,      D1
pJK-A2K-0050C,     A2
pDC-A2K-0061,      B2
pDC-A2K-0062,      C2
pDC-A2K-0033,      D2
pDC-A2K-0034,      A3
pDC-A2K-0058,      B3
pDC-A2K-0059,      C3
pDC-A2K-0069,      D3
pDC-A2K-0070,      A4
pDC-A2K-0065,      B4
pDC-A2K-0066,      C4
pDC-A2K-0067,      D4
pDC-A2K-0068,      A5
pDC-A2K-0071,      B5
pDC-A2K-0072,      C5
"""

MIXES_CSV = """
well,  P1,                P2,             P3,             P4,             V1,     V2,     V3,     V4
A1,    pDC-A2K-0055_new,  pDC-A2K-0057,   pDC-A2K-0060,   pJK-A2K-0050C,  0.031,  0.032,  0.033,  0.024
B1,    pDC-A2K-0055_new,  pDC-A2K-0057,   pDC-A2K-0062,   pJK-A2K-0050C,  0.031,  0.032,  0.042,  0.024
C1,    pDC-A2K-0055_new,  pDC-A2K-0060,   pDC-A2K-0061,   pJK-A2K-0050C,  0.031,  0.033,  0.042,  0.024
D1,    pDC-A2K-0055_new,  pDC-A2K-0057,   pDC-A2K-0033,   pJK-A2K-0050C,  0.031,  0.032,  0.040,  0.024
A2,    pDC-A2K-0055_new,  pDC-A2K-0060,   pDC-A2K-0034,   pJK-A2K-0050C,  0.031,  0.033,  0.035,  0.024
B2,    pDC-A2K-0055_new,  pDC-A2K-0059,   pDC-A2K-0058,   pJK-A2K-0050C,  0.031,  0.030,  0.032,  0.024
C2,    pDC-A2K-0055_new,  pDC-A2K-0059,   pDC-A2K-0061,   pJK-A2K-0050C,  0.031,  0.030,  0.042,  0.024
D2,    pDC-A2K-0055_new,  pDC-A2K-0058,   pDC-A2K-0062,   pJK-A2K-0050C,  0.031,  0.032,  0.042,  0.024
A3,    pDC-A2K-0055_new,  pDC-A2K-0059,   pDC-A2K-0069,   pJK-A2K-0050C,  0.031,  0.030,  0.029,  0.024
B3,    pDC-A2K-0055_new,  pDC-A2K-0058,   pDC-A2K-0070,   pJK-A2K-0050C,  0.031,  0.032,  0.034,  0.024
C3,    pDC-A2K-0008,      pDC-A2K-0059,   pDC-A2K-0058,   pJK-A2K-0050C,  0.044,  0.030,  0.032,  0.024
D3,    pDC-A2K-0008,      pDC-A2K-0059,   pDC-A2K-0061,   pJK-A2K-0050C,  0.044,  0.030,  0.042,  0.024
A4,    pDC-A2K-0008,      pDC-A2K-0058,   pDC-A2K-0062,   pJK-A2K-0050C,  0.044,  0.032,  0.042,  0.024
B4,    pDC-A2K-0008,      pDC-A2K-0059,   pDC-A2K-0069,   pJK-A2K-0050C,  0.044,  0.030,  0.029,  0.024
C4,    pDC-A2K-0008,      pDC-A2K-0058,   pDC-A2K-0070,   pJK-A2K-0050C,  0.044,  0.032,  0.034,  0.024
D4,    pDC-A2K-0055_new,  pDC-A2K-0066,   pDC-A2K-0068,   pJK-A2K-0050C,  0.031,  0.032,  0.029,  0.024
A5,    pDC-A2K-0055_new,  pDC-A2K-0066,   pDC-A2K-0072,   pJK-A2K-0050C,  0.031,  0.032,  0.029,  0.024
B5,    pDC-A2K-0055_new,  pDC-A2K-0065,   pDC-A2K-0067,   pJK-A2K-0050C,  0.031,  0.031,  0.036,  0.024
C5,    pDC-A2K-0055_new,  pDC-A2K-0067,   pDC-A2K-0071,   pJK-A2K-0050C,  0.031,  0.036,  0.029,  0.024
D5,    pDC-A2K-0055_new,  pDC-A2K-0057,   ,               pJK-A2K-0050C,  0.031,  0.032,  0.000,  0.024
A6,    pDC-A2K-0055_new,  pDC-A2K-0060,   ,               pJK-A2K-0050C,  0.031,  0.033,  0.000,  0.024
B6,    pDC-A2K-0055_new,  pDC-A2K-0061,   ,               pJK-A2K-0050C,  0.031,  0.042,  0.000,  0.024
C6,    pDC-A2K-0055_new,  pDC-A2K-0062,   ,               pJK-A2K-0050C,  0.031,  0.042,  0.000,  0.024
D6,    pDC-A2K-0055_new,  pDC-A2K-0069,   ,               pJK-A2K-0050C,  0.031,  0.029,  0.000,  0.024
"""

WELLS = [f"{row}{column}" for column in range(1, 7) for row in "ABCD"]
LIMITS = {"p20": (1.0, 20.0), "p300": (20.0, 300.0)}
EPSILON_UL = 1e-6

# PROVISIONAL simulation deck. These are NOT deep-well plate definitions.
SOURCE_LABWARE = DEST_LABWARE = "corning_24_wellplate_3.4ml_flat"
RESERVOIR_LABWARE = "nest_12_reservoir_15ml"
SOURCE_CAPACITY_UL = DEST_CAPACITY_UL = 3400.0
TROUGH_CAPACITY_UL = 15000.0
SLOTS = {"p300_tips": (1, 4), "p20_tips": 5, "dest": 2, "reservoir": 3, "source": 6}
TROUGHS = ["A1", "A2", "A3", "A4", "A5", "A6"]

SOURCE_H, TROUGH_H, MIX_H, TOP_H = 2.0, 2.0, 2.0, -3.0
MIX_REPS, MIX_UL = 6, 200.0  # Original settings; effectiveness is unvalidated.
# For the provisional circular flat-bottom source, area * 3 mm is ~623 uL.
# 650 uL is a geometric planning allowance, NOT a measured dead volume.
# The original 300 uL is only ~1.45 mm deep, below a 2 mm aspiration point.
SOURCE_DEAD_UL = 650.0
TROUGH_DEAD_UL = 2000.0  # Provisional; verify with the actual reservoir/liquid.


def finite_number(value, label, minimum=0.0):
    """Reject NaN, infinity, negatives and invalid configuration numbers."""
    try:
        number = float(value)
    except (ValueError, TypeError):
        raise ValueError(f"{label}: expected a number, got {value!r}") from None
    if not math.isfinite(number) or number < minimum:
        raise ValueError(f"{label}: expected a finite number >= {minimum}, got {value!r}")
    return number


def rows(text):
    """Parse one CSV or TSV block; preserve quoted fields and trailing blanks."""
    lines = [line for line in text.splitlines()
             if line.strip() and not line.lstrip().startswith("#")]
    delimiter = "\t" if any("\t" in line for line in lines) else ","
    try:
        return [[field.strip() for field in row] for row in csv.reader(
            io.StringIO("\n".join(lines)), delimiter=delimiter,
            skipinitialspace=(delimiter == ","), strict=True)]
    except csv.Error as exc:
        raise ValueError(f"Invalid pasted table: {exc}") from None


def read_source():
    places, taken = {}, set()
    for index, fields in enumerate(rows(SOURCE_CSV)):
        if index == 0 and [v.lower() for v in fields[:2]] == ["strain", "well"]:
            continue
        if len(fields) < 2:
            raise ValueError(f"Source row needs strain and well cells: {fields}")
        name, well = fields[0], fields[1].upper()
        if not name or name.casefold() == "buffer":
            raise ValueError("Source strain must be nonempty and cannot be named 'buffer'")
        if name in places:
            raise ValueError(f"Source strain listed twice: {name}")
        if well and well not in WELLS:
            raise ValueError(f"Invalid source well {well!r} for {name}")
        if well in taken:
            raise ValueError(f"Source well {well} holds two strains")
        places[name] = well
        if well:
            taken.add(well)
    if not places or len(places) > len(WELLS):
        raise ValueError("SOURCE_CSV must contain between 1 and 24 unique strains")
    available = iter(well for well in WELLS if well not in taken)
    for name, well in places.items():
        if not well:
            places[name] = next(available)
    return places


def read_mixes(places):
    scale = {"mL": 1000.0, "uL": 1.0}.get(VOLUME_UNITS)
    if scale is None:
        raise ValueError("VOLUME_UNITS must be 'mL' or 'uL'")
    mixes = {}
    count = COMPONENTS_PER_MIX
    header = (["well"] + [f"p{i}" for i in range(1, count + 1)]
              + [f"v{i}" for i in range(1, count + 1)])
    for index, fields in enumerate(rows(MIXES_CSV)):
        if index == 0 and [v.lower() for v in fields] == header:
            continue
        if len(fields) != 1 + 2 * count:
            raise ValueError(f"Mix row needs exactly {1 + 2 * count} cells: {fields}")
        well = fields[0].upper()
        if well not in WELLS:
            raise ValueError(f"Invalid destination well {fields[0]!r}; no rows are skipped")
        if well in mixes:
            raise ValueError(f"Destination well listed twice: {well}")
        recipe = {}
        for position, (name, value) in enumerate(
                zip(fields[1:1 + count], fields[1 + count:]), start=1):
            label = f"{well}, component {position} ({name or 'blank'})"
            if not value:
                if name:
                    raise ValueError(f"{label}: missing volume; use 0 to omit explicitly")
                continue
            volume = finite_number(value, label) * scale
            if not math.isfinite(volume):
                raise ValueError(f"{label}: volume is too large after unit conversion")
            if volume > FINAL_UL + EPSILON_UL:
                raise ValueError(f"{label}: component exceeds final volume; check units")
            if not name:
                if volume != 0:
                    raise ValueError(f"{label}: a positive volume needs a strain name")
                continue
            if name not in places:
                raise ValueError(f"{label}: strain is not in SOURCE_CSV")
            if volume:
                recipe[name] = recipe.get(name, 0.0) + volume
        # An explicit all-zero/blank recipe is a buffer-only control, not a lost row.
        mixes[well] = recipe
    if not mixes:
        raise ValueError("No mixes found in MIXES_CSV")
    return mixes


def aliquots(volume):
    """Choose pipette and equal aliquots, each within its specified range."""
    volume = finite_number(volume, "Transfer volume")
    if volume == 0:
        return None, []
    key = "p20" if volume <= LIMITS["p20"][1] else "p300"
    least, most = LIMITS[key]
    count = math.ceil(volume / most)
    part = volume / count
    if part < least or part > most:
        raise ValueError(f"Cannot transfer {volume:g} uL within the {key} range")
    return key, [part] * count


def demand(recipes):
    used = {}
    for recipe in recipes.values():
        for name, volume in recipe.items():
            if name != "buffer":
                used.setdefault(name, []).append(volume)
    return dict(sorted(((name, math.fsum(v)) for name, v in used.items()),
                       key=lambda item: -item[1]))


def plan():
    for name in ("FINAL_UL", "SOURCE_CAPACITY_UL", "DEST_CAPACITY_UL",
                 "TROUGH_CAPACITY_UL", "SOURCE_DEAD_UL", "TROUGH_DEAD_UL", "MIX_UL"):
        finite_number(globals()[name], name, minimum=1.0)
    if FINAL_UL > DEST_CAPACITY_UL:
        raise ValueError("FINAL_UL exceeds destination well capacity")
    if not LIMITS["p300"][0] <= MIX_UL <= min(LIMITS["p300"][1], FINAL_UL):
        raise ValueError("MIX_UL must fit both the P300 range and destination volume")
    if not isinstance(MIX_REPS, int) or isinstance(MIX_REPS, bool) or MIX_REPS < 1:
        raise ValueError("MIX_REPS must be a positive integer")
    if not isinstance(COMPONENTS_PER_MIX, int) or COMPONENTS_PER_MIX < 1:
        raise ValueError("COMPONENTS_PER_MIX must be a positive integer")
    if SOURCE_DEAD_UL >= SOURCE_CAPACITY_UL or TROUGH_DEAD_UL >= TROUGH_CAPACITY_UL:
        raise ValueError("Residual volume must be below the relevant well capacity")
    if not TROUGHS or len(TROUGHS) != len(set(TROUGHS)):
        raise ValueError("TROUGHS must be nonempty and unique")
    slots = list(SLOTS["p300_tips"]) + [SLOTS[k] for k in ("p20_tips", "dest", "reservoir", "source")]
    if len(slots) != len(set(slots)) or any(s not in range(1, 12) for s in slots):
        raise ValueError("Deck slots must be unique OT-2 slots 1-11")
    places = read_source()
    recipes = read_mixes(places)
    for well, recipe in recipes.items():
        total = math.fsum(recipe.values())
        if total > FINAL_UL + EPSILON_UL:
            raise ValueError(f"{well}: culture total {total:g} uL exceeds {FINAL_UL:g} uL; check units")
        for name, volume in recipe.items():
            try:
                aliquots(volume)
            except ValueError as exc:
                raise ValueError(f"{well}, {name}: {exc}; check units") from None
        buffer = max(0.0, FINAL_UL - total)
        if buffer < EPSILON_UL:
            buffer = 0.0  # Floating point noise only; real small top-ups must fail.
        aliquots(buffer)
        recipe["buffer"] = buffer
    for name, volume in demand(recipes).items():
        if volume + SOURCE_DEAD_UL > SOURCE_CAPACITY_UL:
            raise ValueError(f"{name}: demand plus residual exceeds one source well; replan sources")
    moves, fills = buffer_moves(recipes)
    tips = tip_counts(recipes, moves)
    if tips["p300"] > 96 * len(SLOTS["p300_tips"]) or tips["p20"] > 96:
        raise ValueError(f"Not enough tips for this plan: {tips}")
    return places, recipes, moves, fills, tips


def buffer_moves(recipes):
    """Assign every buffer aliquot to a trough with sufficient planned liquid."""
    moves, fills, index = [], {}, 0
    usable = TROUGH_CAPACITY_UL - TROUGH_DEAD_UL
    for well, recipe in recipes.items():
        pipette, parts = aliquots(recipe["buffer"])
        for part in parts:
            if part > usable:
                raise ValueError("A buffer aliquot exceeds usable trough capacity")
            while index < len(TROUGHS) and fills.get(TROUGHS[index], 0.0) + part > usable:
                index += 1
            if index == len(TROUGHS):
                raise ValueError("Insufficient buffer troughs for the planned transfers")
            trough = TROUGHS[index]
            fills[trough] = fills.get(trough, 0.0) + part
            moves.append((well, part, trough, pipette))
    return moves, fills


def tip_counts(recipes, moves):
    counts = {"p20": 0, "p300": len(recipes)}  # Final mixing tips.
    for key in {move[3] for move in moves}:
        counts[key] += 1  # Dedicated buffer tip per pipette, before any culture.
    for recipe in recipes.values():
        for name, volume in recipe.items():
            if name != "buffer":
                key, parts = aliquots(volume)
                counts[key] += len(parts)  # Fresh tip for every culture aliquot.
    return counts


def summary(places, recipes, moves, fills, tips):
    lines = [
        "DRAFT - labware, heights, liquid recovery and mixing are provisional.",
        f"{len(recipes)} mixes at {FINAL_UL:g} uL each; input units: {VOLUME_UNITS}.",
        f"Sources: {SOURCE_LABWARE}; destinations: {DEST_LABWARE}.",
        f"Buffer reservoir: {RESERVOIR_LABWARE}.",
        f"Tips required: P300 {tips['p300']}, P20 {tips['p20']}.",
    ]
    for well, recipe in recipes.items():
        culture = ", ".join(f"{name}={v:g}" for name, v in recipe.items() if name != "buffer")
        lines.append(f"{well}: buffer={recipe['buffer']:g} uL; cultures (uL): {culture or 'none'}")
    for trough, volume in fills.items():
        lines.append(f"Buffer {trough}: load at least {math.ceil(volume + TROUGH_DEAD_UL)} uL")
    for name, volume in demand(recipes).items():
        lines.append(f"Source {places[name]} ({name}): load at least {math.ceil(volume + SOURCE_DEAD_UL)} uL")
    for name in places:
        if name in demand(recipes):
            continue
        lines.append(f"Unused source: {places[name]} ({name}); no liquid needed")
    lines.append("Printed loads include provisional residuals; they are not measured recovery guarantees.")
    return lines


def validate_loaded_labware(source, dest, reservoir, recipes, fills, places):
    """Check loaded definitions before picking up any tips."""
    for name, volume in demand(recipes).items():
        well = source[places[name]]
        if volume + SOURCE_DEAD_UL > well.max_volume:
            raise ValueError(f"Source {places[name]} exceeds loaded labware capacity")
        if not 0 < SOURCE_H < well.depth:
            raise ValueError("SOURCE_H lies outside the source well")
        if SOURCE_LABWARE == "corning_24_wellplate_3.4ml_flat":
            area = math.pi * (well.diameter / 2) ** 2
            if SOURCE_DEAD_UL < area * (SOURCE_H + 1.0):
                raise ValueError("Source residual leaves less than 1 mm geometric immersion margin")
    for name in recipes:
        well = dest[name]
        if FINAL_UL > well.max_volume or not 0 < MIX_H < well.depth:
            raise ValueError("Destination volume or mix height does not fit loaded labware")
        if not -well.depth < TOP_H <= 0:
            raise ValueError("Dispense height must lie inside or at the well rim")
        if DEST_LABWARE == "corning_24_wellplate_3.4ml_flat":
            height = FINAL_UL / (math.pi * (well.diameter / 2) ** 2)
            if well.depth + TOP_H <= height + 1.0:
                raise ValueError("Dispense position is too close to the planned liquid surface")
            remaining_height = (FINAL_UL - MIX_UL) / (math.pi * (well.diameter / 2) ** 2)
            if remaining_height <= MIX_H:
                raise ValueError("Mix aspiration would expose the tip above the liquid")
    for name, volume in fills.items():
        well = reservoir[name]
        if volume + TROUGH_DEAD_UL > well.max_volume or not 0 < TROUGH_H < well.depth:
            raise ValueError(f"Reservoir {name}: fill or aspiration height does not fit loaded labware")


def run(protocol):
    places, recipes, moves, fills, tips = plan()
    for line in summary(places, recipes, moves, fills, tips):
        protocol.comment(line)
    if not protocol.is_simulating() and not HARDWARE_CONFIRMED:
        raise RuntimeError("Draft only: select/check actual labware and settings before setting HARDWARE_CONFIRMED=True")

    tips300 = [protocol.load_labware("opentrons_96_tiprack_300ul", slot)
               for slot in SLOTS["p300_tips"]]
    tips20 = [protocol.load_labware("opentrons_96_tiprack_20ul", SLOTS["p20_tips"])]
    source = protocol.load_labware(SOURCE_LABWARE, SLOTS["source"])
    dest = protocol.load_labware(DEST_LABWARE, SLOTS["dest"])
    reservoir = protocol.load_labware(RESERVOIR_LABWARE, SLOTS["reservoir"])
    validate_loaded_labware(source, dest, reservoir, recipes, fills, places)
    pipettes = {
        "p300": protocol.load_instrument("p300_single_gen2", "left", tip_racks=tips300),
        "p20": protocol.load_instrument("p20_single_gen2", "right", tip_racks=tips20),
    }

    # Buffer first: destinations must start empty. No source culture is present.
    for key, pipette in pipettes.items():
        jobs = [move for move in moves if move[3] == key]
        if not jobs:
            continue
        pipette.pick_up_tip()
        for target, volume, trough, _ in jobs:
            pipette.aspirate(volume, reservoir[trough].bottom(TROUGH_H))
            pipette.dispense(volume, dest[target].top(TOP_H))
            pipette.blow_out(dest[target].top(TOP_H))
        pipette.drop_tip()

    for name in demand(recipes):
        protocol.comment(f"Transferring {name}; fresh tip for every aliquot")
        for target, recipe in recipes.items():
            if name not in recipe:
                continue
            key, parts = aliquots(recipe[name])
            pipette = pipettes[key]
            for part in parts:
                pipette.pick_up_tip()
                pipette.aspirate(part, source[places[name]].bottom(SOURCE_H))
                pipette.dispense(part, dest[target].top(TOP_H))
                pipette.blow_out(dest[target].top(TOP_H))
                pipette.drop_tip()

    p300 = pipettes["p300"]
    for target in recipes:
        p300.pick_up_tip()
        p300.mix(MIX_REPS, MIX_UL, dest[target].bottom(MIX_H))
        p300.blow_out(dest[target].top(TOP_H))
        p300.drop_tip()


if __name__ == "__main__":
    try:
        print("\n".join(summary(*plan())))
    except ValueError as exc:
        raise SystemExit(f"INPUT ERROR: {exc}") from None
