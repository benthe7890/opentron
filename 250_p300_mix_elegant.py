metadata = {"protocolName": "Mixing array - 250 uL P300 test"}
requirements = {"robotType": "OT-2", "apiLevel": "2.26"}

FINAL_VOLUME = 250  # buffer fills each well to this volume

# Tubes to fill, and the volume in uL each one gets, in the same order
WELLS = ["A1", "A2", "A3", "A4", "A5", "A6"]
DYE1 = [30, 40, 50, 60, 70, 80]
DYE2 = [70, 60, 50, 40, 30, 20]

# Reservoir well holding each component
SOURCES = {
    "A1": DYE1,
    "A2": DYE2,
}
BUFFER_SOURCE = "A3"

SOURCE_MIX = (3, 200)  # (times, uL) in the reservoir before each component aspiration
WELL_MIX = (3, 100)    # (times, uL) in each well at the end
DISPOSAL_VOLUME = 20   # extra uL per aspiration, blown back into the source

# Tip heights in mm
RESERVOIR_HEIGHT = 2  # above the reservoir floor, for aspirating and source mixing
DISPENSE_DEPTH = 2    # below the well rim, for dispensing and blow-out
WELL_MIX_HEIGHT = 2   # above the well floor, for the final mix

BUFFER = [FINAL_VOLUME - sum(v) for v in zip(*SOURCES.values(), strict=True)]

def run(protocol):
    tips = protocol.load_labware("opentrons_96_tiprack_300ul", 1)
    plate = protocol.load_labware("e14151500starlab_24_tuberack_1500ul", 2)
    reservoir = protocol.load_labware("4ti0131_12_reservoir_21000ul", 3)
    p300 = protocol.load_instrument("p300_single_gen2", "right", tip_racks=[tips])

    wells = [plate[w] for w in WELLS]

    def add(source, volumes, **kwargs):
        pairs = [(v, w.top(-DISPENSE_DEPTH)) for v, w in zip(volumes, wells) if v > 0]
        vols, dests = zip(*pairs)
        p300.distribute(list(vols), reservoir[source].bottom(RESERVOIR_HEIGHT), list(dests),
                        disposal_volume=DISPOSAL_VOLUME, blow_out=True,
                        blowout_location="source well", **kwargs)

    for source, volumes in SOURCES.items():
        add(source, volumes, mix_before=SOURCE_MIX)
    add(BUFFER_SOURCE, BUFFER)

    for w in wells:
        p300.pick_up_tip()
        p300.mix(*WELL_MIX, w.bottom(WELL_MIX_HEIGHT))
        p300.blow_out(w.top(-DISPENSE_DEPTH))
        p300.drop_tip()