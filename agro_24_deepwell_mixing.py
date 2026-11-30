"""Agrobacterium co-infiltration mixes in 12 troughs, OT-2.

Volumes come from the spreadsheet; this does no OD arithmetic. Paste SOURCE_CSV
(which trough each strain sits in) and MIXES_CSV (per destination, the strains
and how much of each); buffer tops every destination up to FINAL_UL. Tabs and
commas both work, a header row and empty cells are skipped, # comments a row
out, and a well that is not on the labware stops the run rather than quietly
costing you a mix.

Deck: P300 left, 300 uL tips in slots 1 and 4; P20 right, 20 uL tips in 5 and
7; destination 4ti0131 trough in slot 2, source cultures in 6, buffer in 3
drawn entirely from its A1.

Three things are not obvious. A fresh tip per culture aliquot, binned after one
destination, means no tip re-enters a stock trough, which is what makes it safe
to dispense under the surface and recover the droplet an air dispense leaves
hanging. route() keeps every transfer inside a pipette's real range, which the
API will not do for you. check() tests the heights, dead volumes and tip count
against the labware actually loaded, so a swap to a 24 well plate (change
SOURCE_LABWARE, DEST_LABWARE, WELLS) reports whatever no longer fits.

Mixing is one tip stirring a 2 mm film over 72 mm of trough: a help, not a
guarantee. Mix by hand or on a shaker before infiltrating.

Dry run:  python agro_24_deepwell_mixing.py
Simulate: opentrons_simulate -L . agro_24_deepwell_mixing.py
"""

import math
import re

from opentrons import protocol_api

metadata = {"protocolName": "Agro co-infiltration mixes, 12 troughs"}
requirements = {"robotType": "OT-2", "apiLevel": "2.26"}

FINAL_UL = 1500.0
VOLUME_UNITS = "mL"  # what MIXES_CSV is written in; "mL" or "uL"

# strain, trough. Further columns are ignored; a blank trough gets assigned.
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

# Trough, then n strain names, then the SAME NUMBER of volumes in that order:
# the sheet's P1..P4 columns followed by its required columns, ODs dropped. A
# strain with no volume, or 0, is left out of that mix.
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

WELLS = [f"A{i}" for i in range(1, 13)]

SOURCE_LABWARE = DEST_LABWARE = "4ti0131_12_reservoir_21000ul"
RESERVOIR_LABWARE = "4ti0131_12_reservoir_21000ul"
BUFFER_TROUGH = "A1"  # one trough holds the lot; the rest stay empty
SLOTS = {"p300_tips": (1, 4), "p20_tips": (5, 7),
         "dest": 2, "reservoir": 3, "source": 6}

# P300_MIN_UL is the hardware floor, P300_PREFER_UL where it is trusted: below
# that the P20 takes the job in up to two loads, so a 24 uL aliquot is two
# accurate 12 uL loads and not one sitting on the P300's floor.
P20_MIN_UL, P20_MAX_UL = 1.0, 20.0
P300_MIN_UL, P300_MAX_UL, P300_PREFER_UL = 20.0, 300.0, 30.0

# Left behind, unreachable. Buffer is cheap so its figure is generous; culture
# is not, so its figure is the least that still covers the tip at SOURCE_H.
TROUGH_DEAD_UL, SOURCE_DEAD_UL, TROUGH_HEADROOM = 2000.0, 700.0, 0.9

# mm above the well bottom, TOP_H below the well top. A trough is shallow:
# 1500 uL stands about 2.3 mm deep, 700 uL about 1.1 mm.
SOURCE_H, BUFFER_H, DISPENSE_H, CULTURE_H, MIX_H, TOP_H = 1, 2, 2, 1, 1, -3
MIX_REPS, MIX_MAX_UL = 6, 300.0


def route(volume):
    """("p20"|"p300", equal parts) for one transfer, or None if too small.

    Every transfer goes through here, buffer included, so nothing reaches a
    pipette below its working range.
    """
    if volume < P20_MIN_UL:
        return None
    name, most = ("p20", P20_MAX_UL) if volume < P300_PREFER_UL else ("p300", P300_MAX_UL)
    parts = math.ceil(volume / most)
    return name, [volume / parts] * parts


def rows(text):
    """Pasted text to lists of fields, splitting on tabs or commas.

    Trailing empty cells are kept: the last column is a blank well or a
    missing volume as often as it is a stray comma.
    """
    out = []
    for line in text.strip().splitlines():
        fields = [f.strip() for f in re.split(r"[\t,]", line.strip())]
        if any(fields) and not fields[0].startswith("#"):
            out.append(fields)
    return out


def read_source():
    """SOURCE_CSV to {strain: trough}, filling in any blanks."""
    places, taken = {}, set()
    for i, fields in enumerate(rows(SOURCE_CSV)):
        if i == 0 and (len(fields) < 2 or fields[1] not in WELLS):
            continue  # header
        name, well = fields[0], fields[1] if len(fields) > 1 else ""
        if not name or name == "buffer":  # "buffer" is the top-up's own key
            raise ValueError(f"'{name}' cannot be a strain name: {fields}")
        if name in places:
            raise ValueError(f"{name} is listed twice; one trough each")
        if well and well not in WELLS:
            raise ValueError(f"'{well}' ({name}) is not on the labware")
        if well and well in taken:
            raise ValueError(f"trough {well} holds two strains")
        places[name] = well
        if well:
            taken.add(well)

    for name, well in places.items():
        if not well:
            places[name] = next((w for w in WELLS if w not in taken), None)
            if places[name] is None:
                raise ValueError(f"No trough left for {name}")
            taken.add(places[name])
    if not places:
        raise ValueError("No strains found in SOURCE_CSV")
    return places


def read_mixes():
    """MIXES_CSV to {destination: {strain: uL}}, paired by position."""
    scale = {"mL": 1000.0, "uL": 1.0}.get(VOLUME_UNITS)
    if scale is None:
        raise ValueError("VOLUME_UNITS must be 'mL' or 'uL'")

    mixes = {}
    for i, fields in enumerate(rows(MIXES_CSV)):
        well, rest = fields[0], fields[1:]
        if i == 0 and well not in WELLS:
            continue  # header
        if well not in WELLS:
            raise ValueError(f"'{well}' is not on the labware ({WELLS[0]}-{WELLS[-1]})")
        if well in mixes:
            raise ValueError(f"destination {well} is listed twice")
        if len(rest) % 2 and not rest[-1]:
            rest = rest[:-1]  # names and volumes pair up, so this is a stray comma
        if len(rest) % 2:
            raise ValueError(f"{well} needs as many volumes as strain names: {rest}")

        half, recipe = len(rest) // 2, {}
        for name, text in zip(rest[:half], rest[half:]):
            if not name or not text:
                continue
            try:
                volume = float(text) * scale
            except ValueError:
                raise ValueError(f"{well}: '{text}' is not a volume for {name}")
            if volume < 0:
                raise ValueError(f"{well}: {name} has a negative volume")
            if volume:
                recipe[name] = recipe.get(name, 0.0) + volume  # twice over sums
        if recipe:
            mixes[well] = recipe

    if not mixes:
        raise ValueError("No mixes found in MIXES_CSV")
    return mixes


def plan():
    """(places, recipes, notes). recipes is {well: {strain: uL, buffer: uL}}.

    A 1000x unit slip cannot pass silently: mL read as uL lands under the
    pipette minimum, uL read as mL blows past FINAL_UL, and both land here.
    """
    places, recipes, notes = read_source(), {}, []
    for well, volumes in read_mixes().items():
        unknown = [n for n in volumes if n not in places]
        total = sum(volumes.values())
        thin = {n: f"{v:.2f}" for n, v in volumes.items() if v < P20_MIN_UL}
        if unknown:
            raise ValueError(f"{well} asks for {unknown}, not in SOURCE_CSV")
        if total > FINAL_UL or thin:
            why = (f"cultures total {total:.0f} uL, over the {FINAL_UL:.0f} uL "
                   "final volume" if total > FINAL_UL else
                   f"under the {P20_MIN_UL} uL pipette minimum: {thin}")
            notes.append(f"SKIPPED {well}: {why} (are the volumes really in "
                         f"{VOLUME_UNITS}?)")
            continue
        buffer = FINAL_UL - total
        if 0 < buffer < P20_MIN_UL:  # worth <0.1% of the well; say so, don't guess
            notes.append(f"{well}: buffer would be {buffer:.2f} uL, under the "
                         f"{P20_MIN_UL} uL minimum; built to {total:.1f} uL")
            buffer = 0.0
        recipes[well] = {**volumes, "buffer": buffer}

    if not recipes:
        raise ValueError("No wells can be built: " + "; ".join(notes))
    return places, recipes, notes


def buffer_total(recipes):
    """uL of buffer drawn, all from BUFFER_TROUGH: 16.5 mL of a 21 mL trough."""
    return sum(r["buffer"] for r in recipes.values())


def demand(recipes):
    """uL drawn from each culture, most used first."""
    used = {}
    for recipe in recipes.values():
        for name, volume in recipe.items():
            if name != "buffer":
                used[name] = used.get(name, 0.0) + volume
    return dict(sorted(used.items(), key=lambda kv: -kv[1]))


def buffer_pipettes(recipes):
    """Which pipettes the buffer needs, each of which gets one tip for the lot."""
    return {route(r["buffer"])[0] for r in recipes.values() if route(r["buffer"])}


def tip_counts(recipes):
    """{pipette: tips}: one per pipette for buffer, one per aliquot, one per mix."""
    aliquots = [route(v)[0] for r in recipes.values()
                for n, v in r.items() if n != "buffer"]
    buffer, mixes = buffer_pipettes(recipes), {"p300": len(recipes)}
    return {name: aliquots.count(name) + (name in buffer) + mixes.get(name, 0)
            for name in ("p20", "p300")}


def depth(well, volume):
    """Liquid depth in mm, straight walls assumed, so a V or U bottom holds a
    small volume higher than this: the figure errs toward too shallow."""
    area = (math.pi * (well.diameter / 2) ** 2 if well.diameter
            else well.length * well.width)
    return volume / area


def check(source, dest, reservoir, places, recipes, counts, racks):
    """Stop before the first move if the labware or the tips fall short.

    The heights and dead volumes above are figures for one trough; testing
    them against the labware actually loaded is what makes them safe to swap.
    """
    bad = []
    for labware, wells, what in ((dest, recipes, "destination"),
                                 (source, set(places.values()), "source"),
                                 (reservoir, [BUFFER_TROUGH], "buffer")):
        gone = sorted(w for w in wells if w not in labware.wells_by_name())
        if gone:
            bad.append(f"{what} {labware.load_name} has no well {', '.join(gone)}")
    if bad:  # anything further would only raise KeyError
        raise ValueError("Deck does not match the plan: " + "; ".join(bad))

    well, trough = dest[next(iter(recipes))], reservoir[BUFFER_TROUGH]
    culture = source[places[next(iter(places))]]
    least, fill = min(r["buffer"] for r in recipes.values()), buffer_total(recipes)
    bad = [problem for ok, problem in (
        (FINAL_UL <= well.max_volume,
         f"{FINAL_UL:.0f} uL does not fit a well of {dest.load_name}"),
        (depth(culture, SOURCE_DEAD_UL) >= SOURCE_H,
         f"SOURCE_DEAD_UL {SOURCE_DEAD_UL:.0f} uL is "
         f"{depth(culture, SOURCE_DEAD_UL):.1f} mm deep, under SOURCE_H {SOURCE_H} mm"),
        (depth(well, least) >= CULTURE_H,
         f"the smallest top-up, {least:.0f} uL, is {depth(well, least):.1f} mm "
         f"deep, under CULTURE_H {CULTURE_H} mm"),
        (fill + TROUGH_DEAD_UL <= trough.max_volume * TROUGH_HEADROOM,
         f"trough {BUFFER_TROUGH} needs {fill + TROUGH_DEAD_UL:.0f} uL, past "
         f"{TROUGH_HEADROOM:.0%} of its {trough.max_volume:.0f} uL"),
        *((need <= len(racks[name]) * 96,
           f"{name} needs {need} tips, racks hold {len(racks[name]) * 96}")
          for name, need in counts.items()),
    ) if not ok]
    if bad:
        raise ValueError("Deck does not match the plan: " + "; ".join(bad))


def summary(places, recipes, notes, counts):
    lines = [f"{len(recipes)} mixes, topped up to {FINAL_UL:.0f} uL. "
             f"Volumes read as {VOLUME_UNITS}."]
    for well, recipe in recipes.items():
        culture = ", ".join(f"{n}={v:.1f}" for n, v in recipe.items() if n != "buffer")
        lines.append(f"{well}  buffer {recipe['buffer']:.0f}  {culture}")
    lines.append(f"buffer trough {BUFFER_TROUGH}: fill "
                 f"{buffer_total(recipes) + TROUGH_DEAD_UL:.0f} uL")
    lines += [f"source {places[n]} ({n}): at least {v + SOURCE_DEAD_UL:.0f} uL"
              for n, v in demand(recipes).items()]
    lines.append(f"tips: {counts['p20']} x 20 uL, {counts['p300']} x 300 uL")
    return lines + notes


def run(protocol: protocol_api.ProtocolContext):
    places, recipes, notes = plan()
    counts = tip_counts(recipes)
    for line in summary(places, recipes, notes, counts):
        protocol.comment(line)

    racks = {name: [protocol.load_labware(rack, slot) for slot in SLOTS[tips]]
             for name, rack, tips in
             (("p300", "opentrons_96_tiprack_300ul", "p300_tips"),
              ("p20", "opentrons_96_tiprack_20ul", "p20_tips"))}
    source = protocol.load_labware(SOURCE_LABWARE, SLOTS["source"])
    dest = protocol.load_labware(DEST_LABWARE, SLOTS["dest"])
    reservoir = protocol.load_labware(RESERVOIR_LABWARE, SLOTS["reservoir"])
    pipettes = {name: protocol.load_instrument(f"{name}_single_gen2", mount,
                                               tip_racks=racks[name])
                for name, mount in (("p300", "left"), ("p20", "right"))}
    check(source, dest, reservoir, places, recipes, counts, racks)

    # Buffer first, one tip per pipette: every destination holds nothing but
    # buffer at this point, so the tip meets only what it already carries.
    for name in buffer_pipettes(recipes):
        tool = pipettes[name]
        tool.pick_up_tip()
        for well, recipe in recipes.items():
            routed = route(recipe["buffer"])  # None when plan() dropped it
            if routed and routed[0] == name:
                for part in routed[1]:
                    tool.aspirate(part, reservoir[BUFFER_TROUGH].bottom(BUFFER_H))
                    tool.dispense(part, dest[well].bottom(DISPENSE_H))
                    tool.blow_out(dest[well].top(TOP_H))
        tool.drop_tip()

    # Then the cultures, a strain at a time so each trough is drawn from while
    # its cells are settled the same way. A fresh tip per aliquot, binned after
    # one destination, keeps the stock troughs clean; see the docstring.
    for name in demand(recipes):
        jobs = [(w, r[name]) for w, r in recipes.items() if name in r]
        protocol.comment(f"{name} from {places[name]} to {len(jobs)} wells")
        for target, volume in jobs:
            pipette, parts = route(volume)
            tool = pipettes[pipette]
            tool.pick_up_tip()
            for part in parts:
                tool.aspirate(part, source[places[name]].bottom(SOURCE_H))
                tool.dispense(part, dest[target].bottom(CULTURE_H))
                tool.blow_out(dest[target].top(TOP_H))
            tool.drop_tip()

    p300 = pipettes["p300"]
    for well in recipes:
        p300.pick_up_tip()
        p300.mix(MIX_REPS, min(MIX_MAX_UL, FINAL_UL / 2), dest[well].bottom(MIX_H))
        p300.blow_out(dest[well].top(TOP_H))
        p300.drop_tip()


if __name__ == "__main__":
    where, built, said = plan()
    print("\n".join(summary(where, built, said, tip_counts(built))))
