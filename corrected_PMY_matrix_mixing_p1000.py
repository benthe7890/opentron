"""Mixing array: a P300 adds both dyes and a P1000 adds buffer to wells A1-A6.

To change the run, edit the VOLUMES table (and the deck section if the
equipment changes).

Simulate: opentrons_simulate -L labware matrix_mixing_p1000.py

The -L directory must hold the two 4titude JSON definitions. If it does not,
loading fails and the run stops, which is deliberate: the geometry below is
specific to these plates and nothing else should be substituted for them.
Checked against the real definitions: plate wells 36.1 mm deep, u-bottom;
reservoir channels 39.2 mm deep, v-bottom.
Order of addition is deliberate: dyes first, buffer last, so the buffer
washes any dye left on the well wall down into the mix.
"""

import math

metadata = {"protocolName": "Mixing array"}
requirements = {"robotType": "OT-2", "apiLevel": "2.20"}


# ==================== EDIT HERE ====================

# Volumes in uL. One line per destination well.
VOLUMES = {
    #      dye1  dye2  buffer
    "A1": [  30,   70,  1400],
    "A2": [  40,   60,  1400],
    "A3": [  50,   50,  1400],
    "A4": [  60,   40,  1400],
    "A5": [  70,   30,  1400],
    "A6": [  80,   20,  1400],
}

# Where each component sits in the reservoir, in the same order as the table.
# "large" picks the P1000 instead of the P300; "mix_source" stirs the stock
# before each load (for dyes that settle).
# "flow_rate" is uL/s for that component only; leave it out for water-like
# liquids. Around 50 suits glycerol and other viscous stocks; around 100 suits
# ethanol, where "mix_source": True also pre-wets the tip and steadies it.
COMPONENTS = [
    ("dye1", "A1", {"mix_source": True}),
    ("dye2", "A2", {"mix_source": True}),
    ("buffer", "A3", {"large": True}),
]

# Deck
PLATE = ("4ti0136_96_wellplate_2200ul", 2)       # destination plate, slot 2
RESERVOIR = ("4ti0131_12_reservoir_21000ul", 3)  # stocks, slot 3
TIPS = ("opentrons_96_tiprack_300ul", 1)          # 300 uL tips, slot 1
TIPS_1000 = ("opentrons_96_tiprack_1000ul", 4)    # 1000 uL tips, slot 4
PIPETTE = ("p300_single_gen2", "left")
PIPETTE_1000 = ("p1000_single_gen2", "right")

DYE_MIX_TIMES = 3   # mix the stock in its source before each load
FINAL_VOLUME = 1500  # uL every well must add up to; None to allow any total
FINAL_TOLERANCE = 1  # uL of slack, for rounding in the spreadsheet
MIX_TIMES = 3       # mix each finished well; 0 to skip
MIX_VOLUME = 800    # uL per mix stroke with the P1000 (capped at 60% of the well's contents)
MIX_FLOW_RATE = None  # uL/s while mixing a finished well; None keeps the default
AIR_GAP = 20        # uL of air held below the liquid while the tip travels
SOURCE_HEIGHT = 1   # mm above the bottom of the v-shaped reservoir channel
SOURCE_DELAY = 1    # s to wait in the source after aspirating, so the tip stops dripping
RESERVOIR_DEAD_VOLUME = 1000  # uL left in each trough channel that cannot be reached

# ===================================================


def split_volume(volume, pipette, air_gap):
    """Break a volume into equal portions the pipette can actually hold."""
    capacity = pipette.max_volume - air_gap
    portions = max(1, math.ceil(volume / capacity))
    portion = round(volume / portions, 1)
    if portion < pipette.min_volume:
        raise ValueError(
            f"{volume} uL cannot be split for the {pipette.name}: "
            f"{portion} uL per portion is below its {pipette.min_volume} uL minimum."
        )
    return [portion] * (portions - 1) + [round(volume - portion * (portions - 1), 1)]


def mix_heights(well, total, volume):
    """Two depths that both stay under the surface for the whole mix stroke.

    The level drops while the stroke is drawn, so the upper pass is set from
    the level that REMAINS, not from the full one. Heights are linear in
    volume, which under-reads a u-bottom well near the base, so the real
    surface is never lower than this estimate.
    """
    lowered = liquid_height(well, max(0.0, total - volume))
    high = max(3.0, round(lowered - 2.0, 1))
    return (2.0, high)


def mix_volume_for(total, pipette):
    """Mix stroke: big enough to turn the well over, within the pipette's range."""
    return round(min(MIX_VOLUME, 0.6 * total, pipette.max_volume), 1)


def liquid_height(well, volume):
    """Rough height of a given volume in a well, for straight-sided wells."""
    return well.depth * min(volume / well.max_volume, 1.0)


def set_flow_rate(pipette, rate, defaults):
    """Use one component's flow rate, or put the pipette's own back."""
    for action in ("aspirate", "dispense", "blow_out"):
        setattr(pipette.flow_rate, action, defaults[pipette][action] if rate is None else rate)


def trash_target(protocol):
    """The trash, as either labware or a trash bin, depending on the API level."""
    trash = protocol.fixed_trash
    try:
        return trash["A1"]
    except TypeError:
        return trash


def dispense_batch(protocol, pipette, source, batch, trash, mix_source=False):
    """One aspirate, then dispense to each destination with an air gap in transit."""
    load = sum(volume for name, destination, volume in batch)
    if mix_source and DYE_MIX_TIMES:
        pipette.mix(DYE_MIX_TIMES, min(load, pipette.max_volume - AIR_GAP), source)
    pipette.aspirate(load, source)
    if SOURCE_DELAY:
        protocol.delay(seconds=SOURCE_DELAY)  # let the tip drain before it travels
    pipette.air_gap(AIR_GAP)
    for name, destination, volume in batch:
        # The air gap sits below the liquid, so it goes out first. The run log
        # therefore shows volume + air gap; this comment states the liquid alone.
        protocol.comment(f"    -> {name}: {volume} uL")
        pipette.dispense(volume + AIR_GAP, destination)
        if pipette.current_volume > 0:
            pipette.air_gap(AIR_GAP)  # protect the move to the next well
    # Residual and the last air gap go to the trash, never into a well.
    pipette.blow_out(trash)


def run(protocol):
    # No fallback labware: a missing 4titude definition must stop the run.
    plate = protocol.load_labware(*PLATE)
    reservoir = protocol.load_labware(*RESERVOIR)
    tips = protocol.load_labware(*TIPS)
    tips_1000 = protocol.load_labware(*TIPS_1000)
    p300 = protocol.load_instrument(*PIPETTE, tip_racks=[tips])
    p1000 = protocol.load_instrument(*PIPETTE_1000, tip_racks=[tips_1000])
    trash = trash_target(protocol)
    # Remember each pipette's own rates, so a per-component rate can be undone.
    default_rates = {
        p: {a: getattr(p.flow_rate, a) for a in ("aspirate", "dispense", "blow_out")}
        for p in (p300, p1000)
    }

    def pipette_for(options):
        return p1000 if options.get("large") else p300

    # --- Checks before any tip is picked up -------------------------------
    # The component table first: two stocks sharing a channel would pass every
    # volume check, because the volumes stay right while the identities do not.
    seen_names, seen_wells = {}, {}
    for name, source_well, _ in COMPONENTS:
        if name in seen_names:
            raise ValueError(f"{name} is listed twice in COMPONENTS.")
        if source_well in seen_wells:
            raise ValueError(
                f"{name} and {seen_wells[source_well]} are both assigned to "
                f"reservoir {source_well}. Give every stock its own channel."
            )
        if source_well not in reservoir.wells_by_name():
            raise ValueError(
                f"{name}: {source_well} is not a channel on "
                f"{reservoir.load_name}."
            )
        seen_names[name] = source_well
        seen_wells[source_well] = name

    for well, volumes in VOLUMES.items():
        if len(volumes) != len(COMPONENTS):
            raise ValueError(f"{well}: expected one volume per component.")
        if well not in plate.wells_by_name():
            raise ValueError(f"{well}: not a well on {plate.load_name}.")
        for (name, _, options), volume in zip(COMPONENTS, volumes):
            pipette = pipette_for(options)
            if volume < 0:
                raise ValueError(f"{well}, {name}: negative volume ({volume} uL).")
            if volume != 0 and volume < pipette.min_volume:
                raise ValueError(
                    f"{well}, {name}: {volume} uL is below the "
                    f"{pipette.name} minimum of {pipette.min_volume} uL."
                )
            if volume != 0:
                split_volume(volume, pipette, AIR_GAP)  # raises if it cannot be split
        total = sum(volumes)
        if FINAL_VOLUME is not None and abs(total - FINAL_VOLUME) > FINAL_TOLERANCE:
            raise ValueError(
                f"{well}: the volumes add up to {total} uL, not the "
                f"{FINAL_VOLUME} uL final volume ({total - FINAL_VOLUME:+} uL out). "
                "Correct the row, or set FINAL_VOLUME = None to allow any total."
            )
        if total > plate[well].max_volume:
            raise ValueError(
                f"{well}: total {total} uL exceeds the well's "
                f"{plate[well].max_volume} uL."
            )
        if MIX_TIMES and mix_volume_for(total, p1000) < p1000.min_volume:
            raise ValueError(
                f"{well}: total {total} uL is too small to mix with the "
                f"{p1000.name}; lower MIX_VOLUME or set MIX_TIMES = 0."
            )

    # Print the plan so the operator can check what goes where before the run.
    # Getting the combination right matters more than a percent of volume.
    protocol.comment(
        "=== plan: volume in uL per destination well"
        + (f", final volume {FINAL_VOLUME} uL ===" if FINAL_VOLUME else " ===")
    )
    protocol.comment("well   " + "".join(f"{name:>10}" for name, _, _ in COMPONENTS) + f"{'total':>10}")
    for well, volumes in VOLUMES.items():
        protocol.comment(
            f"{well:<7}" + "".join(f"{volume:>10}" for volume in volumes)
            + f"{sum(volumes):>10}"
        )

    # Total each component, so an underfilled trough is caught before the run.
    for i, (name, source_well, _) in enumerate(COMPONENTS):
        needed = sum(volumes[i] for volumes in VOLUMES.values())
        if needed == 0:
            continue
        required = needed + RESERVOIR_DEAD_VOLUME
        capacity = reservoir[source_well].max_volume
        protocol.comment(
            f"{name}: fill reservoir {source_well} with at least {required} uL "
            f"({needed} uL used + {RESERVOIR_DEAD_VOLUME} uL dead volume)."
        )
        if required > capacity:
            raise ValueError(
                f"{name}: needs {required} uL but reservoir {source_well} "
                f"holds only {capacity} uL."
            )
        liquid = protocol.define_liquid(name, f"{name} stock", None)
        reservoir[source_well].load_liquid(liquid, required)

    # --- Each component: one tip, into every well -------------------------
    for i, (name, source_well, options) in enumerate(COMPONENTS):
        if not any(volumes[i] > 0 for volumes in VOLUMES.values()):
            continue
        protocol.comment(f"--- {name} from reservoir {source_well} ---")
        pipette = pipette_for(options)
        set_flow_rate(pipette, options.get("flow_rate"), default_rates)
        source = reservoir[source_well].bottom(SOURCE_HEIGHT)

        # Collect every dose in well order first, splitting oversized ones,
        # so the run log reads A1, A2, A3... with nothing interleaved.
        doses = []
        for well, volumes in VOLUMES.items():
            if volumes[i] <= 0:
                continue
            destination = plate[well].top(-2)  # stays clear of the liquid
            for portion in split_volume(volumes[i], pipette, AIR_GAP):
                doses.append((well, destination, portion))

        # Group consecutive doses into one tip load where they fit.
        capacity = pipette.max_volume - AIR_GAP
        batches = []
        batch = []
        batch_volume = 0.0
        for well, destination, volume in doses:
            if batch and batch_volume + volume > capacity:
                batches.append(batch)
                batch = []
                batch_volume = 0.0
            batch.append((well, destination, volume))
            batch_volume += volume
        if batch:
            batches.append(batch)

        pipette.pick_up_tip()
        for batch in batches:
            dispense_batch(
                protocol, pipette, source, batch, trash,
                mix_source=options.get("mix_source", False),
            )
        pipette.drop_tip()
        set_flow_rate(pipette, None, default_rates)

    # --- Mix each finished well with the P1000 ----------------------------
    if MIX_TIMES:
        set_flow_rate(p1000, MIX_FLOW_RATE, default_rates)
        for well, volumes in VOLUMES.items():
            total = sum(volumes)
            volume = mix_volume_for(total, p1000)
            surface = liquid_height(plate[well], total)
            heights = mix_heights(plate[well], total, volume)
            protocol.comment(
                f"--- mixing {well}: {total} uL, liquid about "
                f"{round(surface, 1)} mm deep, strokes at "
                f"{heights[0]} and {heights[1]} mm ---"
            )
            p1000.pick_up_tip()
            # Low pass moves the dense bottom layer, high pass turns the column
            # over. Both stay submerged even at the bottom of the stroke.
            for height in heights:
                p1000.mix(MIX_TIMES, volume, plate[well].bottom(height))
            p1000.blow_out(plate[well].top(-2))
            # Only on the plate: the reservoir definition sets touchTipDisabled.
            p1000.touch_tip(plate[well])
            p1000.drop_tip()
