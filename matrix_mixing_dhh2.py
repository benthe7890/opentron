"""Water-and-dye matrix for one OT-2 single-channel pipette.

Paste tabs or commas into MATRIX; volumes are per destination well.
Requires the matching custom plate and reservoir JSON definitions.
"""

import math
import re

metadata = {"protocolName": "Water-and-dye mixing matrix"}
requirements = {"robotType": "OT-2", "apiLevel": "2.26"}

# Matrix: first column = destination; remaining columns = component volumes.
UNITS = "uL"  # "uL" or "mL"
MATRIX = """
well,dye1,dye2,buffer
A1,100,600,800
A2,200,500,800
A3,300,400,800
A4,400,300,800
A5,500,200,800
A6,600,100,800
"""
ORDER = None  # None = header order; otherwise list every component once.

# Equipment: (load name, deck slot); pipette: (model, mount).
PLATE = ("4ti0136_96_wellplate_2200ul", 2)
RESERVOIR = ("4ti0131_12_reservoir_21000ul", 3)
TIP_RACK = ("opentrons_96_tiprack_300ul", 1)
PIPETTE = ("p300_single_gen2", "left")
SOURCES = {"dye1": "A1", "dye2": "A2", "buffer": "A3"}

# Handling: final mixing always uses a fresh tip for each well.
NEW_TIP_PER_WELL = False  # False = one transfer tip per component.
SOURCE_DEAD_UL = 500.0
SOURCE_ABOVE_BOTTOM_MM = 1.0
DISPENSE_ABOVE_BOTTOM_MM = 2.0  # Also used for mixing.
TOP_OFFSET_MM = -2.0  # 2 mm below the rim, for reused-tip dispensing and blowout.
MIX_REPS = 3  # 0 skips final mixing.


def run(protocol):
    components, mixtures = read_matrix()
    plate = protocol.load_labware(*PLATE)
    reservoir = protocol.load_labware(*RESERVOIR)
    tips = protocol.load_labware(*TIP_RACK)
    pipette = protocol.load_instrument(*PIPETTE, tip_racks=[tips])

    transfers, mixes, fills = prepare(components, mixtures, plate, reservoir, pipette)
    tips_needed = len(mixes)
    for source, destinations in transfers:
        tips_needed += len(destinations) if NEW_TIP_PER_WELL else 1
    if tips_needed > len(tips.wells()):
        raise ValueError(f"Need {tips_needed} tips; rack has {len(tips.wells())}")

    for component, fill_ul in fills.items():
        protocol.comment(f"Fill {component} ({SOURCES[component]}): at least {fill_ul:g} uL")
    protocol.comment(f"Tips: {tips_needed}")

    add_components(pipette, transfers)
    for well, volume_ul in mixes:
        pipette.pick_up_tip()
        pipette.mix(MIX_REPS, volume_ul, well.bottom(DISPENSE_ABOVE_BOTTOM_MM))
        pipette.blow_out(well.top(TOP_OFFSET_MM))
        pipette.drop_tip()


def read_matrix():
    if UNITS not in ("uL", "mL"):
        raise ValueError('UNITS must be "uL" or "mL"')
    scale = 1000.0 if UNITS == "mL" else 1.0
    rows = [re.split(r"[\t,]", line) for line in MATRIX.splitlines() if line.strip()]
    if len(rows) < 2:
        raise ValueError("MATRIX needs a header and at least one destination row")
    components = [cell.strip() for cell in rows[0][1:]]
    if not components or any(not name for name in components):
        raise ValueError("Every component column needs a name")
    if len(set(components)) != len(components):
        raise ValueError("Component names must be unique")
    if ORDER is not None:
        if len(ORDER) != len(components) or set(ORDER) != set(components):
            raise ValueError("ORDER must list every component exactly once")

    mixtures = {}
    for row in rows[1:]:
        well = row[0].strip().upper()
        if not well or well in mixtures:
            raise ValueError(f"Blank or repeated destination: {well!r}")
        if len(row) != len(components) + 1:
            raise ValueError(f"{well}: expected {len(components)} volume cells")
        mixture = {}
        for component, cell in zip(components, row[1:]):
            try:
                volume_ul = float(cell) * scale if cell.strip() else 0.0
            except ValueError:
                raise ValueError(f"{well} {component}: volume must be a number") from None
            if not math.isfinite(volume_ul) or volume_ul < 0:
                raise ValueError(f"{well} {component}: volume must be finite and non-negative")
            mixture[component] = volume_ul
        mixtures[well] = mixture
    return components, mixtures


def prepare(components, mixtures, plate, reservoir, pipette):
    """Check the whole run and split large transfers before picking up any tips."""
    if not isinstance(MIX_REPS, int) or MIX_REPS < 0:
        raise ValueError("MIX_REPS must be a non-negative integer")
    if not math.isfinite(SOURCE_DEAD_UL) or SOURCE_DEAD_UL < 0:
        raise ValueError("SOURCE_DEAD_UL must be finite and non-negative")
    minimum_ul = pipette.min_volume
    maximum_ul = min(pipette.max_volume, pipette.tip_racks[0].wells()[0].max_volume)
    mixes = []
    for well, mixture in mixtures.items():
        if well not in plate.wells_by_name():
            raise ValueError(f"Plate has no well {well}")
        total_ul = sum(mixture.values())
        if total_ul > plate[well].max_volume:
            raise ValueError(f"{well}: {total_ul:g} uL exceeds well capacity")
        mix_ul = min(maximum_ul, total_ul / 2)
        if MIX_REPS and mix_ul >= minimum_ul:
            mixes.append((plate[well], mix_ul))

    fills = {}
    source_wells = []
    for component in components:
        source = SOURCES.get(component)
        if source not in reservoir.wells_by_name():
            raise ValueError(f"{component}: missing or unknown reservoir source")
        if source in source_wells:
            raise ValueError(f"{source}: give each component a separate source well")
        source_wells.append(source)
        fills[component] = sum(m[component] for m in mixtures.values()) + SOURCE_DEAD_UL
        if fills[component] > reservoir[source].max_volume:
            raise ValueError(f"{component}: required fill exceeds source capacity")

    transfers = []
    for component in components if ORDER is None else ORDER:
        destinations = []
        for well, mixture in mixtures.items():
            volume_ul = mixture[component]
            if volume_ul == 0:
                continue
            strokes = max(1, math.ceil(volume_ul / maximum_ul - 1e-9))
            part_ul = volume_ul / strokes
            if part_ul < minimum_ul - 1e-9:
                raise ValueError(f"{well} {component}: {volume_ul:g} uL is below pipette range")
            destinations.append((plate[well], strokes, part_ul))
        if destinations:
            transfers.append((reservoir[SOURCES[component]], destinations))
    return transfers, mixes, fills


def add_components(pipette, transfers):
    for source, destinations in transfers:
        if not NEW_TIP_PER_WELL:
            pipette.pick_up_tip()
        for well, strokes, part_ul in destinations:
            if NEW_TIP_PER_WELL:
                pipette.pick_up_tip()
                dispense_at = well.bottom(DISPENSE_ABOVE_BOTTOM_MM)
            else:
                dispense_at = well.top(TOP_OFFSET_MM)
            for stroke in range(strokes):
                pipette.aspirate(part_ul, source.bottom(SOURCE_ABOVE_BOTTOM_MM))
                pipette.dispense(part_ul, dispense_at)
                pipette.blow_out(well.top(TOP_OFFSET_MM))
            if NEW_TIP_PER_WELL:
                pipette.drop_tip()
        if not NEW_TIP_PER_WELL:
            pipette.drop_tip()
