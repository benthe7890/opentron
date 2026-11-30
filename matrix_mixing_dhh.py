"""Water-and-dye mixing matrix for the OT-2.

Paste tab- or comma-separated volumes into MATRIX. The first column names
destination wells; the header names components. Blank or zero cells are skipped.
Custom labware JSONs are required for simulation and robot setup.
"""

import math
import re

metadata = {"protocolName": "Mixing array"}
requirements = {"robotType": "OT-2", "apiLevel": "2.26"}

# Matrix volumes
UNITS = "uL"  # "uL" or "mL"
MATRIX = """
	dye1	dye2	buffer
a1	100	600	800
a2	200	500	800
a3	300	400	800
a4	400	300	800
a5	500	200	800
a6	600	100	800
"""

# Deck and sources
LABWARE = {  # name: (load name, deck slot)
    "plate": ("4ti0136_96_wellplate_2200ul", 2),
    "stocks": ("4ti0131_12_reservoir_21000ul", 3),
}
DESTINATION = "plate"
SOURCES = {  # component: (labware name, well)
    "dye1": ("stocks", "A1"),
    "dye2": ("stocks", "A2"),
    "buffer": ("stocks", "A3"),
}
PIPETTES = [  # (instrument, mount, tip rack, tip rack slots)
    ("p300_single_gen2", "left", "opentrons_96_tiprack_300ul", [1]),
]

# Liquid handling
ORDER = None  # None = column order; otherwise list every component once.
NEW_TIP_PER_WELL = False  # False = reuse one tip per component and pipette.
SOURCE_DEAD_UL = 500.0
SOURCE_ABOVE_BOTTOM_MM = 1.0
DISPENSE_ABOVE_BOTTOM_MM = 2.0  # Also used for mixing.
TOP_OFFSET_MM = -2.0  # Below the rim; used for reused-tip dispensing and blowout.
MIX_REPS = 3  # 0 skips final mixing.


def run(protocol):
    components, mixtures = read_matrix()
    labware, pipettes, volume_limits = load_equipment(protocol)
    destination = labware[DESTINATION]
    mixing_pipette = max(volume_limits, key=lambda name: volume_limits[name][1])

    transfers = plan_transfers(components, mixtures, volume_limits)
    source_volumes, tip_counts = check_plan(
        components, mixtures, transfers, labware, pipettes, mixing_pipette
    )

    for component in components:
        source_well = SOURCES[component][1]
        fill_ul = source_volumes[component] + SOURCE_DEAD_UL
        protocol.comment(f"Fill {component} ({source_well}): at least {fill_ul:g} uL")
    protocol.comment(f"Tips: {tip_counts}")

    add_components(transfers, labware, pipettes, destination)
    if MIX_REPS:
        mix_wells(mixtures, destination, pipettes[mixing_pipette], volume_limits[mixing_pipette])


def read_matrix():
    """Read volumes in uL, rejecting ambiguous rows before loading the deck."""
    if UNITS not in ("uL", "mL"):
        raise ValueError('UNITS must be "uL" or "mL"')
    scale = 1000.0 if UNITS == "mL" else 1.0
    rows = []
    for line in MATRIX.splitlines():
        if line.strip():
            rows.append(re.split(r"[\t,]", line))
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
        if not well:
            raise ValueError("Every destination row needs a well name")
        if well in mixtures:
            raise ValueError(f"Well {well} is listed twice")
        if len(row) != len(components) + 1:
            raise ValueError(f"{well}: expected {len(components)} volume cells, got {len(row) - 1}")

        mixture = {}
        for component, cell in zip(components, row[1:]):
            if not cell.strip():
                continue
            try:
                volume_ul = float(cell) * scale
            except ValueError:
                raise ValueError(f"{well} {component}: volume must be a number") from None
            if not math.isfinite(volume_ul) or volume_ul < 0:
                raise ValueError(f"{well} {component}: volume must be finite and non-negative")
            if volume_ul:
                mixture[component] = volume_ul
        mixtures[well] = mixture
    return components, mixtures


def load_equipment(protocol):
    labware = {}
    for name, (load_name, slot) in LABWARE.items():
        labware[name] = protocol.load_labware(load_name, slot)

    pipettes = {}
    volume_limits = {}
    for instrument, mount, rack_name, slots in PIPETTES:
        racks = [protocol.load_labware(rack_name, slot) for slot in slots]
        pipette = protocol.load_instrument(instrument, mount, tip_racks=racks)
        pipettes[instrument] = pipette
        tip_capacity_ul = racks[0].wells()[0].max_volume
        volume_limits[instrument] = (
            pipette.min_volume, min(pipette.max_volume, tip_capacity_ul)
        )
    return labware, pipettes, volume_limits


def choose_transfer(volume_ul, volume_limits):
    """Use the fewest equal strokes, choosing the smaller capacity on a tie."""
    options = []
    for instrument, (minimum_ul, maximum_ul) in volume_limits.items():
        # Tolerance keeps exact capacity multiples from gaining an extra stroke.
        strokes = math.ceil(volume_ul / maximum_ul - 1e-9)
        if strokes > 0 and volume_ul / strokes >= minimum_ul - 1e-9:
            options.append((strokes, maximum_ul, instrument))
    if not options:
        raise ValueError(f"{volume_ul:g} uL is outside every pipette")
    strokes, _, instrument = min(options)
    return instrument, [volume_ul / strokes] * strokes


def plan_transfers(components, mixtures, volume_limits):
    """Group transfers by component and pipette, preserving destination order."""
    transfers = []
    component_order = components if ORDER is None else ORDER
    for component in component_order:
        if component not in SOURCES:
            raise ValueError(f"No source well for {component}")
        by_pipette = {}
        for well, mixture in mixtures.items():
            if component not in mixture:
                continue
            try:
                instrument, parts = choose_transfer(mixture[component], volume_limits)
            except ValueError as error:
                raise ValueError(f"{well} {component}: {error}") from None
            by_pipette.setdefault(instrument, []).append((well, parts))
        for instrument, destinations in by_pipette.items():
            transfers.append((component, instrument, destinations))
    return transfers


def check_plan(components, mixtures, transfers, labware, pipettes, mixing_pipette):
    """Check capacities and tip supply before picking up the first tip."""
    destination = labware[DESTINATION]
    errors = []
    for well, mixture in mixtures.items():
        if well not in destination.wells_by_name():
            errors.append(f"{destination.load_name} has no well {well}")
        elif sum(mixture.values()) > destination[well].max_volume:
            errors.append(f"{well} totals {sum(mixture.values()):g} uL, over the well")

    source_volumes = {}
    for component in components:
        used_ul = sum(mixture.get(component, 0) for mixture in mixtures.values())
        source_volumes[component] = used_ul
        labware_name, well = SOURCES[component]
        fill_ul = used_ul + SOURCE_DEAD_UL
        if fill_ul > labware[labware_name][well].max_volume:
            errors.append(f"{component} needs {fill_ul:g} uL in {well}, too much")

    tip_counts = dict.fromkeys(pipettes, 0)
    for _, instrument, destinations in transfers:
        tip_counts[instrument] += len(destinations) if NEW_TIP_PER_WELL else 1
    if MIX_REPS:
        tip_counts[mixing_pipette] += len(mixtures)
    for instrument, count in tip_counts.items():
        available = 96 * len(pipettes[instrument].tip_racks)
        if count > available:
            errors.append(f"{instrument} needs {count} tips, has {available}")
    if errors:
        raise ValueError("; ".join(errors))
    return source_volumes, tip_counts


def add_components(transfers, labware, pipettes, destination):
    for component, instrument, destinations in transfers:
        pipette = pipettes[instrument]
        labware_name, source_well = SOURCES[component]
        source = labware[labware_name][source_well]
        if not NEW_TIP_PER_WELL:
            pipette.pick_up_tip()
        for well, parts in destinations:
            target = destination[well]
            if NEW_TIP_PER_WELL:
                pipette.pick_up_tip()
                dispense_at = target.bottom(DISPENSE_ABOVE_BOTTOM_MM)
            else:
                dispense_at = target.top(TOP_OFFSET_MM)
            for part_ul in parts:
                pipette.aspirate(part_ul, source.bottom(SOURCE_ABOVE_BOTTOM_MM))
                pipette.dispense(part_ul, dispense_at)
                pipette.blow_out(target.top(TOP_OFFSET_MM))
            if NEW_TIP_PER_WELL:
                pipette.drop_tip()
        if not NEW_TIP_PER_WELL:
            pipette.drop_tip()


def mix_wells(mixtures, destination, pipette, volume_limits):
    minimum_ul, maximum_ul = volume_limits
    for well, mixture in mixtures.items():
        mix_ul = min(maximum_ul, sum(mixture.values()) / 2)
        if mix_ul >= minimum_ul:
            pipette.pick_up_tip()
            pipette.mix(MIX_REPS, mix_ul, destination[well].bottom(DISPENSE_ABOVE_BOTTOM_MM))
            pipette.blow_out(destination[well].top(TOP_OFFSET_MM))
            pipette.drop_tip()
