import csv
import io

metadata = {"protocolName": "Combination POC - water first, then one stock at a time"}
requirements = {"robotType": "OT-2", "apiLevel": "2.26"}


# ---- What to make -----------------------------------------------------------

# One row per tube: its final volume, then the uL of each stock. Water is not
# listed; every tube is topped up with water to its final volume.
# Same layout as combination_volumes.csv. To read that file instead, change
# io.StringIO(RECIPES) in read_recipes() to open(<path>, newline="").
RECIPES = """
well,final,var1,var2,var3
A1,400,50,60,40
A2,400,20,60,30
A3,400,30,60,20
A4,400,60,60,30
A5,400,40,40,20
A6,400,60,40,40
"""

# Each stock, its well, and how much it starts with (uL).
# Water comes first and goes in first; it sits in B4 of the Falcon rack and is
# moved by the P1000. The dyes sit in the reservoir and are moved by the P300.
# The other names must match the columns above.
STOCKS = [
    ("water", "B4", 5000),
    ("var1", "A1", 5000),
    ("var2", "B1", 5000),
    ("var3", "C1", 5000),
]
WATER = STOCKS[0][0]
STOCK_WELL = {name: well for name, well, _ in STOCKS}


# ---- Deck -------------------------------------------------------------------

TIPS = ("opentrons_96_tiprack_300ul", 1)
TUBES = ("opentrons_24_tuberack_eppendorf_1.5ml_safelock_snapcap", 3)
RESERVOIR = ("ritter430010066_24_wellplate_10000ul", 2)
PIPETTE = ("p300_single_gen2", "right")

# Water: P1000 on the left, drawing from B4 (a 50 mL tube) of the Falcon rack.
WATER_TIPS = ("opentrons_96_tiprack_1000ul", 4)
WATER_RACK = ("opentrons_10_tuberack_falcon_4x50ml_6x15ml_conical", 5)  # water in B4, NOT the slot-2 reservoir
WATER_PIPETTE = ("p1000_single_gen2", "left")


# ---- How to move ------------------------------------------------------------

# Flow rates in uL/s
WATER_ASPIRATE, WATER_DISPENSE = 40, 30
DYE_ASPIRATE, DYE_DISPENSE = 15, 10
BLOW_OUT = 20

# Speeds in mm/s
TRAVEL_SPEED = 400
WITHDRAW_SPEED = 10
TOUCH_SPEED = 100

# Heights in mm
DRAW_HEIGHT = 2      # above the reservoir floor
DISPENSE_HEIGHT = 2  # above the tube floor
EXIT_DEPTH = 2       # below the rim, for touch tip and blow-out

PAUSE_SECONDS = 1
# Times and uL: stir a stock ONCE, the first time the pipette touches it. That
# is enough now that a stock's draws all happen in one block. Set the times to
# 0 for a liquid that cannot settle; raise the volume for bacteria.
STOCK_MIX = (3, 100)
# The tubes are not mixed by the robot at all: capping and inverting them by
# hand mixes better and keeps the tip out of the mixture.


# ---- Protocol ---------------------------------------------------------------

def run(protocol):
    tubes = protocol.load_labware(*TUBES)
    reservoir = protocol.load_labware(*RESERVOIR)
    water_rack = protocol.load_labware(*WATER_RACK)
    p300 = protocol.load_instrument(*PIPETTE, tip_racks=[protocol.load_labware(*TIPS)])
    p1000 = protocol.load_instrument(*WATER_PIPETTE,
                                     tip_racks=[protocol.load_labware(*WATER_TIPS)])
    for pip in (p300, p1000):
        pip.default_speed = TRAVEL_SPEED
        pip.flow_rate.blow_out = BLOW_OUT

    # Water comes from the Falcon rack with the P1000; every dye from the
    # reservoir with the P300.
    source = {name: (water_rack if name == WATER else reservoir)[well]
              for name, well, _ in STOCKS}
    pipette_for = {name: p1000 if name == WATER else p300 for name, _, _ in STOCKS}

    # Check everything before any liquid moves.
    recipes = read_recipes(tubes, pipette_for)
    check_stocks_are_enough(recipes, source)
    protocol.comment(f"Making {len(recipes)} tubes: {', '.join(recipes)}")
    stirred = set()

    def pause():
        protocol.delay(seconds=PAUSE_SECONDS)

    def set_pace_for(liquid):
        is_water = liquid == WATER
        pipette = pipette_for[liquid]
        pipette.flow_rate.aspirate = WATER_ASPIRATE if is_water else DYE_ASPIRATE
        pipette.flow_rate.dispense = WATER_DISPENSE if is_water else DYE_DISPENSE

    def transfer(liquid, volume, tube):
        """Draw from the liquid's stock and drop it in the tube; tip stays on."""
        pipette, stock = pipette_for[liquid], source[liquid]
        if liquid != WATER and STOCK_MIX[0] and liquid not in stirred:
            pipette.mix(*STOCK_MIX, stock.bottom(DRAW_HEIGHT))
            stirred.add(liquid)
        pipette.aspirate(volume, stock.bottom(DRAW_HEIGHT))
        pause()
        pipette.move_to(stock.top(-EXIT_DEPTH), force_direct=True, speed=WITHDRAW_SPEED)
        pipette.touch_tip(stock, v_offset=-EXIT_DEPTH, speed=TOUCH_SPEED)

        pipette.dispense(volume, tube.bottom(DISPENSE_HEIGHT), push_out=0)
        pause()
        exit_point = tube.top(-EXIT_DEPTH)
        pipette.move_to(exit_point, force_direct=True, speed=WITHDRAW_SPEED)
        pipette.blow_out(exit_point)  # above the liquid, so no bubbles
        pipette.touch_tip(tube, v_offset=-EXIT_DEPTH, speed=TOUCH_SPEED)
        pause()

    # Water first, with the P1000 and one tip for every tube. The tubes are
    # still empty, so the tip never touches dye and is safe to reuse.
    p1000.pick_up_tip()
    set_pace_for(WATER)
    for tube_name, recipe in recipes.items():
        if WATER in recipe:
            transfer(WATER, recipe[WATER], tubes[tube_name])
    p1000.drop_tip()

    # Then ONE STOCK AT A TIME: each stock goes to all of its tubes in a single
    # block, with a fresh tip for every tube. A tip that has been in a tube
    # never goes back to a stock, and because a stock's draws now happen one
    # after another, stirring it once at the start of its block is enough.
    for liquid in (name for name, _, _ in STOCKS if name != WATER):
        for tube_name, recipe in recipes.items():
            if liquid not in recipe:
                continue
            p300.pick_up_tip()
            set_pace_for(liquid)
            transfer(liquid, recipe[liquid], tubes[tube_name])
            p300.drop_tip()

    protocol.comment("Done. The tubes are NOT mixed. Cap each one and invert it "
                     "5-6 times before using or reading it.")


# ---- Recipes and checks -----------------------------------------------------

def read_recipes(tubes, pipette_for):
    """Turn the table into {tube: {liquid: uL}}, water first, in STOCKS order."""
    rows = csv.DictReader(io.StringIO(RECIPES.strip()))
    check_columns_are_stocks(rows.fieldnames)
    check_stocks_are_distinct()

    recipes = {}
    for row in rows:
        tube = row.pop("well").strip()
        final = float(row.pop("final"))
        dyes = {name: round(float(uL or 0), 1) for name, uL in row.items()}

        if tube in recipes:
            raise ValueError(f"{tube} is in the table twice.")
        if not 0 < final <= tubes[tube].max_volume:
            raise ValueError(f"{tube}: a final volume of {final} uL does not fit the tube.")
        if sum(dyes.values()) > final:
            raise ValueError(f"{tube}: the dyes add up to more than {final} uL.")

        recipe = {WATER: round(final - sum(dyes.values()), 1), **dyes}
        recipes[tube] = {name: recipe[name] for name, _, _ in STOCKS if recipe.get(name, 0) > 0}

        for liquid, volume in recipes[tube].items():
            pipette = pipette_for[liquid]
            if not pipette.min_volume <= volume <= pipette.max_volume:
                raise ValueError(f"{tube}: the {pipette.name} cannot move {volume} uL of {liquid} "
                                 f"(it takes {pipette.min_volume}-{pipette.max_volume} uL).")

    return recipes


def check_columns_are_stocks(columns):
    unknown = set(columns) - {"well", "final"} - set(STOCK_WELL)
    if unknown:
        raise ValueError(f"The table has columns that are not stocks: {sorted(unknown)}")


def check_stocks_are_distinct():
    # Two stocks with the same name or well would put the wrong liquid in a
    # tube while every volume still looks right. Water has a rack of its own.
    names = [name for name, _, _ in STOCKS]
    wells = [well for name, well, _ in STOCKS if name != WATER]
    if len(set(names)) < len(names) or len(set(wells)) < len(wells):
        raise ValueError(f"Each stock needs its own name and its own well: {STOCKS}")


def check_stocks_are_enough(recipes, source):
    for name, well, fill in STOCKS:
        doses = [recipe[name] for recipe in recipes.values() if name in recipe]
        needed = sum(doses)
        if name != WATER and doses and STOCK_MIX[0]:
            # The stir happens on the first draw, at full fill, so the well only
            # has to be deep enough to take one stroke.
            needed = max(needed, STOCK_MIX[1])
        if not needed <= fill <= source[name].max_volume:
            raise ValueError(f"{name} in {well}: needs {needed} uL but starts with {fill} uL.")