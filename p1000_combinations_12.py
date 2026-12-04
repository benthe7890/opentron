import csv
import io
import math

metadata = {
    "protocolName": "Combination test - 12 tubes from a 3x3 source matrix",
    "description": "Fills tubes A1-C4 to 500 uL: 4 pure rhodamine+fluorescein "
                   "mixes of 20-200 uL each (at most 400 uL), topped with water. "
                   "Takes about 35 minutes (48 P300 tips, 1 P1000 tip). Expected "
                   "485/520 and 570/633 readings are in expected_output_12.csv.",
}
requirements = {"robotType": "OT-2", "apiLevel": "2.26"}


# ---- What to make -----------------------------------------------------------

# The source matrix, A1-C3 of the reservoir. Each well holds only its pure
# mix, rhodamine + fluorescein stock in the ratio of its label (no water):
# make it up with the two stock columns, which add up to fill.
SOURCES = """
well,rhodamine,fluorescein,fill,rhodamine_stock_uL,fluorescein_stock_uL
A1,50,50,560,280,280
A2,50,100,470,160,310
A3,50,150,400,100,300
B1,100,50,440,290,150
B2,100,100,420,210,210
B3,100,150,230,90,140
C1,150,50,320,240,80
C2,150,100,550,330,220
C3,150,150,780,390,390
"""

# One row per output tube, A1-C4 of the tube rack: its final volume, then the
# uL from each source (named rhodamine+fluorescein). Water tops it up.
RECIPES = """
well,final,50+50,50+100,50+150,100+50,100+100,100+150,150+50,150+100,150+150
A1,500,20,50,80,0,0,0,0,0,170
A2,500,20,0,0,0,20,0,50,0,120
A3,500,90,0,0,90,0,90,0,0,130
A4,500,20,0,0,80,90,0,0,180,0
B1,500,0,0,0,40,100,0,0,190,70
B2,500,160,20,0,0,0,0,90,0,100
B3,500,0,130,0,0,70,0,110,0,40
B4,500,0,0,20,0,120,0,0,140,110
C1,500,140,0,20,90,0,0,20,0,0
C2,500,80,110,60,0,0,30,0,0,0
C3,500,0,60,190,0,0,0,30,0,20
C4,500,0,70,0,110,0,80,0,20,0
"""

# Water is in B4 of the Falcon rack and goes in first, by P1000.
WATER = ("B4", 40000)


def read_sources(text):
    """Each source well holds rhodamine + fluorescein, already mixed, and is
    named by its volumes, e.g. "50+100". The code below calls them dyes."""
    sources = {}
    for row in csv.DictReader(io.StringIO(text.strip())):
        name = f"{row['rhodamine'].strip()}+{row['fluorescein'].strip()}"
        if name in sources:
            raise ValueError(f"Two source wells are both {name}.")
        sources[name] = (row["well"].strip(), float(row["fill"]))
    return sources


DYES = read_sources(SOURCES)


def describe(tube, recipe):
    """e.g. 'A1: 40 B1, 100 C2, ... + 640 water -> 256.0 rhodamine, 104.0 fluorescein (uL)'."""
    sources = {name: uL for name, uL in recipe.items() if name != "water"}
    rhodamine = fluorescein = 0
    for name, uL in sources.items():
        r, f = map(float, name.split("+"))
        rhodamine += uL * r / (r + f)
        fluorescein += uL * f / (r + f)
    used = ", ".join(f"{uL:g} {DYES[name][0]}" for name, uL in sources.items())
    return (f"{tube}: {used} + {recipe.get('water', 0):g} water "
            f"-> {rhodamine:.1f} rhodamine, {fluorescein:.1f} fluorescein (uL)")


# ---- Deck -------------------------------------------------------------------

TUBES = ("opentrons_24_tuberack_eppendorf_1.5ml_safelock_snapcap", 2)
# The reservoir sits in slot 3 because the left-mount P1000 cannot reach the
# far-right column of slot 3: touch tip in tube A6 there hit the +X hard limit.
RESERVOIR = ("ritter430010066_24_wellplate_10000ul", 3)
WATER_RACK = ("opentrons_10_tuberack_falcon_4x50ml_6x15ml_conical", 5)
TIPS = ("opentrons_96_tiprack_300ul", 1)
WATER_TIPS = ("opentrons_96_tiprack_1000ul", 4)
PIPETTE = ("p300_single_gen2", "right")         # dyes
WATER_PIPETTE = ("p1000_single_gen2", "left")   # water


# ---- How to move ------------------------------------------------------------

WATER_RATES = (80, 100)  # aspirate, dispense in uL/s
DYE_RATES = (50, 50)
BLOW_OUT = 20

TRAVEL_SPEED = 400      # mm/s
WITHDRAW_SPEED = 10
TOUCH_SPEED = 50

DRAW_HEIGHT = 2         # mm above the dye well's floor
WATER_DRAW_HEIGHT = 30  # mm above B4's floor; keep it below the water surface
DISPENSE_HEIGHT = 2     # mm above the tube's floor, for dyes
WATER_DISPENSE_HEIGHT = 20  # mm above the tube's floor, for water
# mm below the rim where the tip rises to, touches tip and blows out
EXIT_DEPTH = 2          # Eppendorf tubes and dye wells
WATER_EXIT_DEPTH = 2    # the Falcon tube (B4)
PAUSE_SECONDS = 1

# A water trip that fills several tubes draws this much extra (uL) so the last
# tube still gets a full dose; the extra goes back into B4.
WATER_BUFFER = 50
# Stir each dye stock once, before its first draw: (times, uL). Times = 0 to skip.
# The tubes themselves are never mixed: cap and invert them by hand.
STOCK_MIX = (0, 100)  # off: the source wells are mixed before loading


# ---- Protocol ---------------------------------------------------------------

def run(protocol):
    tubes = protocol.load_labware(*TUBES)
    reservoir = protocol.load_labware(*RESERVOIR)
    water_rack = protocol.load_labware(*WATER_RACK)
    p300 = protocol.load_instrument(*PIPETTE, tip_racks=[protocol.load_labware(*TIPS)])
    p1000 = protocol.load_instrument(*WATER_PIPETTE,
                                     tip_racks=[protocol.load_labware(*WATER_TIPS)])
    for pipette, (aspirate, dispense) in ((p1000, WATER_RATES), (p300, DYE_RATES)):
        pipette.default_speed = TRAVEL_SPEED
        pipette.flow_rate.aspirate = aspirate
        pipette.flow_rate.dispense = dispense
        pipette.flow_rate.blow_out = BLOW_OUT

    water = water_rack[WATER[0]]
    stocks = {"water": (water, WATER[1])}
    stocks.update({name: (reservoir[well], fill) for name, (well, fill) in DYES.items()})

    # Check everything before any liquid moves.
    recipes = read_recipes(tubes, p1000, p300)
    check_stocks_are_enough(recipes, stocks)
    protocol.comment(f"Making {len(recipes)} tubes: {', '.join(recipes)}")
    for tube, recipe in recipes.items():
        protocol.comment(describe(tube, recipe))

    def pause():
        protocol.delay(seconds=PAUSE_SECONDS)

    def leave(pipette, well, blow_out=False, depth=EXIT_DEPTH):
        """Rise slowly to just below the rim, optionally blow out, touch tip."""
        exit_point = well.top(-depth)
        pipette.move_to(exit_point, force_direct=True, speed=WITHDRAW_SPEED)
        if blow_out:
            pipette.blow_out(exit_point)
        pipette.touch_tip(well, v_offset=-depth, speed=TOUCH_SPEED)
        pause()

    def draw(pipette, stock, volume, height=DRAW_HEIGHT, depth=EXIT_DEPTH):
        pipette.aspirate(volume, stock.bottom(height))
        pause()
        leave(pipette, stock, depth=depth)

    def give(pipette, tube, volume, blow_out, height=DISPENSE_HEIGHT):
        pipette.dispense(volume, tube.bottom(height), push_out=0)
        pause()
        leave(pipette, tube, blow_out)  # above the liquid, so no bubbles

    # Water first, one P1000 tip for every tube: the tubes are still empty, so
    # the tip never touches dye. A shared trip returns its buffer to B4; a
    # single-tube trip blows out in the tube instead.
    doses = [(tubes[name], recipe["water"]) for name, recipe in recipes.items()
             if "water" in recipe]
    p1000.pick_up_tip()
    for trip in trips(doses, p1000.max_volume, WATER_BUFFER, p1000.min_volume):
        buffer = WATER_BUFFER if len(trip) > 1 else 0
        draw(p1000, water, sum(volume for _, volume in trip) + buffer,
             WATER_DRAW_HEIGHT, WATER_EXIT_DEPTH)
        for tube, volume in trip:
            give(p1000, tube, volume, not buffer, WATER_DISPENSE_HEIGHT)
        if buffer:
            p1000.blow_out(water.top(-WATER_EXIT_DEPTH))
    p1000.drop_tip()

    # Then one dye at a time, a fresh tip per tube, so a tip that has been in a
    # tube never goes back to a stock. Stirring once per dye is enough because
    # all of its draws happen together.
    for name in DYES:
        stock = stocks[name][0]
        stir = STOCK_MIX[0] > 0
        for tube_name, recipe in recipes.items():
            if name not in recipe:
                continue
            p300.pick_up_tip()
            if stir:
                p300.mix(*STOCK_MIX, stock.bottom(DRAW_HEIGHT))
                stir = False
            draw(p300, stock, recipe[name])
            give(p300, tubes[tube_name], recipe[name], blow_out=True)
            p300.drop_tip()

    protocol.comment("Done. The tubes are NOT mixed. Cap each one and invert it "
                     "5-6 times before using or reading it.")


# ---- Water trips ------------------------------------------------------------

def trips(doses, tip, buffer, smallest):
    """Plan the water trips: full tips first, then the remainders shared.

    Each tube first gets as many full tips as fit in its dose, one tube per
    trip. The leftovers are then packed, in tube order, into shared trips that
    leave room for the buffer. For 6 tubes of 1350 uL: six trips of 1000 uL,
    then 350 + 350 per trip, so 9 trips in all.
    """
    remainders = []
    for tube, volume in doses:
        full, rest = divmod(volume, tip)
        fills = [tip] * int(full)
        if 0 < rest < smallest and fills:
            # Too little left to pipette, so the last full tip gives some up.
            fills[-1] -= smallest - rest
            rest = smallest
        for fill in fills:
            yield [(tube, fill)]
        if rest:
            remainders.append((tube, rest))

    trip, load = [], 0
    for tube, volume in remainders:
        if trip and load + volume > tip - buffer:
            yield trip
            trip, load = [], 0
        trip.append((tube, volume))
        load += volume
    if trip:
        yield trip


# ---- Recipes and checks -----------------------------------------------------

def read_recipes(tubes, water_pipette, dye_pipette):
    """Turn the table into {tube: {liquid: uL}}, water first, zeros left out."""
    rows = csv.DictReader(io.StringIO(RECIPES.strip()))
    unknown = set(rows.fieldnames) - {"well", "final"} - set(DYES)
    if unknown:
        raise ValueError(f"The table has columns that are not dyes: {sorted(unknown)}")
    # Two dyes in one well would put the wrong liquid in a tube while every
    # volume still looks right.
    wells = [well for well, _ in DYES.values()]
    if len(set(wells)) < len(wells):
        raise ValueError(f"Each dye needs its own well: {DYES}")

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

        recipe = {"water": round(final - sum(dyes.values()), 1)}
        recipe.update({name: dyes.get(name, 0) for name in DYES})
        recipes[tube] = {name: uL for name, uL in recipe.items() if uL > 0}

        # Water may be any size, as trips() splits it. Each dye must be one
        # draw, because its tip has been in a tube and cannot go back.
        for liquid, volume in recipes[tube].items():
            pipette = water_pipette if liquid == "water" else dye_pipette
            largest = math.inf if liquid == "water" else pipette.max_volume
            if not pipette.min_volume <= volume <= largest:
                raise ValueError(f"{tube}: the {pipette.name} cannot move {volume} uL of {liquid} "
                                 f"(it takes {pipette.min_volume}-{largest} uL).")
    return recipes


def check_stocks_are_enough(recipes, stocks):
    for name, (well, fill) in stocks.items():
        doses = [recipe[name] for recipe in recipes.values() if name in recipe]
        needed = sum(doses)
        if name != "water" and doses and STOCK_MIX[0]:
            # The stir happens at full fill, so the well needs one stroke's worth.
            needed = max(needed, STOCK_MIX[1])
        if not needed <= fill <= well.max_volume:
            raise ValueError(f"{name} in {well.well_name}: needs {needed} uL "
                             f"but starts with {fill} uL.")
