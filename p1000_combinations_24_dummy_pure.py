"""Combination test: the 24-combination run, with 19 dye wells standing in for
the 19 strains and water standing in for the buffer.

Every dose is the volume from the client's own spreadsheet, so this is the real
run with dye in place of culture. Water goes in first, by P1000 with one tip
(a full tip per tube, then the remainders shared). Then each dummy strain in turn
goes to every tube that uses it, by P300 with a fresh tip per tube, so a tip
that has been in a tube never goes back to a source. The tubes are not mixed:
cap and invert them by hand.
"""
import csv
import io

metadata = {
    "protocolName": "24 combinations - 19 dummy strains, client volumes",
    "description": "Fills tubes A1-D6 to 1500 uL: 3 or 4 dummy strains of "
                   "24-44 uL each, topped with 1357-1416 uL of water in 36 "
                   "trips. 91 P300 tips, 1 P1000 tip, about 2 h 50. Expected "
                   "485/520 and 570/633 readings are in "
                   "expected_readings_24_pure.csv.",
}
requirements = {"robotType": "OT-2", "apiLevel": "2.26"}


# ---- What to make -----------------------------------------------------------

# The two tables, pasted in as CSV text. The protocol runs on the robot, which
# cannot see files on the PC, so the tables travel inside this file. To change
# them, paste the CSV rows (header row first) between the triple quotes.
#
# sources_19.csv - mix,well,fill,rhodamine_stock_uL,fluorescein_stock_uL,water_uL
#   One row per dummy strain, S01-S19, in wells A1-D1 of the reservoir. fill is
#   the uL in the well at the start; the last three columns are what to make it
#   up from, and they add to fill. Every well but the water-only one is pure
#   dye: the two stocks add to fill and there is no water in it.
#   dummy_strain_map.csv says which client strain each S number stands for;
#   the robot never needs that file.
# recipes_24.csv - tube,final,<one column per dummy strain>
#   One row per tube in the tube rack: its final volume, then the uL of each
#   dummy strain, straight from the client's spreadsheet. Water makes up the
#   rest, as the AI buffer does in the real run.
SOURCES_CSV = """
mix,well,fill,rhodamine_stock_uL,fluorescein_stock_uL,water_uL
S01,A1,2000,1680,320,0
S02,A2,2000,1120,880,0
S03,A3,2000,2000,0,0
S04,A4,2000,0,0,2000
S05,A5,2000,320,1680,0
S06,A6,2000,1360,640,0
S07,B1,2000,1520,480,0
S08,B2,2000,1920,80,0
S09,B3,2000,760,1240,0
S10,B4,2000,640,1360,0
S11,B5,2000,120,1880,0
S12,B6,2000,1160,840,0
S13,C1,2000,80,1920,0
S14,C2,2000,1720,280,0
S15,C3,2000,800,1200,0
S16,C4,2000,1960,40,0
S17,C5,2000,40,1960,0
S18,C6,2000,0,2000,0
S19,D1,2000,520,1480,0
"""

RECIPES_CSV = """
tube,final,S01,S02,S03,S04,S05,S06,S07,S08,S09,S10,S11,S12,S13,S14,S15,S16,S17,S18,S19
A1,1500,31.3,32.1,32.9,24,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0
A2,1500,31.3,32.1,0,24,42.4,0,0,0,0,0,0,0,0,0,0,0,0,0,0
A3,1500,31.3,0,32.9,24,0,41.6,0,0,0,0,0,0,0,0,0,0,0,0,0
A4,1500,31.3,32.1,0,24,0,0,40.4,0,0,0,0,0,0,0,0,0,0,0,0
A5,1500,31.3,0,32.9,24,0,0,0,35,0,0,0,0,0,0,0,0,0,0,0
A6,1500,31.3,0,0,24,0,0,0,0,29.9,32.5,0,0,0,0,0,0,0,0,0
B1,1500,31.3,0,0,24,0,41.6,0,0,29.9,0,0,0,0,0,0,0,0,0,0
B2,1500,31.3,0,0,24,42.4,0,0,0,0,32.5,0,0,0,0,0,0,0,0,0
B3,1500,31.3,0,0,24,0,0,0,0,29.9,0,29.2,0,0,0,0,0,0,0,0
B4,1500,31.3,0,0,24,0,0,0,0,0,32.5,0,34.4,0,0,0,0,0,0,0
B5,1500,0,0,0,24,0,0,0,0,29.9,32.5,0,0,44.3,0,0,0,0,0,0
B6,1500,0,0,0,24,0,41.6,0,0,29.9,0,0,0,44.3,0,0,0,0,0,0
C1,1500,0,0,0,24,42.4,0,0,0,0,32.5,0,0,44.3,0,0,0,0,0,0
C2,1500,0,0,0,24,0,0,0,0,29.9,0,29.2,0,44.3,0,0,0,0,0,0
C3,1500,0,0,0,24,0,0,0,0,0,32.5,0,34.4,44.3,0,0,0,0,0,0
C4,1500,31.3,0,0,24,0,0,0,0,0,0,0,0,0,32.2,28.8,0,0,0,0
C5,1500,31.3,0,0,24,0,0,0,0,0,0,0,0,0,32.2,0,29.2,0,0,0
C6,1500,31.3,0,0,24,0,0,0,0,0,0,0,0,0,0,0,0,31.1,35.5,0
D1,1500,31.3,0,0,24,0,0,0,0,0,0,0,0,0,0,0,0,0,35.5,29.3
D2,1500,31.3,32.1,0,24,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0
D3,1500,31.3,0,32.9,24,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0
D4,1500,31.3,0,0,24,0,41.6,0,0,0,0,0,0,0,0,0,0,0,0,0
D5,1500,31.3,0,0,24,42.4,0,0,0,0,0,0,0,0,0,0,0,0,0,0
D6,1500,31.3,0,0,24,0,0,0,0,0,0,29.2,0,0,0,0,0,0,0,0
"""

WATER = ("B4", 40000)  # well in the Falcon rack, starting uL


# ---- Deck -------------------------------------------------------------------

TUBES = ("opentrons_24_tuberack_eppendorf_2ml_safelock_snapcap", 2)
# The reservoir takes slot 3 so the tubes do not: the left-mount P1000 cannot
# reach the far-right column of slot 3.
RESERVOIR = ("ritter430010066_24_wellplate_10000ul", 3)
WATER_RACK = ("opentrons_10_tuberack_falcon_4x50ml_6x15ml_conical", 5)
TIPS = ("opentrons_96_tiprack_300ul", 1)
WATER_TIPS = ("opentrons_96_tiprack_1000ul", 4)
PIPETTE = ("p300_single_gen2", "right")        # source mixes
WATER_PIPETTE = ("p1000_single_gen2", "left")  # water


# ---- How to move ------------------------------------------------------------

WATER_RATES = (200, 250)  # aspirate, dispense in uL/s; the P1000 GEN2
                         # default is 274, and this is only water
MIX_RATES = (15, 10)     # slow: this is where a 20 uL dose gets its accuracy
STIR_FLOW = 60           # stirring is below the surface, so it can be brisk
BLOW_OUT = 20            # uL/s

TRAVEL_SPEED = 400       # mm/s
WITHDRAW_SPEED = 10      # mm/s, rising out of the liquid
TOUCH_SPEED = 50         # mm/s

DRAW_HEIGHT = 2          # mm above a source well's floor
DISPENSE_HEIGHT = 2      # mm above a tube's floor, for the mixes
WATER_DRAW_HEIGHT = 5    # mm above B4's floor; keep it below the water surface
WATER_DISPENSE_HEIGHT = 20
EXIT_DEPTH = 2           # mm below the rim, where the tip blows out and touches
PAUSE_SECONDS = 1

# One P1000 trip can fill several tubes. It draws this much extra so the last
# tube still gets its full dose, and returns the extra to B4.
WATER_BUFFER = 50

# Stir a source mix (times, uL) before its first draw, then again every
# RESTIR_EVERY tubes. STOCK_MIX = (0, ...) skips stirring; RESTIR_EVERY = 0
# stirs only on the first draw. The TUBES are never stirred: cap and invert
# them by hand, which mixes better and keeps the tip out of the mixture.
STOCK_MIX = (3, 100)
RESTIR_EVERY = 8


# ---- Protocol ---------------------------------------------------------------

def run(protocol):
    tubes = protocol.load_labware(*TUBES)
    reservoir = protocol.load_labware(*RESERVOIR)
    water = protocol.load_labware(*WATER_RACK)[WATER[0]]
    p300 = protocol.load_instrument(*PIPETTE, tip_racks=[protocol.load_labware(*TIPS)])
    p1000 = protocol.load_instrument(*WATER_PIPETTE,
                                     tip_racks=[protocol.load_labware(*WATER_TIPS)])
    def set_rates(pipette, aspirate, dispense):
        pipette.flow_rate.aspirate = aspirate
        pipette.flow_rate.dispense = dispense

    for pipette, rates in ((p1000, WATER_RATES), (p300, MIX_RATES)):
        pipette.default_speed = TRAVEL_SPEED
        set_rates(pipette, *rates)
        pipette.flow_rate.blow_out = BLOW_OUT

    # Check everything before any liquid moves.
    sources = {row["mix"]: (reservoir[row["well"]], float(row["fill"]))
               for row in read(SOURCES_CSV)}
    recipes = read_recipes(sources, tubes, p300, p1000)
    check_sources_are_enough(sources, recipes, water, WATER[1])
    for tube, recipe in recipes.items():
        protocol.comment(f"{tube}: " + ", ".join(f"{uL:g} uL {liquid}"
                                                 for liquid, uL in recipe.items()))

    def pause():
        protocol.delay(seconds=PAUSE_SECONDS)

    def leave(pipette, well, blow_out=False, wipe=True):
        """Rise slowly to just below the rim, blow out if asked, touch tip.

        wipe=False is for the water phase only: that tip holds water and
        nothing else, so a drop on a rim cannot carry dye anywhere, and the
        slow rise out of a 113 mm Falcon is the slowest movement in the run.
        """
        exit_point = well.top(-EXIT_DEPTH)
        pipette.move_to(exit_point, force_direct=True,
                        speed=WITHDRAW_SPEED if wipe else TRAVEL_SPEED)
        if blow_out:
            pipette.blow_out(exit_point)
        if wipe:
            pipette.touch_tip(well, v_offset=-EXIT_DEPTH, speed=TOUCH_SPEED)
            pause()

    def draw(pipette, well, volume, height, wipe=True):
        pipette.aspirate(volume, well.bottom(height))
        pause()
        leave(pipette, well, wipe=wipe)

    def give(pipette, tube, volume, height, blow_out, wipe=True):
        pipette.dispense(volume, tube.bottom(height), push_out=0)
        pause()
        leave(pipette, tube, blow_out, wipe)

    # Water first, while the tubes are empty, so its one tip never touches dye.
    # A trip for one tube blows out in it; a shared trip returns its extra to B4.
    # Nothing is wiped here: see leave().
    doses = [(tubes[tube], recipe["water"]) for tube, recipe in recipes.items()
             if "water" in recipe]
    p1000.pick_up_tip()
    for trip in water_trips(doses, p1000.max_volume, WATER_BUFFER, p1000.min_volume):
        shared = len(trip) > 1
        draw(p1000, water, sum(uL for _, uL in trip) + WATER_BUFFER * shared,
             WATER_DRAW_HEIGHT, wipe=False)
        for tube, uL in trip:
            give(p1000, tube, uL, WATER_DISPENSE_HEIGHT, blow_out=not shared,
                 wipe=False)
        if shared:
            p1000.blow_out(water.top(-EXIT_DEPTH))
    p1000.drop_tip()

    # Then one dummy strain at a time, a fresh tip for every tube. All of a
    # well's draws happen together, so stirring it once at the start is enough.
    for mix, (well, _) in sources.items():
        done = 0  # tubes already filled from this mix
        for tube, recipe in recipes.items():
            if mix in recipe:
                p300.pick_up_tip()
                if STOCK_MIX[0] and (done == 0 or
                                     (RESTIR_EVERY > 0 and done % RESTIR_EVERY == 0)):
                    set_rates(p300, STIR_FLOW, STIR_FLOW)
                    p300.mix(*STOCK_MIX, well.bottom(DRAW_HEIGHT))
                    set_rates(p300, *MIX_RATES)
                draw(p300, well, recipe[mix], DRAW_HEIGHT)
                give(p300, tubes[tube], recipe[mix], DISPENSE_HEIGHT, blow_out=True)
                p300.drop_tip()
                done += 1

    protocol.comment("Done. The tubes are NOT mixed. Cap each one and invert it "
                     "5-6 times before reading it.")


def water_trips(doses, tip, buffer, smallest):
    """Plan the water trips: full tips first, then the remainders shared.

    Each tube first gets as many full tips as fit in its dose, one tube per
    trip. The leftovers are then packed, in tube order, into shared trips that
    leave room for the buffer. For 24 tubes of 1380 uL: 24 trips of 1000 uL,
    then 380 + 380 per trip, so 36 trips in all.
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


# ---- Reading and checking the tables ----------------------------------------

def read(text):
    """The rows of a CSV table pasted into this file, as dicts."""
    # lstrip drops the invisible mark Excel can put at the start of a CSV.
    return list(csv.DictReader(io.StringIO(text.strip().lstrip("\ufeff"))))


def read_recipes(sources, tubes, p300, p1000):
    """{tube: {"water": uL, mix: uL, ...}}, leaving out zeros."""
    recipes = {}
    for row in read(RECIPES_CSV):
        tube, final = row.pop("tube"), float(row.pop("final"))
        if tube in recipes:
            raise ValueError(f"{tube} is in RECIPES_CSV twice.")
        unknown = set(row) - set(sources)
        if unknown:
            raise ValueError(f"RECIPES_CSV has mixes that are not in SOURCES_CSV: {sorted(unknown)}")
        if not 0 < final <= tubes[tube].max_volume:
            raise ValueError(f"{tube}: {final:g} uL does not fit the tube.")
        mixes = {mix: float(uL or 0) for mix, uL in row.items() if float(uL or 0) > 0}
        water = final - sum(mixes.values())
        recipes[tube] = {"water": water, **mixes} if water > 0 else mixes

        if water < 0:
            raise ValueError(f"{tube}: the doses add up to {-water:g} uL more "
                             f"than its {final:g} uL.")
        if 0 < water < p1000.min_volume:
            raise ValueError(f"{tube}: {water:g} uL of water is under the "
                             f"P1000's {p1000.min_volume} uL.")
        for mix, uL in mixes.items():
            if not p300.min_volume <= uL <= p300.max_volume:
                raise ValueError(f"{tube}: {uL:g} uL of {mix} is outside "
                                 f"{p300.min_volume}-{p300.max_volume} uL.")
    return recipes


def check_sources_are_enough(sources, recipes, water, water_fill):
    """Enough in every source, and still enough to cover the tip at the last draw."""
    stir = STOCK_MIX[1] if STOCK_MIX[0] else 0
    jobs = [(mix, well, fill, sum(r.get(mix, 0) for r in recipes.values()), DRAW_HEIGHT, stir)
            for mix, (well, fill) in sources.items()]
    jobs.append(("water", water, water_fill,
                 sum(r.get("water", 0) for r in recipes.values()), WATER_DRAW_HEIGHT, 0))
    for name, well, fill, needed, height, stir in jobs:
        # A well that holds just enough still runs dry: the tip draws at a fixed
        # height, so liquid must stand above it on the LAST draw, stir included.
        area = well.length * well.width if well.diameter is None else 3.142 * (well.diameter / 2) ** 2
        least = needed + stir + (height + 0.5) * area
        if fill < least:
            raise ValueError(f"{name} in {well.well_name}: {fill:g} uL is not enough. It needs "
                             f"{needed:g} uL, plus a {stir:g} uL stir, and must still cover the "
                             f"tip at {height} mm. Start with at least {least:.0f} uL.")
        if fill > well.max_volume:
            raise ValueError(f"{name} in {well.well_name}: {fill:g} uL will not fit.")
