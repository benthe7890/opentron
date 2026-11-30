"""Agrobacterium co-infiltration mixes in 12 troughs, OT-2.

The volumes are worked out in the spreadsheet, so this protocol does no OD
arithmetic. It takes two pasted blocks and moves liquid:

    SOURCE_CSV  which source trough each strain sits in
    MIXES_CSV   per destination trough, the strains and how much of each

Buffer tops every destination up to FINAL_UL, so the buffer volume is FINAL_UL
minus the cultures in that trough. A strain repeated across mixes sits in ONE
source trough and is drawn from it as often as needed.

Paste from Excel: select the columns and paste, tabs and commas both work, a
header row is skipped, and empty cells are ignored. A well name that is not on
the labware stops the run rather than being passed over, so a typo cannot
quietly cost you a mix; put a # in front of any row that is a note.

Hardware (OT-2). Labware and slots are set in the block after MIXES_CSV,
pipettes in run():

    Left mount   P300 single GEN2, 300 uL tips in slots 1 and 4
    Right mount  P20 single GEN2, 20 uL tips in slots 5 and 7
    Slot 2       destination, 4titude 4ti-0131 12 trough reservoir, A1-A12
    Slot 6       source cultures, a second 4ti-0131, one strain per trough
    Slot 3       buffer, a third 4ti-0131; ALL the buffer comes from A1 and
                 the other eleven troughs stay empty

Moving to a 24 well plate later means changing SOURCE_LABWARE, DEST_LABWARE and
WELLS. Nothing else is tied to the trough: every height and dead volume is
checked against the labware that is actually loaded, so check_deck() will say
what no longer fits instead of letting the run start.

Cross-contamination: every culture aliquot gets a fresh tip, which is then
thrown away, so no tip ever goes back into a stock trough after visiting a
mix. That is what lets each aliquot be dispensed under the surface, where the
hanging droplet a 24 uL air dispense leaves on the tip is recovered instead of
lost. Buffer goes in first on a single tip, which only ever meets buffer.

Mixing: a single channel tip stirring a 2 mm film spread over 72 mm of trough
only moves liquid near the tip. The mix at the end is a help, not a guarantee;
mix by hand or on a shaker before infiltrating.

Dry run:  python agro_24_deepwell_mixing.py
Simulate: opentrons_simulate -L . agro_24_deepwell_mixing.py
"""

import math
import re

from opentrons import protocol_api

metadata = {"protocolName": "Agro co-infiltration mixes, 12 troughs"}
requirements = {"robotType": "OT-2", "apiLevel": "2.26"}

FINAL_UL = 1500.0  # every destination is topped up to this with buffer

# The unit the volumes in MIXES_CSV are written in. The spreadsheet's
# "required (mL)" columns are mL, so that is the default. Getting this wrong by
# 1000x cannot pass silently: mL read as uL lands under the pipette minimum,
# and uL read as mL blows past FINAL_UL. Both stop the run with a message.
VOLUME_UNITS = "mL"  # "mL" or "uL"

# Source troughs: strain, trough. Any further columns (an OD reading, say) are
# ignored, so the sheet's own columns can come along. Leave a trough blank to
# have one assigned, in the order a dry run prints.
SOURCE_CSV = """
strain,            well
pDC-A2K-0055_new,  A1
pDC-A2K-0008,      A2
pDC-A2K-0057,      A3
pDC-A2K-0060,      A4
pJK-A2K-0050C,     A5
pDC-A2K-0061,      A6
pDC-A2K-0062,      A7
pDC-A2K-0033,      A8
pDC-A2K-0034,      A9
pDC-A2K-0058,      A10
pDC-A2K-0059,      A11
pDC-A2K-0069,      A12
"""

# Mixes: the destination trough, then the strain names, then the SAME NUMBER of
# volumes in the same order. That is the sheet's own shape: the P1..P4 columns
# followed by the P1..P4 required columns. Paste both groups, drop the OD
# columns in between.
#
# A strain with no volume, or a volume of 0, is left out of that trough, so the
# component tests' blank P3 pastes in as it stands.
MIXES_CSV = """
well,  P1,                P2,             P3,             P4,             V1,     V2,     V3,     V4
A1,    pDC-A2K-0055_new,  pDC-A2K-0057,   pDC-A2K-0060,   pJK-A2K-0050C,  0.031,  0.032,  0.033,  0.024
A2,    pDC-A2K-0055_new,  pDC-A2K-0057,   pDC-A2K-0062,   pJK-A2K-0050C,  0.031,  0.032,  0.042,  0.024
A3,    pDC-A2K-0055_new,  pDC-A2K-0060,   pDC-A2K-0061,   pJK-A2K-0050C,  0.031,  0.033,  0.042,  0.024
A4,    pDC-A2K-0055_new,  pDC-A2K-0057,   pDC-A2K-0033,   pJK-A2K-0050C,  0.031,  0.032,  0.040,  0.024
A5,    pDC-A2K-0055_new,  pDC-A2K-0060,   pDC-A2K-0034,   pJK-A2K-0050C,  0.031,  0.033,  0.035,  0.024
A6,    pDC-A2K-0055_new,  pDC-A2K-0059,   pDC-A2K-0058,   pJK-A2K-0050C,  0.031,  0.030,  0.032,  0.024
A7,    pDC-A2K-0055_new,  pDC-A2K-0059,   pDC-A2K-0061,   pJK-A2K-0050C,  0.031,  0.030,  0.042,  0.024
A8,    pDC-A2K-0055_new,  pDC-A2K-0058,   pDC-A2K-0062,   pJK-A2K-0050C,  0.031,  0.032,  0.042,  0.024
A9,    pDC-A2K-0055_new,  pDC-A2K-0059,   pDC-A2K-0069,   pJK-A2K-0050C,  0.031,  0.030,  0.029,  0.024
A10,   pDC-A2K-0008,      pDC-A2K-0059,   pDC-A2K-0058,   pJK-A2K-0050C,  0.044,  0.030,  0.032,  0.024
A11,   pDC-A2K-0008,      pDC-A2K-0059,   pDC-A2K-0061,   pJK-A2K-0050C,  0.044,  0.030,  0.042,  0.024
A12,   pDC-A2K-0008,      pDC-A2K-0058,   pDC-A2K-0062,   pJK-A2K-0050C,  0.044,  0.032,  0.042,  0.024
"""

WELLS = [f"A{i}" for i in range(1, 13)]  # the 12 trough reservoir: A1..A12

SOURCE_LABWARE = DEST_LABWARE = "4ti0131_12_reservoir_21000ul"
RESERVOIR_LABWARE = "4ti0131_12_reservoir_21000ul"
BUFFER_TROUGH = "A1"  # one trough holds the lot; the other eleven stay empty

SLOTS = {
    "p300_tips": (1, 4),
    "p20_tips": (5, 7),
    "dest": 2,
    "reservoir": 3,
    "source": 6,
}

# Pipettes. P300_MIN_UL is the hardware floor; P300_PREFER_UL is where it is
# actually trusted. Below that the P20 takes the job in up to two loads, so a
# 24 uL aliquot is two accurate 12 uL loads rather than one load sitting on the
# P300's floor. Note the API does NOT enforce min_volume: ask a P300 for 5 uL
# and it will quietly try, so the choice has to be made here.
P20_MIN_UL, P20_MAX_UL = 1.0, 20.0
P300_MIN_UL, P300_MAX_UL = 20.0, 300.0
P300_PREFER_UL = 30.0
P20_LOADS_MAX = 2  # so the P20 covers anything up to 40 uL

# How much is left behind, unreachable. Buffer is cheap, so its figure is
# generous; culture is not, so its figure is the least that still covers the
# tip at SOURCE_H, and check_deck() confirms that against the real geometry.
TROUGH_DEAD_UL = 2000.0
SOURCE_DEAD_UL = 700.0
TROUGH_HEADROOM = 0.9  # never ask for a trough to be filled past this fraction

# Heights, mm above the well bottom, except TOP_H which is below the well top.
# A trough's liquid is shallow, so these are low: 1500 uL is about 2.3 mm deep
# and 700 uL about 1.1 mm.
SOURCE_H = 1  # aspirating culture
BUFFER_H = 2  # aspirating buffer, where there are centimetres of it
DISPENSE_H = 2  # buffer into an empty destination, low to avoid splashing
CULTURE_H = 1  # culture under the surface of the buffer already there
MIX_H = 1
TOP_H = -3  # blowing out, clear of the liquid
MIX_REPS, MIX_MAX_UL = 6, 300.0


def split(total, most):
    """Equal parts, none bigger than one load."""
    parts = max(int(-(-total // most)), 1)
    return [total / parts] * parts


def route(volume):
    """("p20"|"p300", parts) for one transfer, or None if it is too small.

    Every transfer goes through here, buffer included, so nothing can reach a
    pipette below its working range.
    """
    if volume < P20_MIN_UL:
        return None
    if volume < P300_PREFER_UL:
        return "p20", split(volume, P20_MAX_UL)
    parts = split(volume, P300_MAX_UL)
    if parts[0] < P300_MIN_UL:  # unreachable while the P20 covers P300_PREFER_UL
        raise ValueError(f"{volume} uL splits below the P300's {P300_MIN_UL} uL")
    return "p300", parts


def rows(text):
    """Pasted spreadsheet text to lists of fields.

    Splits on tabs OR commas, so a block copied straight out of Excel works as
    well as a saved .csv. Lines that are blank or all separators go, and so do
    # comments. Trailing empty cells are KEPT: the last column is a blank well
    or a missing volume as often as it is a stray comma, and dropping it turns
    a row that means something into one that is a cell short.
    """
    out = []
    for line in text.strip().splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        fields = [f.strip() for f in re.split(r"[\t,]", line)]
        if any(fields):
            out.append(fields)
    return out


def read_source():
    """SOURCE_CSV to {strain: source well}, filling in any blanks."""
    places, taken = {}, set()
    for i, fields in enumerate(rows(SOURCE_CSV)):
        if i == 0 and (len(fields) < 2 or fields[1] not in WELLS):
            continue  # header row
        # A row with no well column at all means the same as a blank one: give
        # it whatever is left over.
        name, well = fields[0], fields[1] if len(fields) > 1 else ""
        if not name:
            raise ValueError(f"A source row has no strain name: {fields}")
        if name == "buffer":
            raise ValueError("'buffer' cannot be a strain name; it is the top-up")
        if well and well not in WELLS:
            raise ValueError(f"'{well}' ({name}) is not on the labware ({WELLS[0]}-{WELLS[-1]})")
        if name in places:
            raise ValueError(f"{name} is listed twice; one source well each")
        if well and well in taken:
            raise ValueError(f"source well {well} holds two strains")
        places[name] = well
        if well:
            taken.add(well)

    for name, well in places.items():  # blanks get what is left, in order
        if not well:
            places[name] = next((w for w in WELLS if w not in taken), None)
            if places[name] is None:
                raise ValueError(f"No source well left for {name}")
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
    for i, fields in enumerate(rows(MIXES_CSV)):
        well, rest = fields[0], fields[1:]
        if i == 0 and well not in WELLS:
            continue  # header row
        if well not in WELLS:
            # Never skipped quietly: a mistyped well would mean a mix that is
            # simply never made, with nothing in the log to say so.
            raise ValueError(f"'{well}' is not on the labware ({WELLS[0]}-{WELLS[-1]})")
        if well in mixes:
            raise ValueError(f"destination well {well} is listed twice")
        # Names and volumes come in pairs, so an odd count ending in an empty
        # cell can only be a stray separator at the end of the line.
        if len(rest) % 2 and not rest[-1]:
            rest = rest[:-1]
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
    """(places, recipes, notes). recipes is {well: {strain: uL, buffer: uL}}."""
    places, mixes = read_source(), read_mixes()
    recipes, notes = {}, []

    for well, volumes in mixes.items():
        unknown = [n for n in volumes if n not in places]
        if unknown:
            raise ValueError(f"{well} asks for {unknown}, not in SOURCE_CSV")

        total = sum(volumes.values())
        thin = {n: v for n, v in volumes.items() if v < P20_MIN_UL}

        if total > FINAL_UL:
            notes.append(
                f"SKIPPED {well}: cultures total {total:.0f} uL, over the "
                f"{FINAL_UL:.0f} uL final volume (are the volumes really in "
                f"{VOLUME_UNITS}?)"
            )
            continue
        if thin:
            detail = ", ".join(f"{n} {v:.2f}" for n, v in thin.items())
            notes.append(
                f"SKIPPED {well}: under the {P20_MIN_UL} uL pipette minimum "
                f"({detail}); are the volumes really in {VOLUME_UNITS}?"
            )
            continue

        buffer = FINAL_UL - total
        if 0 < buffer < P20_MIN_UL:
            # Worth less than 0.1% of the well; pipetting it would be a
            # guess, so it is dropped and said out loud rather than faked.
            notes.append(
                f"{well}: buffer would be {buffer:.2f} uL, under the "
                f"{P20_MIN_UL} uL minimum; built to {total:.1f} uL instead"
            )
            buffer = 0.0
        recipes[well] = {**volumes, "buffer": buffer}

    if not recipes:
        raise ValueError("No wells can be built: " + "; ".join(notes))
    return places, recipes, notes


def buffer_moves(recipes):
    """[(well, pipette, uL)] in run order, and the total to draw.

    All of it comes out of one trough: 12 mixes need about 16.5 mL and a trough
    holds 21 mL, so spreading it only stranded a remainder in each one.
    """
    moves, total = [], 0.0
    for well, recipe in recipes.items():
        routed = route(recipe["buffer"])
        if routed is None:
            continue  # zero, or reported by plan() already
        pipette, parts = routed
        for part in parts:
            moves.append((well, pipette, part))
            total += part
    return moves, total


def demand(recipes):
    """uL drawn from each culture, most used first."""
    used = {}
    for recipe in recipes.values():
        for name, volume in recipe.items():
            if name != "buffer":
                used[name] = used.get(name, 0.0) + volume
    return dict(sorted(used.items(), key=lambda kv: -kv[1]))


def tip_counts(recipes, moves):
    """{pipette: tips needed}, so a run cannot stop halfway for want of one."""
    counts = {"p20": 0, "p300": 0}
    for pipette in {pipette for _, pipette, _ in moves}:
        counts[pipette] += 1  # buffer: one tip per pipette, start to finish
    for recipe in recipes.values():
        for name, volume in recipe.items():
            if name != "buffer":
                counts[route(volume)[0]] += 1  # a fresh tip for every aliquot
    counts["p300"] += len(recipes)  # one mixing tip per destination
    return counts


def well_area(well):
    """Cross-section in mm2, for turning a volume into a liquid depth."""
    if well.diameter is not None:
        return math.pi * (well.diameter / 2) ** 2
    return well.length * well.width


def depth_of(well, volume):
    """Liquid depth in mm, straight walls assumed.

    A V or U bottom holds a small volume higher than this, so for the checks
    below the figure errs the safe way: it under-reports how deep the liquid
    sitting over the tip really is.
    """
    return volume / well_area(well)


def check_deck(source, dest, reservoir, places, recipes, buffer_total):
    """Stop before the first move if the labware cannot do what the plan needs.

    The heights and dead volumes above are numbers for one particular trough.
    Checking them against the labware that is loaded is what makes them safe
    to change, or to carry over to the 24 well plate.
    """
    problems = []

    for labware, wells, what in (
        (dest, set(recipes), "destination"),
        (source, set(places.values()), "source"),
        (reservoir, {BUFFER_TROUGH}, "buffer"),
    ):
        missing = sorted(w for w in wells if w not in labware.wells_by_name())
        if missing:
            problems.append(
                f"{what} labware {labware.load_name} has no well "
                f"{', '.join(missing)}"
            )
    if problems:  # the rest of the checks would only raise KeyError
        raise ValueError("Deck does not match the plan: " + "; ".join(problems))

    dest_well = dest[next(iter(recipes))]
    if FINAL_UL > dest_well.max_volume:
        problems.append(
            f"{FINAL_UL:.0f} uL does not fit a {dest_well.max_volume:.0f} uL "
            f"well of {dest.load_name}"
        )
    if depth_of(dest_well, FINAL_UL) > dest_well.depth:
        problems.append(f"{FINAL_UL:.0f} uL stands deeper than {dest.load_name}")

    # Cultures go in under the surface of the buffer already there, so the
    # shallowest buffer in the run has to cover CULTURE_H. Above the surface
    # the transfer still happens, it just loses the hanging droplet.
    least = min(r["buffer"] for r in recipes.values())
    if depth_of(dest_well, least) < CULTURE_H:
        problems.append(
            f"the smallest buffer top-up, {least:.0f} uL, is only "
            f"{depth_of(dest_well, least):.1f} mm deep; drop CULTURE_H below that"
        )

    # Each aspirate height has to stay under the liquid that is left when the
    # vessel is down to its dead volume, or the last draws take in air.
    for well, dead, height, what in (
        (source[places[next(iter(places))]], SOURCE_DEAD_UL, SOURCE_H, "source"),
        (reservoir[BUFFER_TROUGH], TROUGH_DEAD_UL, BUFFER_H, "buffer"),
    ):
        if depth_of(well, dead) < height:
            needed = math.ceil(height * well_area(well) / 100) * 100
            problems.append(
                f"{what}: {dead:.0f} uL is only {depth_of(well, dead):.1f} mm "
                f"deep but the tip goes to {height} mm; use {needed:.0f} uL or "
                f"lower the height"
            )

    fill = buffer_total + TROUGH_DEAD_UL
    trough = reservoir[BUFFER_TROUGH]
    if fill > trough.max_volume * TROUGH_HEADROOM:
        problems.append(
            f"buffer trough {BUFFER_TROUGH} would need {fill:.0f} uL, past "
            f"{TROUGH_HEADROOM:.0%} of its {trough.max_volume:.0f} uL; split the "
            f"buffer over more troughs or run fewer mixes"
        )
    if problems:
        raise ValueError("Deck does not match the plan: " + "; ".join(problems))


def check_tips(counts, racks):
    """Raise unless the loaded racks hold the tips the run will get through."""
    short = {
        name: (need, len(racks[name]) * 96)
        for name, need in counts.items()
        if need > len(racks[name]) * 96
    }
    if short:
        detail = "; ".join(
            f"{name} needs {need} tips, racks hold {have}"
            for name, (need, have) in short.items()
        )
        raise ValueError("Not enough tips: " + detail)


def summary(places, recipes, notes, buffer_total, counts):
    lines = [
        f"{len(recipes)} mixes, topped up to {FINAL_UL:.0f} uL. "
        f"Volumes read as {VOLUME_UNITS}."
    ]
    for well, recipe in recipes.items():
        culture = ", ".join(f"{n}={v:.1f}" for n, v in recipe.items() if n != "buffer")
        lines.append(f"{well}  buffer {recipe['buffer']:.0f}  {culture}")
    lines.append(
        f"buffer trough {BUFFER_TROUGH}: fill {buffer_total + TROUGH_DEAD_UL:.0f} uL"
    )
    for name, volume in demand(recipes).items():
        lines.append(f"source well {places[name]} ({name}): at least "
                     f"{volume + SOURCE_DEAD_UL:.0f} uL")
    lines.append(f"tips: {counts['p20']} x 20 uL, {counts['p300']} x 300 uL")
    return lines + notes


def run(protocol: protocol_api.ProtocolContext):
    places, recipes, notes = plan()
    moves, buffer_total = buffer_moves(recipes)
    counts = tip_counts(recipes, moves)
    for line in summary(places, recipes, notes, buffer_total, counts):
        protocol.comment(line)

    racks = {
        "p300": [protocol.load_labware("opentrons_96_tiprack_300ul", s)
                 for s in SLOTS["p300_tips"]],
        "p20": [protocol.load_labware("opentrons_96_tiprack_20ul", s)
                for s in SLOTS["p20_tips"]],
    }
    source = protocol.load_labware(SOURCE_LABWARE, SLOTS["source"])
    dest = protocol.load_labware(DEST_LABWARE, SLOTS["dest"])
    reservoir = protocol.load_labware(RESERVOIR_LABWARE, SLOTS["reservoir"])
    pipettes = {
        "p300": protocol.load_instrument("p300_single_gen2", "left",
                                         tip_racks=racks["p300"]),
        "p20": protocol.load_instrument("p20_single_gen2", "right",
                                        tip_racks=racks["p20"]),
    }

    check_deck(source, dest, reservoir, places, recipes, buffer_total)
    check_tips(counts, racks)

    # Buffer first, one tip per pipette: at this point every destination holds
    # nothing but buffer, so the tip meets only what it already carries.
    buffer_well = reservoir[BUFFER_TROUGH]
    for pipette in {pipette for _, pipette, _ in moves}:
        tool = pipettes[pipette]
        tool.pick_up_tip()
        for well, which, volume in moves:
            if which != pipette:
                continue
            tool.aspirate(volume, buffer_well.bottom(BUFFER_H))
            tool.dispense(volume, dest[well].bottom(DISPENSE_H))
            tool.blow_out(dest[well].top(TOP_H))
        tool.drop_tip()

    # Then the cultures, a strain at a time so each trough is visited while its
    # cells are settled the same way. A fresh tip per aliquot, thrown away
    # after one destination, is what keeps a stock trough clean: no tip ever
    # returns to one. That in turn makes it safe to dispense under the surface,
    # which recovers the droplet an air dispense would leave on the tip.
    for name in demand(recipes):
        jobs = [(w, r[name]) for w, r in recipes.items() if name in r]
        well = source[places[name]]
        protocol.comment(f"{name} from {places[name]} to {len(jobs)} wells")
        for target, volume in jobs:
            pipette, parts = route(volume)
            tool = pipettes[pipette]
            tool.pick_up_tip()
            for part in parts:
                tool.aspirate(part, well.bottom(SOURCE_H))
                tool.dispense(part, dest[target].bottom(CULTURE_H))
                tool.blow_out(dest[target].top(TOP_H))
            tool.drop_tip()

    # A single channel tip cannot properly stir a trough; see the docstring.
    p300 = pipettes["p300"]
    for well in recipes:
        p300.pick_up_tip()
        p300.mix(MIX_REPS, min(MIX_MAX_UL, FINAL_UL / 2), dest[well].bottom(MIX_H))
        p300.blow_out(dest[well].top(TOP_H))
        p300.drop_tip()


if __name__ == "__main__":
    table, built, left = plan()
    bulk, total = buffer_moves(built)
    print("\n".join(summary(table, built, left, total, tip_counts(built, bulk))))
