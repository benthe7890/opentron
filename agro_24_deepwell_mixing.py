"""Agrobacterium co-infiltration mixes in a 24 deep well plate, OT-2.

The volumes are worked out in the spreadsheet, so this protocol does no OD
arithmetic. It takes two pasted blocks and moves liquid:

    SOURCE_CSV  which source well each strain sits in
    MIXES_CSV   per destination well, the strains and how much of each

Buffer tops every destination well up to FINAL_UL, so the buffer volume is
FINAL_UL minus the cultures in that well. A strain repeated across mixes sits
in ONE source well and is drawn from it as often as needed.

Paste from Excel: select the columns and paste, tabs and commas both work, a
header row is skipped, and empty cells are ignored.

Dry run:  python agro_24_deepwell_mixing.py
Simulate: opentrons_simulate -L . agro_24_deepwell_mixing.py
"""

import re

from opentrons import protocol_api

metadata = {"protocolName": "Agro co-infiltration mixes, 24 deep well"}
requirements = {"robotType": "OT-2", "apiLevel": "2.26"}

FINAL_UL = 1500.0  # every destination well is topped up to this with buffer

# The unit the volumes in MIXES_CSV are written in. The spreadsheet's
# "required (mL)" columns are mL, so that is the default. Getting this wrong by
# 1000x cannot pass silently: mL read as uL lands under the pipette minimum,
# and uL read as mL blows past FINAL_UL. Both stop the run with a message.
VOLUME_UNITS = "mL"  # "mL" or "uL"

# Source plate: strain, source well. Any further columns (an OD reading, say)
# are ignored, so the sheet's own columns can come along. Leave a well blank to
# have one assigned, in the order a dry run prints.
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

# Mixes: the destination well, then the strain names, then the SAME NUMBER of
# volumes in the same order. That is the sheet's own shape: the P1..P4 columns
# followed by the P1..P4 required columns. Paste both groups, drop the OD
# columns in between.
#
# A strain with no volume, or a volume of 0, is left out of that well, so the
# component tests' blank P3 pastes in as it stands.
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

WELLS = [f"{r}{c + 1}" for c in range(6) for r in "ABCD"]  # A1,B1,C1,D1,A2,...

P20_MIN_UL, P20_MAX_UL, P300_MAX_UL = 1.0, 20.0, 300.0
SOURCE_DEAD_UL = 300.0

SOURCE_LABWARE = DEST_LABWARE = "corning_24_wellplate_3.4ml_flat"
RESERVOIR_LABWARE = "4ti0131_12_reservoir_21000ul"
TROUGH_DEAD_UL = 2000.0
TROUGH_USABLE_UL = 21000.0 - TROUGH_DEAD_UL  # total minus what the tip misses
TROUGHS = ["A1", "A2", "A3", "A4", "A5", "A6"]

SLOTS = {"p300_tips": (1, 4), "p20_tips": 5, "dest": 2, "reservoir": 3, "source": 6}

# Every dispense is above the liquid surface, so one tip serves many wells.
SOURCE_H, TROUGH_H, MIX_H, TOP_H = 2, 2, 2, -3
MIX_REPS, MIX_UL = 6, 200.0


def split(total, most):
    """Equal parts, none bigger than one tip load."""
    parts = max(int(-(-total // most)), 1)
    return [total / parts] * parts


def rows(text):
    """Pasted spreadsheet text to lists of fields.

    Splits on tabs OR commas, so a block copied straight out of Excel works as
    well as a saved .csv. Blank lines and # comments go.
    """
    out = []
    for line in text.strip().splitlines():
        line = line.strip().rstrip(",")
        if line and not line.startswith("#"):
            out.append([f.strip() for f in re.split(r"[\t,]", line)])
    return out


def read_source():
    """SOURCE_CSV to {strain: source well}, filling in any blanks."""
    places, taken = {}, set()
    for i, fields in enumerate(rows(SOURCE_CSV)):
        if len(fields) < 2:
            raise ValueError(f"A source row needs strain, well: {fields}")
        name, well = fields[0], fields[1]
        if well and well not in WELLS:
            if i == 0:
                continue  # header row
            raise ValueError(f"'{well}' ({name}) is not a well on a 24-well plate")
        if name in places:
            raise ValueError(f"{name} is listed twice; one source well each")
        if well and well in taken:
            raise ValueError(f"source well {well} holds two strains")
        places[name] = well
        if well:
            taken.add(well)

    for name, well in places.items():  # blanks get what is left, in order
        if not well:
            places[name] = next(w for w in WELLS if w not in taken)
            taken.add(places[name])
    if not places:
        raise ValueError("No strains found in SOURCE_CSV")
    return places


def read_mixes():
    """MIXES_CSV to {destination well: {strain: uL}}.

    Each row is the well, then n strain names, then n volumes in the same
    order. Names and volumes are paired by POSITION, so a blank name or a zero
    volume drops that one and the rest stay aligned.
    """
    scale = {"mL": 1000.0, "uL": 1.0}.get(VOLUME_UNITS)
    if scale is None:
        raise ValueError("VOLUME_UNITS must be 'mL' or 'uL'")

    mixes = {}
    for fields in rows(MIXES_CSV):
        well, rest = fields[0], fields[1:]
        if well not in WELLS:
            continue  # header row, or a trailing note
        if well in mixes:
            raise ValueError(f"destination well {well} is listed twice")
        if len(rest) % 2:
            raise ValueError(
                f"{well} has {len(rest)} cells after the well: it needs the same "
                "number of volumes as strain names"
            )

        half = len(rest) // 2
        recipe = {}
        for name, text in zip(rest[:half], rest[half:]):
            if not name or not text:
                continue
            try:
                volume = float(text) * scale
            except ValueError:
                raise ValueError(f"{well}: '{text}' is not a volume for {name}")
            if volume == 0:
                continue
            if volume < 0:
                raise ValueError(f"{well}: {name} has a negative volume")
            recipe[name] = recipe.get(name, 0.0) + volume  # same strain twice sums
        if recipe:
            mixes[well] = recipe

    if not mixes:
        raise ValueError("No mixes found in MIXES_CSV")
    return mixes


def plan():
    """(places, recipes, skipped). recipes is {well: {strain: uL, buffer: uL}}."""
    places, mixes = read_source(), read_mixes()
    recipes, skipped = {}, []

    for well, volumes in mixes.items():
        unknown = [n for n in volumes if n not in places]
        if unknown:
            raise ValueError(f"{well} asks for {unknown}, not in SOURCE_CSV")

        total = sum(volumes.values())
        thin = {n: v for n, v in volumes.items() if v < P20_MIN_UL}

        if total > FINAL_UL:
            skipped.append(
                f"{well}: cultures total {total:.0f} uL, over the {FINAL_UL:.0f} uL "
                f"final volume (are the volumes really in {VOLUME_UNITS}?)"
            )
        elif thin:
            detail = ", ".join(f"{n} {v:.2f}" for n, v in thin.items())
            skipped.append(
                f"{well}: under the {P20_MIN_UL} uL pipette minimum ({detail}); "
                f"are the volumes really in {VOLUME_UNITS}?"
            )
        else:
            recipes[well] = {**volumes, "buffer": FINAL_UL - total}

    if not recipes:
        raise ValueError("No wells can be built: " + "; ".join(skipped))
    return places, recipes, skipped


def buffer_moves(recipes):
    """[(well, uL, trough)] in run order, and {trough: uL to draw}.

    Each aspirate is assigned to a trough, not just the bulk total: an
    aspirate that does not fit the trough in use comes off the next one.
    Splitting only the total strands a remainder in every trough and the run
    then meets an empty one partway through.
    """
    moves, fills, i = [], {}, 0
    for well, recipe in recipes.items():
        if recipe["buffer"] < P20_MIN_UL:
            continue
        for part in split(recipe["buffer"], P300_MAX_UL):
            while fills.get(TROUGHS[i], 0.0) + part > TROUGH_USABLE_UL:
                i += 1
                if i == len(TROUGHS):
                    raise ValueError("Out of troughs; add more to TROUGHS")
            fills[TROUGHS[i]] = fills.get(TROUGHS[i], 0.0) + part
            moves.append((well, part, TROUGHS[i]))
    return moves, fills


def demand(recipes):
    """uL drawn from each culture, most used first."""
    used = {}
    for recipe in recipes.values():
        for name, volume in recipe.items():
            if name != "buffer":
                used[name] = used.get(name, 0.0) + volume
    return dict(sorted(used.items(), key=lambda kv: -kv[1]))


def summary(places, recipes, skipped, fills):
    lines = [
        f"{len(recipes)} mixes, topped up to {FINAL_UL:.0f} uL. "
        f"Volumes read as {VOLUME_UNITS}."
    ]
    for well, recipe in recipes.items():
        culture = ", ".join(f"{n}={v:.1f}" for n, v in recipe.items() if n != "buffer")
        lines.append(f"{well}  buffer {recipe['buffer']:.0f}  {culture}")
    for trough, volume in fills.items():
        lines.append(f"trough {trough}: fill {volume + TROUGH_DEAD_UL:.0f} uL")
    for name, volume in demand(recipes).items():
        lines.append(f"source well {places[name]} ({name}): at least "
                     f"{volume + SOURCE_DEAD_UL:.0f} uL")
    return lines + [f"SKIPPED {s}" for s in skipped]


def run(protocol: protocol_api.ProtocolContext):
    places, recipes, skipped = plan()
    moves, fills = buffer_moves(recipes)
    for line in summary(places, recipes, skipped, fills):
        protocol.comment(line)

    tips300 = [protocol.load_labware("opentrons_96_tiprack_300ul", s)
               for s in SLOTS["p300_tips"]]
    tips20 = [protocol.load_labware("opentrons_96_tiprack_20ul", SLOTS["p20_tips"])]
    source = protocol.load_labware(SOURCE_LABWARE, SLOTS["source"])
    dest = protocol.load_labware(DEST_LABWARE, SLOTS["dest"])
    reservoir = protocol.load_labware(RESERVOIR_LABWARE, SLOTS["reservoir"])
    p300 = protocol.load_instrument("p300_single_gen2", "left", tip_racks=tips300)
    p20 = protocol.load_instrument("p20_single_gen2", "right", tip_racks=tips20)

    # Buffer first, one tip, so a strain's tip meets nothing but buffer.
    p300.pick_up_tip()
    for well, volume, trough in moves:
        p300.aspirate(volume, reservoir[trough].bottom(TROUGH_H))
        p300.dispense(volume, dest[well].top(TOP_H))
        p300.blow_out(dest[well].top(TOP_H))
    p300.drop_tip()

    # Then one strain at a time: the tip carries one culture, so it can visit
    # every well needing that culture before being thrown away.
    for name in demand(recipes):
        jobs = [(w, r[name]) for w, r in recipes.items() if name in r]
        well = source[places[name]]
        protocol.comment(f"{name} to {len(jobs)} wells")
        for pipette, most in ((p20, P20_MAX_UL), (p300, P300_MAX_UL)):
            batch = [j for j in jobs if (j[1] <= P20_MAX_UL) == (pipette is p20)]
            if not batch:
                continue
            pipette.pick_up_tip()
            for target, volume in batch:
                for part in split(volume, most):
                    pipette.aspirate(part, well.bottom(SOURCE_H))
                    pipette.touch_tip(well)
                    pipette.dispense(part, dest[target].top(TOP_H))
                    pipette.blow_out(dest[target].top(TOP_H))
            pipette.drop_tip()

    for well in recipes:
        p300.pick_up_tip()
        p300.mix(MIX_REPS, MIX_UL, dest[well].bottom(MIX_H))
        p300.blow_out(dest[well].top(TOP_H))
        p300.drop_tip()


if __name__ == "__main__":
    table, built, left = plan()
    print("\n".join(summary(table, built, left, buffer_moves(built)[1])))
