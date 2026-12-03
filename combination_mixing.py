import csv
import io

metadata = {"protocolName": "Combination POC - water first, by sample"}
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
A5,400,40,40,10
A6,400,60,40,40
"""

# Each stock, its reservoir well, and how much it starts with (uL).
# Water comes first and goes in first. The other names must match the columns
# above. Stocks sit in row D and water in C6, so no stock well shares a name
# with a tube.
STOCKS = [
    ("water", "C6", 5000),
    ("var1", "D1", 5000),
    ("var2", "D2", 5000),
    ("var3", "D3", 5000),
]
WATER = STOCKS[0][0]
STOCK_WELL = {name: well for name, well, _ in STOCKS}


# ---- Deck -------------------------------------------------------------------

TIPS = ("opentrons_96_tiprack_300ul", 1)
TUBES = ("opentrons_24_tuberack_eppendorf_1.5ml_safelock_snapcap", 2)
RESERVOIR = ("ritter430010066_24_wellplate_10000ul", 3)
PIPETTE = ("p300_single_gen2", "right")


# ---- How to move ------------------------------------------------------------

# Flow rates in uL/s
WATER_ASPIRATE, WATER_DISPENSE = 40, 30
DYE_ASPIRATE, DYE_DISPENSE = 15, 10
BLOW_OUT = 20

# Speeds in mm/s
TRAVEL_SPEED = 600
WITHDRAW_SPEED = 30
TOUCH_SPEED = 150

# Heights in mm
DRAW_HEIGHT = 2      # above the reservoir floor
DISPENSE_HEIGHT = 2  # above the tube floor
MIX_HEIGHT = 2       # above the tube floor
EXIT_DEPTH = 2       # below the rim, for touch tip and blow-out

PAUSE_SECONDS = 1
STOCK_MIX = (3, 100)  # times, uL: stir a dye stock before each draw
TUBE_MIX = (3, 100)   # times, uL: mix each tube after its last liquid


# ---- Protocol ---------------------------------------------------------------

def run(protocol):
    tips = protocol.load_labware(*TIPS)
    tubes = protocol.load_labware(*TUBES)
    reservoir = protocol.load_labware(*RESERVOIR)
    pipette = protocol.load_instrument(*PIPETTE, tip_racks=[tips])
    pipette.default_speed = TRAVEL_SPEED
    pipette.flow_rate.blow_out = BLOW_OUT

    # Check everything before any liquid moves.
    recipes = read_recipes(tubes, pipette)
    check_stocks_are_enough(recipes, reservoir)
    protocol.comment(f"Making {len(recipes)} tubes: {', '.join(recipes)}")

    def pause():
        protocol.delay(seconds=PAUSE_SECONDS)

    def set_pace_for(liquid):
        is_water = liquid == WATER
        pipette.flow_rate.aspirate = WATER_ASPIRATE if is_water else DYE_ASPIRATE
        pipette.flow_rate.dispense = WATER_DISPENSE if is_water else DYE_DISPENSE

    def draw(liquid, volume):
        stock = reservoir[STOCK_WELL[liquid]]
        if liquid != WATER:
            pipette.mix(*STOCK_MIX, stock.bottom(DRAW_HEIGHT))
        pipette.aspirate(volume, stock.bottom(DRAW_HEIGHT))
        pause()
        leave(stock)

    def leave(well):
        pipette.move_to(well.top(-EXIT_DEPTH), force_direct=True, speed=WITHDRAW_SPEED)
        pipette.touch_tip(well, v_offset=-EXIT_DEPTH, speed=TOUCH_SPEED)

    def leave_tube(tube):
        exit_point = tube.top(-EXIT_DEPTH)
        pipette.move_to(exit_point, force_direct=True, speed=WITHDRAW_SPEED)
        pipette.blow_out(exit_point)  # above the liquid, so no bubbles
        pipette.touch_tip(tube, v_offset=-EXIT_DEPTH, speed=TOUCH_SPEED)
        pause()

    # Water first, one tip for every tube. The tubes are still empty, so the
    # tip never touches dye and is safe to reuse.
    pipette.pick_up_tip()
    set_pace_for(WATER)
    for tube_name, recipe in recipes.items():
        if WATER in recipe:
            tube = tubes[tube_name]
            draw(WATER, recipe[WATER])
            pipette.dispense(recipe[WATER], tube.bottom(DISPENSE_HEIGHT), push_out=0)
            pause()
            leave_tube(tube)
    pipette.drop_tip()

    # Then the dyes, a fresh tip for each, finishing one tube before the next.
    for tube_name, recipe in recipes.items():
        tube = tubes[tube_name]
        dyes = {liquid: uL for liquid, uL in recipe.items() if liquid != WATER}

        for liquid, volume in dyes.items():
            pipette.pick_up_tip()
            set_pace_for(liquid)
            draw(liquid, volume)

            pipette.dispense(volume, tube.bottom(DISPENSE_HEIGHT), push_out=0)
            pause()
            if liquid == list(dyes)[-1]:
                pipette.mix(*TUBE_MIX, tube.bottom(MIX_HEIGHT))
            else:
                rinse_tip(pipette, tube, min(volume, recipe.get(WATER, 0)))

            leave_tube(tube)
            pipette.drop_tip()


# ---- Recipes and checks -----------------------------------------------------

def read_recipes(tubes, pipette):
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
            if not pipette.min_volume <= volume <= pipette.max_volume:
                raise ValueError(f"{tube}: the pipette cannot move {volume} uL of {liquid} "
                                 f"(it takes {pipette.min_volume}-{pipette.max_volume} uL).")
        if not pipette.min_volume <= TUBE_MIX[1] <= final:
            raise ValueError(f"{tube}: cannot mix {TUBE_MIX[1]} uL in {final} uL.")

    return recipes


def check_columns_are_stocks(columns):
    unknown = set(columns) - {"well", "final"} - set(STOCK_WELL)
    if unknown:
        raise ValueError(f"The table has columns that are not stocks: {sorted(unknown)}")


def check_stocks_are_distinct():
    # Two stocks with the same name or well would put the wrong liquid in a
    # tube while every volume still looks right.
    names = [name for name, _, _ in STOCKS]
    wells = [well for _, well, _ in STOCKS]
    if len(set(names)) < len(names) or len(set(wells)) < len(wells):
        raise ValueError(f"Each stock needs its own name and its own well: {STOCKS}")


def check_stocks_are_enough(recipes, reservoir):
    for name, well, fill in STOCKS:
        doses = [recipe[name] for recipe in recipes.values() if name in recipe]
        needed = sum(doses)
        if name != WATER and doses:
            # The last draw also needs enough left to stir the stock first.
            needed = max(needed, sum(doses[:-1]) + STOCK_MIX[1])
        if not needed <= fill <= reservoir[well].max_volume:
            raise ValueError(f"{name} in {well}: needs {needed} uL but starts with {fill} uL.")


def rinse_tip(pipette, tube, volume):
    """Wash the dye off the tip once in the tube's own liquid, if there is enough."""
    if volume >= pipette.min_volume:
        pipette.mix(1, volume, tube.bottom(MIX_HEIGHT))
