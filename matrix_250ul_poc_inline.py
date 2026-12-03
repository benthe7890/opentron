metadata = {"protocolName": "Six-dye POC - water first, by sample"}
requirements = {"robotType": "OT-2", "apiLevel": "2.26"}

FINAL_VOLUME = 250

# Volumes, one entry per tube: the dyes it gets and how much of each. Water is
# NOT listed - the protocol works it out as the remainder to FINAL_VOLUME.
# This POC keeps the table here instead of in a CSV file, because protocol
# analysis cannot always read a file on the robot. The real run goes back to a
# CSV; the rest of the protocol is unchanged and does not care which it is.
VOLUMES = {
    "A1": {"cascade_blue": 34, "bromophenol": 38, "xylene_cyanol": 41, "orange_g": 44},
    "A2": {"fluorescein": 24, "bromophenol": 38, "xylene_cyanol": 41, "orange_g": 44},
    "A3": {"fluorescein": 24, "rhodamine": 30, "xylene_cyanol": 41, "orange_g": 44},
    "A4": {"fluorescein": 24, "rhodamine": 30, "cascade_blue": 34, "orange_g": 44},
    "A5": {"fluorescein": 24, "rhodamine": 30, "cascade_blue": 34, "bromophenol": 38},
    "A6": {"rhodamine": 30, "cascade_blue": 34, "bromophenol": 38, "xylene_cyanol": 41},
}

# Stock, Ritter well, and starting fill (uL). The first stock is the diluent:
# its dose is the remainder to FINAL_VOLUME, and VOLUMES names the others.
# Stocks sit in row D with water in C6 so that no stock well shares a name with
# a destination tube, and "put it in A1" cannot mean two different places.
COMPONENTS = [
    ("water", "C6", 1500),
    ("fluorescein", "D1", 1000),
    ("rhodamine", "D2", 1000),
    ("cascade_blue", "D3", 1000),
    ("bromophenol", "D4", 1000),
    ("xylene_cyanol", "D5", 1000),
    ("orange_g", "D6", 1000),
]
NAMES = [name for name, _, _ in COMPONENTS]
DILUENT = NAMES[0]

# Deck
TIPS = ("opentrons_96_tiprack_300ul", 1)
TUBES = ("opentrons_24_tuberack_eppendorf_1.5ml_safelock_snapcap", 2)
RESERVOIR = ("ritter430010066_24_wellplate_10000ul", 3)
PIPETTE = ("p300_single_gen2", "left")

# Flow rates in uL/s, speeds in mm/s.
DILUENT_ASPIRATE = 40
DILUENT_DISPENSE = 30
DYE_ASPIRATE = 15
DYE_DISPENSE = 10
BLOW_OUT = 10
TRAVEL_SPEED = 60
WITHDRAW_SPEED = 5
TOUCH_SPEED = 10
DWELL_SECONDS = 1

SOURCE_ABOVE_BOTTOM_MM = 1
DISPENSE_ABOVE_BOTTOM_MM = 1
MIX_ABOVE_BOTTOM_MM = 2
EXIT_BELOW_TOP_MM = 2
DYE_MIX_TIMES = 3
DYE_MIX_UL = 100
MIX_TIMES = 3
MIX_UL = 100


def run(protocol):
    tips = protocol.load_labware(*TIPS)
    tubes = protocol.load_labware(*TUBES)
    reservoir = protocol.load_labware(*RESERVOIR)
    p300 = protocol.load_instrument(*PIPETTE, tip_racks=[tips])
    p300.default_speed = TRAVEL_SPEED
    p300.flow_rate.blow_out = BLOW_OUT

    # Take the volumes from the table above and check it as a CSV would be.
    volumes = {}
    for well, dyes in VOLUMES.items():
        for dye, volume in dyes.items():
            if dye in volumes.setdefault(well, {}):
                raise ValueError(f"{well}: the table gives {dye} twice.")
            volumes[well][dye] = round(float(volume), 1)
    protocol.comment(f"volumes: from the table in this file, {len(volumes)} tubes")

    # Two stocks sharing a name or a well leaves every volume right and puts the
    # wrong liquid in the tube, which no volume check can see.
    pairs = [(name, well) for name, well, _ in COMPONENTS]
    if len(set(NAMES)) < len(pairs) or len({well for _, well in pairs}) < len(pairs):
        raise ValueError(f"Each stock needs its own name and its own well: {pairs}")

    # Check each tube and calculate the water before moving any liquid.
    recipes = {}
    for tube_name, dyes in volumes.items():
        unknown = set(dyes) - set(NAMES)
        if unknown:
            raise ValueError(f"{tube_name}: {sorted(unknown)} not a stock in COMPONENTS.")
        if not 0 < FINAL_VOLUME <= tubes[tube_name].max_volume:
            raise ValueError(f"{tube_name}: check the final volume ({FINAL_VOLUME} uL).")
        # Ordered by COMPONENTS, not by the CSV, so the last entry really is the
        # last liquid added and gets the final mix rather than a rinse.
        recipe = {DILUENT: FINAL_VOLUME - sum(dyes.values()),
                  **{name: dyes[name] for name in NAMES[1:] if name in dyes}}
        for name, volume in recipe.items():
            if volume != 0 and not p300.min_volume <= volume <= p300.max_volume:
                raise ValueError(f"{tube_name}, {name}: check the dose ({volume} uL).")
        recipes[tube_name] = {name: v for name, v in recipe.items() if v > 0}
    if MIX_TIMES and not p300.min_volume <= MIX_UL <= min(FINAL_VOLUME, p300.max_volume):
        raise ValueError("Check the final mixing volume.")
    if DYE_MIX_TIMES and not p300.min_volume <= DYE_MIX_UL <= p300.max_volume:
        raise ValueError("Check the dye stock mixing volume.")

    for name, source_well, fill in COMPONENTS:
        stock = reservoir[source_well]
        doses = [recipe[name] for recipe in recipes.values() if name in recipe]
        needed = sum(doses)
        if name != DILUENT and doses and DYE_MIX_TIMES:
            needed = max(needed, sum(doses[:-1]) + DYE_MIX_UL)
        if not needed <= fill <= stock.max_volume:
            raise ValueError(f"{source_well}, {name}: check the source fill ({fill} uL).")

    # Finish one tube before starting the next. Use a fresh tip for every addition.
    for tube_name, recipe in recipes.items():
        for name, source_well, _ in COMPONENTS:
            if name not in recipe:
                continue
            p300.pick_up_tip()
            volume = recipe[name]
            stock = reservoir[source_well]
            tube = tubes[tube_name]
            is_dye = name != DILUENT
            p300.flow_rate.aspirate = DYE_ASPIRATE if is_dye else DILUENT_ASPIRATE
            p300.flow_rate.dispense = DYE_DISPENSE if is_dye else DILUENT_DISPENSE

            # Mix dye in its own well, draw one dose, then withdraw before travelling.
            if is_dye and DYE_MIX_TIMES:
                p300.mix(DYE_MIX_TIMES, DYE_MIX_UL, stock.bottom(SOURCE_ABOVE_BOTTOM_MM))
            p300.aspirate(volume, stock.bottom(SOURCE_ABOVE_BOTTOM_MM))
            protocol.delay(seconds=DWELL_SECONDS)
            p300.move_to(stock.top(-EXIT_BELOW_TOP_MM), force_direct=True, speed=WITHDRAW_SPEED)
            p300.touch_tip(stock, v_offset=-EXIT_BELOW_TOP_MM, speed=TOUCH_SPEED)

            # Dispense near the bottom. Keep the air blowout above the liquid.
            p300.dispense(volume, tube.bottom(DISPENSE_ABOVE_BOTTOM_MM), push_out=0)
            protocol.delay(seconds=DWELL_SECONDS)
            if name == next(reversed(recipe)) and MIX_TIMES:
                p300.mix(MIX_TIMES, MIX_UL, tube.bottom(MIX_ABOVE_BOTTOM_MM))
            elif is_dye:
                # Rinse this dye tip once in the same tube before discarding it.
                rinse_ul = min(volume, recipe.get(DILUENT, 0))
                if rinse_ul >= p300.min_volume:
                    p300.mix(1, rinse_ul, tube.bottom(MIX_ABOVE_BOTTOM_MM))

            exit_position = tube.top(-EXIT_BELOW_TOP_MM)
            p300.move_to(exit_position, force_direct=True, speed=WITHDRAW_SPEED)
            p300.blow_out(exit_position)
            p300.touch_tip(tube, v_offset=-EXIT_BELOW_TOP_MM, speed=TOUCH_SPEED)
            protocol.delay(seconds=DWELL_SECONDS)
            p300.drop_tip()
