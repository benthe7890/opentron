"""24 combinations, with 19 dyes standing in for the strains and water for the buffer.

Water goes in first with one P1000 tip, then each dye by P300 with a fresh tip
per tube. The tubes are not mixed: cap and invert them by hand.
"""
import base64
import csv
import http.client
import json
import ntpath
import os
from urllib.parse import quote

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

# Importing this file in the Opentrons app copies both CSVs from the PC to the
# OT-2, which must be on and connected. ROBOT_IP is under Robot settings > Networking.
SOURCES_CSV = r"C:\Users\bf323\Downloads\source_new.csv"  # what is in each source well
RECIPES_CSV = r"C:\Users\bf323\Downloads\recipes_24.csv"  # uL of each source per tube
ROBOT_IP = "ROBOT_IP_ADDRESS"
ROBOT_FOLDER = "/var/lib/jupyter/notebooks"
CSV_VERSION = 1  # add 1 after changing a CSV, then import again

WATER = ("B4", 40000)  # well in the Falcon rack, starting uL


# ---- Deck -------------------------------------------------------------------

TUBES = ("opentrons_24_tuberack_eppendorf_2ml_safelock_snapcap", 2)
RESERVOIR = ("ritter430010066_24_wellplate_10000ul", 3)  # P1000 cannot reach all of slot 3
WATER_RACK = ("opentrons_10_tuberack_falcon_4x50ml_6x15ml_conical", 5)
TIPS = ("opentrons_96_tiprack_300ul", 1)
WATER_TIPS = ("opentrons_96_tiprack_1000ul", 4)
PIPETTE = ("p300_single_gen2", "right")        # dyes
WATER_PIPETTE = ("p1000_single_gen2", "left")  # water


# ---- How to move ------------------------------------------------------------

# Flow rates in uL/s; pairs are (aspirate, dispense).
WATER_RATES = (400, 500)
MIX_RATES = (150, 150)     # slow, for accurate small doses
STIR_FLOW = 60
BLOW_OUT = 100

# Speeds in mm/s.
TRAVEL_SPEED = 700
WITHDRAW_SPEED = 150      # rising out of the liquid
TOUCH_SPEED = 100

# Heights in mm above the floor of the well or tube.
DRAW_HEIGHT = 2
DISPENSE_HEIGHT = 4
WATER_DRAW_HEIGHT = 10   # must stay below the water surface
WATER_DISPENSE_HEIGHT = 20
EXIT_DEPTH = 2           # mm below the rim, for blow-out and touch tip

PAUSE_SECONDS = 0.01
WATER_BUFFER = 50        # extra uL drawn on a shared water trip, then returned
STOCK_MIX = (3, 200)     # stir a source: times, uL (0 times = never)
RESTIR_EVERY = 8         # stir again after this many tubes (0 = only once)


# ---- Protocol ---------------------------------------------------------------

def run(protocol):
    if os.name == "nt":  # on the PC, not the OT-2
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

    def leave(pipette, well, blow_out=False, wipe=True):
        """Rise to just below the rim, blow out if asked, then touch tip.

        Water skips the slow rise and the touch: its tip never meets dye.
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

    # Water first, while the tubes are empty, so one tip is enough.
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

    # Then one dye at a time, with a fresh tip for every tube.
    for mix, (well, _) in sources.items():
        doses = [(tubes[tube], recipe[mix]) for tube, recipe in recipes.items()
                 if mix in recipe]
        for done, (tube, uL) in enumerate(doses):
            p300.pick_up_tip()
            if STOCK_MIX[0] and (done % RESTIR_EVERY == 0 if RESTIR_EVERY else done == 0):
                set_rates(p300, STIR_FLOW, STIR_FLOW)
                p300.mix(*STOCK_MIX, well.bottom(DRAW_HEIGHT))
                set_rates(p300, *MIX_RATES)
            draw(p300, well, uL, DRAW_HEIGHT)
            give(p300, tube, uL, DISPENSE_HEIGHT, blow_out=True)
            p300.drop_tip()

    protocol.comment("Done. The tubes are NOT mixed. Cap each one and invert it "
                     "5-6 times before reading it.")


def water_trips(doses, tip, buffer, smallest):
    """Full tips first, one tube per trip; then the remainders, shared between tubes."""
    remainders = []
    for tube, volume in doses:
        full, rest = divmod(volume, tip)
        fills = [tip] * int(full)
        if 0 < rest < smallest and fills:
            fills[-1] -= smallest - rest  # too little left to pipette alone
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

def upload(path):
    """Copy a CSV from the PC to the OT-2 and check it arrived."""
    try:
        with open(path, "rb") as file:
            data = file.read()
    except FileNotFoundError:
        raise FileNotFoundError(f"No CSV at {path} on this PC. Change the path at "
                                "the top of the protocol.") from None

    # The OT-2's built-in file service, on port 48888.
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
    """The rows of a CSV, as dicts."""
    if os.name != "nt":
        path = f"{ROBOT_FOLDER}/{ntpath.basename(path)}"
    try:
        with open(path, newline="", encoding="utf-8-sig") as file:  # -sig: Excel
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
    """Every source must still cover the tip at its last draw."""
    stir = STOCK_MIX[1] if STOCK_MIX[0] else 0
    jobs = [(mix, well, fill, sum(r.get(mix, 0) for r in recipes.values()), DRAW_HEIGHT, stir)
            for mix, (well, fill) in sources.items()]
    jobs.append(("water", water, water_fill,
                 sum(r.get("water", 0) for r in recipes.values()), WATER_DRAW_HEIGHT, 0))
    for name, well, fill, needed, height, stir in jobs:
        area = well.length * well.width if well.diameter is None else 3.142 * (well.diameter / 2) ** 2
        least = needed + stir + (height + 0.5) * area
        if fill < least:
            raise ValueError(f"{name} in {well.well_name}: {fill:g} uL is not enough. It needs "
                             f"{needed:g} uL, plus a {stir:g} uL stir, and must still cover the "
                             f"tip at {height} mm. Start with at least {least:.0f} uL.")
        if fill > well.max_volume:
            raise ValueError(f"{name} in {well.well_name}: {fill:g} uL will not fit.")
