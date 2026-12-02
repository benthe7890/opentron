"""Mixing array: one P300 adds both dyes and buffer to wells A1-A6.

Edit the dye volumes in VOLUMES. Buffer brings each well to 250 uL.

Simulate: opentrons_simulate -L . matrix_mixing_250ul_p300.py
"""

metadata = {"protocolName": "Mixing array - 250 uL P300 test"}
requirements = {"robotType": "OT-2", "apiLevel": "2.26"}


# ==================== EDIT HERE ====================

# Volumes in uL. One line per destination well.
FINAL_VOLUME = 250
VOLUMES = {
    #      dye1  dye2
    "A1": [  30,   70],
    "A2": [  40,   60],
    "A3": [  50,   50],
    "A4": [  60,   40],
    "A5": [  70,   30],
    "A6": [  80,   20],
}

# Where each component sits in the reservoir, in the same order as the table.
COMPONENTS = [
    ("dye1", "A1"),
    ("dye2", "A2"),
    ("buffer", "A3"),
]

# Deck
PLATE = ("4ti0136_96_wellplate_2200ul", 2)       # destination plate, slot 2
RESERVOIR = ("4ti0131_12_reservoir_21000ul", 3)  # stocks, slot 3
TIPS = ("opentrons_96_tiprack_300ul", 1)          # 300 uL tips, slot 1
PIPETTE = ("p300_single_gen2", "left")

DYE_MIX_TIMES = 3  # mix the dye in its source before each load
MIX_TIMES = 3  # mix each well at the end; 0 to skip
MIX_VOLUME = 100  # uL per stroke in the finished 250 uL well

# ===================================================


def dispense_batch(pipette, source, batch, source_mix_times=0):
    # Mix in the source first, then aspirate the volume for this batch.
    load = sum(volume for destination, volume in batch)
    if source_mix_times:
        pipette.mix(source_mix_times, load, source)
    pipette.aspirate(load, source)
    for destination, volume in batch:
        pipette.dispense(volume, destination)
    pipette.blow_out(batch[-1][0])


def run(protocol):
    plate = protocol.load_labware(*PLATE)
    reservoir = protocol.load_labware(*RESERVOIR)
    tips = protocol.load_labware(*TIPS)
    p300 = protocol.load_instrument(*PIPETTE, tip_racks=[tips])

    # Calculate buffer and check every well before picking up a tip.
    recipes = {}
    for well, dyes in VOLUMES.items():
        if len(dyes) != 2:
            raise ValueError(f"{well}: expected dye1 and dye2 volumes.")
        buffer = FINAL_VOLUME - sum(dyes)
        if buffer < 0:
            raise ValueError(f"{well}: dye volumes exceed {FINAL_VOLUME} uL.")
        if not 0 < FINAL_VOLUME <= plate[well].max_volume:
            raise ValueError(f"{well}: check the final volume ({FINAL_VOLUME} uL).")
        volumes = [dyes[0], dyes[1], buffer]
        for (name, _), volume in zip(COMPONENTS, volumes):
            if volume != 0 and not p300.min_volume <= volume <= p300.max_volume:
                raise ValueError(f"{well}, {name}: check the P300 volume ({volume} uL).")
        recipes[well] = volumes
    if MIX_TIMES and not p300.min_volume <= MIX_VOLUME <= min(FINAL_VOLUME, p300.max_volume):
        raise ValueError(f"Check the final mixing volume ({MIX_VOLUME} uL).")

    # Each component: one tip, into every well. Refill from the same source.
    for i, (name, source_well) in enumerate(COMPONENTS):
        if not any(volumes[i] > 0 for volumes in recipes.values()):
            continue
        protocol.comment(f"--- {name} from reservoir {source_well} ---")
        source = reservoir[source_well].bottom(1)
        source_mix_times = DYE_MIX_TIMES if name in ("dye1", "dye2") else 0
        p300.pick_up_tip()

        # Group as many consecutive doses as will fit in one tip.
        batch = []
        batch_volume = 0
        for well, volumes in recipes.items():
            volume = volumes[i]
            if volume == 0:
                continue
            if batch_volume + volume > p300.max_volume:
                dispense_batch(p300, source, batch, source_mix_times)
                batch = []
                batch_volume = 0
            batch.append((plate[well].top(-2), volume))
            batch_volume += volume
        if batch:
            dispense_batch(p300, source, batch, source_mix_times)
        p300.drop_tip()

    # Mix each well with a fresh tip.
    if MIX_TIMES:
        for well in recipes:
            p300.pick_up_tip()
            p300.mix(MIX_TIMES, MIX_VOLUME, plate[well].bottom(1))
            p300.blow_out(plate[well].top(-2))
            p300.drop_tip()
