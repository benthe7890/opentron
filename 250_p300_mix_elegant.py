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

BUFFER = [FINAL_VOLUME - a - b for a, b in zip(DYE1, DYE2)]


def run(protocol):
    tips = protocol.load_labware("opentrons_96_tiprack_300ul", 1)
    plate = protocol.load_labware("4ti0136_96_wellplate_2200ul", 2)
    reservoir = protocol.load_labware("4ti0131_12_reservoir_21000ul", 3)
    p300 = protocol.load_instrument("p300_single_gen2", "left", tip_racks=[tips])

    dests = [plate[w].top(-2) for w in WELLS]
    settings = dict(disposal_volume=DISPOSAL_VOLUME, blow_out=True, blowout_location="source well")

    p300.distribute(DYE1, reservoir["A1"].bottom(1), dests, mix_before=DYE_MIX, **settings)
    p300.distribute(DYE2, reservoir["A2"].bottom(1), dests, mix_before=DYE_MIX, **settings)
    p300.distribute(BUFFER, reservoir["A3"].bottom(1), dests, **settings)

    for w in WELLS:
        p300.pick_up_tip()
        p300.mix(*WELL_MIX, plate[w].bottom(1))
        p300.blow_out(plate[w].top(-2))
        p300.drop_tip()