import csv
import os
import time

metadata = {"protocolName": "Mixing array - volumes from CSV"}
requirements = {"robotType": "OT-2", "apiLevel": "2.26"}

# Volumes come from a CSV, one row per tube:
#   well,volume
#   A1,30
CSV_PATHS = (
    "/Users/benflowers/Downloads/dye_volumes.csv",  # laptop simulation
)

# Reservoir well every tube draws from, and its starting fill (uL).
SOURCE_WELL = "A1"
SOURCE_FILL = 1200

# Deck
TIPS = ("opentrons_96_tiprack_300ul", 1)
TUBES = ("opentrons_24_tuberack_eppendorf_1.5ml_safelock_snapcap", 2)
RESERVOIR = ("ritter430010066_24_wellplate_10000ul", 3)
PIPETTE = ("p300_single_gen2", "left")

# Flow rates in uL/s, speeds in mm/s.
ASPIRATE = 15
DISPENSE = 10
BLOW_OUT = 10
TRAVEL_SPEED = 60
WITHDRAW_SPEED = 5
TOUCH_SPEED = 10
DWELL_SECONDS = 1

SOURCE_ABOVE_BOTTOM_MM = 1
DISPENSE_ABOVE_BOTTOM_MM = 1
EXIT_BELOW_TOP_MM = 2
SOURCE_MIX_TIMES = 3
SOURCE_MIX_UL = 100


def run(protocol):
    tips = protocol.load_labware(*TIPS)
    tubes = protocol.load_labware(*TUBES)
    reservoir = protocol.load_labware(*RESERVOIR)
    p300 = protocol.load_instrument(*PIPETTE, tip_racks=[tips])
    p300.default_speed = TRAVEL_SPEED
    p300.flow_rate.aspirate = ASPIRATE
    p300.flow_rate.dispense = DISPENSE
    p300.flow_rate.blow_out = BLOW_OUT

    # Read the volumes. The log names the file and its date, because the robot
    # cannot tell a current CSV from one that was left there last week.
    path = next((p for p in CSV_PATHS if os.path.exists(p)), None)
    if path is None:
        raise ValueError("No volumes CSV. Looked in: " + ", ".join(CSV_PATHS))
    volumes = {}
    with open(path, newline="") as f:
        for row in csv.DictReader(f):
            well = row["well"].strip()
            if well in volumes:
                raise ValueError(f"{well}: the CSV gives this tube twice.")
            volumes[well] = round(float(row["volume"]), 1)
    protocol.comment(f"volumes: {path}, dated "
                     f"{time.strftime('%Y-%m-%d %H:%M', time.localtime(os.path.getmtime(path)))}"
                     f", {len(volumes)} tubes")

    # Check every volume and the source fill before moving any liquid.
    for well, volume in volumes.items():
        if not volume <= tubes[well].max_volume:
            raise ValueError(f"{well}: {volume} uL does not fit in the tube.")
        if volume != 0 and not p300.min_volume <= volume <= p300.max_volume:
            raise ValueError(f"{well}: check the volume ({volume} uL).")
    doses = [v for v in volumes.values() if v > 0]
    stock = reservoir[SOURCE_WELL]
    needed = sum(doses)
    if doses and SOURCE_MIX_TIMES:
        needed = max(needed, sum(doses[:-1]) + SOURCE_MIX_UL)
    if not needed <= SOURCE_FILL <= stock.max_volume:
        raise ValueError(f"{SOURCE_WELL}: check the source fill ({SOURCE_FILL} uL).")
    if SOURCE_MIX_TIMES and not p300.min_volume <= SOURCE_MIX_UL <= p300.max_volume:
        raise ValueError("Check the source mixing volume.")

    # Fresh tip for every tube.
    for well, volume in volumes.items():
        if volume <= 0:
            continue
        tube = tubes[well]
        p300.pick_up_tip()

        # Mix the source, draw one dose, then withdraw before travelling.
        if SOURCE_MIX_TIMES:
            p300.mix(SOURCE_MIX_TIMES, SOURCE_MIX_UL, stock.bottom(SOURCE_ABOVE_BOTTOM_MM))
        p300.aspirate(volume, stock.bottom(SOURCE_ABOVE_BOTTOM_MM))
        protocol.delay(seconds=DWELL_SECONDS)
        p300.move_to(stock.top(-EXIT_BELOW_TOP_MM), force_direct=True, speed=WITHDRAW_SPEED)
        p300.touch_tip(stock, v_offset=-EXIT_BELOW_TOP_MM, speed=TOUCH_SPEED)

        # Dispense near the bottom. Keep the air blowout above the liquid.
        p300.dispense(volume, tube.bottom(DISPENSE_ABOVE_BOTTOM_MM), push_out=0)
        protocol.delay(seconds=DWELL_SECONDS)
        exit_position = tube.top(-EXIT_BELOW_TOP_MM)
        p300.move_to(exit_position, force_direct=True, speed=WITHDRAW_SPEED)
        p300.blow_out(exit_position)
        p300.touch_tip(tube, v_offset=-EXIT_BELOW_TOP_MM, speed=TOUCH_SPEED)
        protocol.delay(seconds=DWELL_SECONDS)
        p300.drop_tip()
