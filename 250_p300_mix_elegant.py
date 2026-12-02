metadata = {"protocolName": "Mixing array - 250 uL P300 test"}
requirements = {"robotType": "OT-2", "apiLevel": "2.26"}

# Volumes in uL, one value per well
WELLS = ["A1", "A2", "A3", "A4", "A5", "A6"]
DYE1 = [30, 40, 50, 60, 70, 80]
DYE2 = [70, 60, 50, 40, 30, 20]
FINAL_VOLUME = 250  # buffer fills each well to this volume

# Mixing: (times, uL per stroke)
DYE_MIX = (3, 200)    # in the reservoir, before each dye aspiration
WELL_MIX = (3, 100)   # in each well at the end

DISPOSAL_VOLUME = 20  # extra uL per aspiration, blown back into the source

# Tip heights in mm
RESERVOIR_HEIGHT = 2  # above the reservoir floor, for aspirating and dye mixing
DISPENSE_DEPTH = 2    # below the well rim, for dispensing and blow-out
WELL_MIX_HEIGHT = 1   # above the well floor, for the final mix

BUFFER = [FINAL_VOLUME - a - b for a, b in zip(DYE1, DYE2)]


def run(protocol):
    tips = protocol.load_labware("opentrons_96_tiprack_300ul", 1)
    plate = protocol.load_labware("4ti0136_96_wellplate_2200ul", 2)
    reservoir = protocol.load_labware("4ti0131_12_reservoir_21000ul", 3)
    p300 = protocol.load_instrument("p300_single_gen2", "left", tip_racks=[tips])

    source = lambda w: reservoir[w].bottom(RESERVOIR_HEIGHT)
    dests = [plate[w].top(-DISPENSE_DEPTH) for w in WELLS]
    settings = dict(disposal_volume=DISPOSAL_VOLUME, blow_out=True, blowout_location="source well")

    p300.distribute(DYE1, source("A1"), dests, mix_before=DYE_MIX, **settings)
    p300.distribute(DYE2, source("A2"), dests, mix_before=DYE_MIX, **settings)
    p300.distribute(BUFFER, source("A3"), dests, **settings)

    for w in WELLS:
        p300.pick_up_tip()
        p300.mix(*WELL_MIX, plate[w].bottom(WELL_MIX_HEIGHT))
        p300.blow_out(plate[w].top(-DISPENSE_DEPTH))
        p300.drop_tip()