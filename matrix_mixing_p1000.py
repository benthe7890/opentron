"""Mixing array: a P300 adds both dyes and a P1000 adds buffer to wells A1-A6.

To change the run, edit the VOLUMES table (and the deck section if the
equipment changes).

Simulate: opentrons_simulate -L . matrix_mixing_p1000.py
"""

metadata = {"protocolName": "Mixing array"}
requirements = {"robotType": "OT-2", "apiLevel": "2.26"}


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
COMPONENTS = [
    ("dye1", "A1"),
    ("dye2", "A2"),
    ("buffer", "A3"),
]

# Deck
PLATE = ("4ti0136_96_wellplate_2200ul", 2)       # destination plate, slot 2
RESERVOIR = ("4ti0131_12_reservoir_21000ul", 3)  # stocks, slot 3
TIPS = ("opentrons_96_tiprack_300ul", 1)          # 300 uL tips, slot 1
TIPS_1000 = ("opentrons_96_tiprack_1000ul", 4)    # 1000 uL tips, slot 4
PIPETTE = ("p300_single_gen2", "left")
PIPETTE_1000 = ("p1000_single_gen2", "right")

DYE_MIX_TIMES = 3  # mix the dye in its source before each load
MIX_TIMES = 3  # mix each well at the end; 0 to skip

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
    tips_1000 = protocol.load_labware(*TIPS_1000)
    p300 = protocol.load_instrument(*PIPETTE, tip_racks=[tips])
    p1000 = protocol.load_instrument(*PIPETTE_1000, tip_racks=[tips_1000])

    # Check the table before picking up a tip.
    for well, volumes in VOLUMES.items():
        if len(volumes) != len(COMPONENTS):
            raise ValueError(f"{well}: expected one volume per component.")
        for (name, _), volume in zip(COMPONENTS, volumes):
            pipette = p1000 if name == "buffer" else p300
            if volume != 0 and not pipette.min_volume <= volume <= plate[well].max_volume:
                raise ValueError(f"{well}, {name}: check the volume ({volume} uL).")
        if sum(volumes) > plate[well].max_volume or (MIX_TIMES and sum(volumes) < 300):
            raise ValueError(f"{well}: check the total volume ({sum(volumes)} uL).")

    # Each component: one tip, into every well. Refill from the same source.
    for i, (name, source_well) in enumerate(COMPONENTS):
        if not any(volumes[i] > 0 for volumes in VOLUMES.values()):
            continue
        protocol.comment(f"--- {name} from reservoir {source_well} ---")
        pipette = p1000 if name == "buffer" else p300
        source_mix_times = DYE_MIX_TIMES if name in ("dye1", "dye2") else 0
        source = reservoir[source_well].bottom(1)
        pipette.pick_up_tip()
        doses = []
        for well, volumes in VOLUMES.items():
            volume = volumes[i]
            destination = plate[well].top(-2)
            # For large doses, leave a remainder within the pipette's range.
            while volume > pipette.max_volume:
                portion = min(pipette.max_volume, volume - pipette.min_volume)
                dispense_batch(pipette, source, [(destination, portion)], source_mix_times)
                volume -= portion
            if volume > 0:
                doses.append((destination, volume))

        # Group as many consecutive doses as will fit in one tip.
        batch = []
        batch_volume = 0
        for destination, volume in doses:
            if batch_volume + volume > pipette.max_volume:
                dispense_batch(pipette, source, batch, source_mix_times)
                batch = []
                batch_volume = 0
            batch.append((destination, volume))
            batch_volume += volume
        if batch:
            dispense_batch(pipette, source, batch, source_mix_times)
        pipette.drop_tip()

    # Mix each well with a fresh tip.
    if MIX_TIMES:
        for well in VOLUMES:
            p300.pick_up_tip()
            p300.mix(MIX_TIMES, 300, plate[well].bottom(2))
            p300.blow_out(plate[well].top(-2))
            p300.drop_tip()
