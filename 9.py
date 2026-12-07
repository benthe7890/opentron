"""Combination test: 12 tubes (A1-C4) from a 3x3 matrix of rhodamine + fluorescein.

Water goes in first, by P1000 with one tip. Then each source mix in turn goes
to every tube that uses it, by P300 with a fresh tip per tube, so a tip that
has been in a tube never goes back to a source. The tubes are not mixed: cap
and invert them by hand.
"""
import base64
import csv
import http.client
import json
import ntpath
import os
from urllib.parse import quote

metadata = {
    "protocolName": "Combination test - 12 tubes from a 3x3 source matrix",
    "description": "Fills tubes A1-C4 to 500 uL: 4 pure rhodamine+fluorescein "
                   "mixes of 20-200 uL each (at most 400 uL), topped with water. "
                   "Takes about 45 minutes (48 P300 tips, 1 P1000 tip). Expected "
                   "485/520 and 570/633 readings are in expected_output_12.csv.",
}
requirements = {"robotType": "OT-2", "apiLevel": "2.26"}


# ---- What to make -----------------------------------------------------------

# PLACEHOLDERS: fill in the two Windows paths and the robot's IP address (in the
# Opentrons app: Devices > your OT-2 > Robot settings > Networking). Keep the r
# before each path, or Python misreads the backslashes.
#
# This file runs twice. When you import it, the app runs it on the PC, which
# copies both CSVs to ROBOT_FOLDER on the OT-2. The OT-2 then runs it and reads
# those copies. So the OT-2 must be on and connected when you import this file.
#
# sources_3x3.csv - mix,well,fill,rhodamine_stock_uL,fluorescein_stock_uL
#   The source matrix, A1-C3 of the reservoir. Each mix is named rhodamine +
#   fluorescein, the ratio of the two stocks in it; there is no water in it.
#   fill is the uL in the well at the start: make it up from the stock columns.
# recipes_12.csv - tube,final,<one column per mix>
#   One row per tube in the tube rack: its final volume, then the uL of each
#   mix. Water makes up the rest.
SOURCES_CSV = r"C:\Users\YOUR_WINDOWS_NAME\Downloads\sources_3x3.csv"
RECIPES_CSV = r"C:\Users\YOUR_WINDOWS_NAME\Downloads\recipes_12.csv"
ROBOT_IP = "ROBOT_IP_ADDRESS"
ROBOT_FOLDER = "/var/lib/jupyter/notebooks"  # where the OT-2 saves uploads

# After changing a CSV, add 1 here and import this file again. Importing uploads
# the new CSV; the new number makes the OT-2 redo its check, not reuse the last.
CSV_VERSION = 1

WATER = ("B4", 40000)  # well in the Falcon rack, starting uL


# ---- Deck -------------------------------------------------------------------

TUBES = ("opentrons_24_tuberack_eppendorf_1.5ml_safelock_snapcap", 2)
# The reservoir takes slot 3 so the tubes do not: the left-mount P1000 cannot
# reach the far-right column of slot 3.
RESERVOIR = ("ritter430010066_24_wellplate_10000ul", 3)
WATER_RACK = ("opentrons_10_tuberack_falcon_4x50ml_6x15ml_conical", 5)
TIPS = ("opentrons_96_tiprack_300ul", 1)
WATER_TIPS = ("opentrons_96_tiprack_1000ul", 4)
PIPETTE = ("p300_single_gen2", "right")        # source mixes
WATER_PIPETTE = ("p1000_single_gen2", "left")  # water


# ---- How to move ------------------------------------------------------------

WATER_RATES = (80, 100)  # aspirate, dispense in uL/s
MIX_RATES = (15, 10)     # slow: this is where a 20 uL dose gets its accuracy
STIR_FLOW = 60           # stirring is below the surface, so it can be brisk
BLOW_OUT = 20            # uL/s

TRAVEL_SPEED = 400       # mm/s
WITHDRAW_SPEED = 10      # mm/s, rising out of the liquid
TOUCH_SPEED = 50         # mm/s

DRAW_HEIGHT = 2          # mm above a source well's floor
DISPENSE_HEIGHT = 2      # mm above a tube's floor, for the mixes
WATER_DRAW_HEIGHT = 30   # mm above B4's floor; keep it below the water surface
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
    if os.name == "nt":  # Windows, so this is the app on the PC, not the OT-2
        upload(SOURCES_CSV)
        upload(RECIPES_CSV)
    protocol.comment(f"CSV version {CSV_VERSION}")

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

    def leave(pipette, well, blow_out=False):
        """Rise slowly to just below the rim, blow out if asked, touch tip."""
        exit_point = well.top(-EXIT_DEPTH)
        pipette.move_to(exit_point, force_direct=True, speed=WITHDRAW_SPEED)
        if blow_out:
            pipette.blow_out(exit_point)
        pipette.touch_tip(well, v_offset=-EXIT_DEPTH, speed=TOUCH_SPEED)
        pause()

    def draw(pipette, well, volume, height):
        pipette.aspirate(volume, well.bottom(height))
        pause()
        leave(pipette, well)

    def give(pipette, tube, volume, height, blow_out):
        pipette.dispense(volume, tube.bottom(height), push_out=0)
        pause()
        leave(pipette, tube, blow_out)

    # Water first, while the tubes are empty, so its one tip never touches dye.
    # A trip for one tube blows out in it; a shared trip returns its extra to B4.
    doses = [(tubes[tube], recipe["water"]) for tube, recipe in recipes.items()
             if "water" in recipe]
    p1000.pick_up_tip()
    for trip in water_trips(doses, p1000.max_volume):
        shared = len(trip) > 1
        draw(p1000, water, sum(uL for _, uL in trip) + WATER_BUFFER * shared,
             WATER_DRAW_HEIGHT)
        for tube, uL in trip:
            give(p1000, tube, uL, WATER_DISPENSE_HEIGHT, blow_out=not shared)
        if shared:
            p1000.blow_out(water.top(-EXIT_DEPTH))
    p1000.drop_tip()

    # Then one source mix at a time, a fresh tip for every tube. All of a mix's
    # draws happen together, so stirring it once at the start is enough.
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


def water_trips(doses, tip):
    """Group the water doses, in tube order, into trips that fit one tip
    with WATER_BUFFER to spare."""
    trip = []
    for tube, uL in doses:
        if trip and sum(v for _, v in trip) + uL + WATER_BUFFER > tip:
            yield trip
            trip = []
        trip.append((tube, uL))
    if trip:
        yield trip


# ---- Reading and checking the tables ----------------------------------------

def upload(path):
    """Copy the CSV at path on the PC to ROBOT_FOLDER, and check it arrived.

    Any failure stops the import, so the OT-2 is not left with an old CSV unnoticed.
    """
    try:
        with open(path, "rb") as file:
            data = file.read()
    except FileNotFoundError:
        raise FileNotFoundError(f"No CSV at {path} on this PC. Change the path at "
                                "the top of the protocol.") from None

    # Port 48888 is the OT-2's own file service; it needs no password.
    url = "/api/contents/" + quote(ntpath.basename(path))
    body = json.dumps({"type": "file", "format": "base64",
                       "content": base64.b64encode(data).decode()})

    def ask(method, url, body=None):
        robot = http.client.HTTPConnection(ROBOT_IP, 48888, timeout=10)
        try:
            robot.request(method, url, body, {"Content-Type": "application/json"})
            reply = robot.getresponse()
            text = reply.read()
        except (OSError, http.client.HTTPException) as error:
            raise RuntimeError(f"Could not upload {path} to the OT-2 at {ROBOT_IP}: {error}. "
                               "Check it is on and ROBOT_IP is right.") from None
        finally:
            robot.close()
        if reply.status not in (200, 201):
            raise RuntimeError(f"The OT-2 at {ROBOT_IP} refused {path}: "
                               f"{reply.status} {reply.reason}.")
        return json.loads(text)

    ask("PUT", url, body)
    saved = ask("GET", url + "?type=file&format=base64")["content"]
    if base64.b64decode(saved) != data:
        raise RuntimeError(f"The copy of {path} on the OT-2 does not match. Import again.")


def read(path):
    """The rows of the CSV, as dicts: from path on the PC, or its copy on the OT-2."""
    if os.name != "nt":
        path = f"{ROBOT_FOLDER}/{ntpath.basename(path)}"
    try:
        # utf-8-sig drops the invisible mark Excel puts at the start of a CSV.
        with open(path, newline="", encoding="utf-8-sig") as file:
            return list(csv.DictReader(file))
    except FileNotFoundError:
        raise FileNotFoundError(f"No CSV at {path}. Import this protocol in the Opentrons app "
                                "on the PC, with the OT-2 connected, to upload it.") from None


def read_recipes(sources, tubes, p300, p1000):
    """{tube: {"water": uL, mix: uL, ...}}, leaving out zeros."""
    recipes = {}
    for row in read(RECIPES_CSV):
        tube, final = row.pop("tube"), float(row.pop("final"))
        if tube in recipes:
            raise ValueError(f"{tube} is in {RECIPES_CSV} twice.")
        unknown = set(row) - set(sources)
        if unknown:
            raise ValueError(f"{RECIPES_CSV} has mixes that are not in {SOURCES_CSV}: {sorted(unknown)}")
        if not 0 < final <= tubes[tube].max_volume:
            raise ValueError(f"{tube}: {final:g} uL does not fit the tube.")
        mixes = {mix: float(uL or 0) for mix, uL in row.items() if float(uL or 0) > 0}
        water = final - sum(mixes.values())
        recipes[tube] = {"water": water, **mixes} if water > 0 else mixes

        if water < 0:
            raise ValueError(f"{tube}: the mixes add up to more than {final:g} uL.")
        if 0 < water and not p1000.min_volume <= water <= p1000.max_volume - WATER_BUFFER:
            raise ValueError(f"{tube}: {water:g} uL of water is outside "
                             f"{p1000.min_volume}-{p1000.max_volume - WATER_BUFFER} uL.")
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
