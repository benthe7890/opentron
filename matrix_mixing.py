"""Mixing array: one P300 puts each component into wells A1-A6.

To change the run, edit the VOLUMES table (and the deck section if the
equipment changes). Nothing else needs touching.

Simulate: opentrons_simulate -L . matrix_mixing.py
"""

metadata = {"protocolName": "Mixing array"}
requirements = {"robotType": "OT-2", "apiLevel": "2.26"}


# ==================== EDIT HERE ====================

# Volumes in uL. One line per destination well.
VOLUMES = {
    #        dye1  dye2  buffer
    "A1": [100, 600, 800],
    "A2": [200, 500, 800],
    "A3": [300, 400, 800],
    "A4": [400, 300, 800],
    "A5": [500, 200, 800],
    "A6": [600, 100, 800],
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

MIX_TIMES = 3  # mix each well at the end; 0 to skip

# ===================================================


def run(protocol):
    plate = protocol.load_labware(*PLATE)
    reservoir = protocol.load_labware(*RESERVOIR)
    tips = protocol.load_labware(*TIPS)
    p300 = protocol.load_instrument(*PIPETTE, tip_racks=[tips])

    # Each component: one tip, into every well, dispensed from just above
    # the liquid so the tip stays clean. Over 300 uL goes in several trips.
    for i, (name, source_well) in enumerate(COMPONENTS):
        protocol.comment(f"--- {name} from reservoir {source_well} ---")
        p300.pick_up_tip()
        for well, volumes in VOLUMES.items():
            if volumes[i] > 0:
                p300.transfer(volumes[i], reservoir[source_well].bottom(1),
                              plate[well].top(-2), new_tip="never", blow_out=True,
                              blowout_location="destination well")
        p300.drop_tip()

    # Mix each well with a fresh tip.
    if MIX_TIMES:
        for well in VOLUMES:
            p300.pick_up_tip()
            p300.mix(MIX_TIMES, 300, plate[well].bottom(2))
            p300.blow_out(plate[well].top(-2))
            p300.drop_tip()
