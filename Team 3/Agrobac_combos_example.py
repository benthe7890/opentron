"""24 combinations, with 19 stocks standing in for the strains (denoted as STOCK in this protocol).

Buffer goes in first with one P1000 tip. Then each stock goes in by P300, one tip
per stock, from rim height so that it never touches what is in the tubes.
The tubes are not mixed: cap and invert them by hand.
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
                   "24-44 uL each, topped with 1357-1416 uL of buffer in 36 "
                   "trips. 19 P300 tips, 1 P1000 tip. Expected "
                   "485/520 and 570/633 readings are in "
                   "expected_readings_24_pure.csv.",
}
requirements = {"robotType": "OT-2", "apiLevel": "2.26"}


# ---- What to make -----------------------------------------------------------

# Importing this file in the Opentrons app copies both CSVs from the PC to the
# OT-2, which must be on and connected. ROBOT_IP is under Robot settings > Networking.
SOURCES_CSV = r"C:\Users\bf323\Downloads\source_example.csv"  # what is in each source well
RECIPES_CSV = r"C:\Users\bf323\Downloads\recipes_example.csv"  # uL of each source per tube
ROBOT_IP = "ROBOT_IP_ADDRESS"
ROBOT_FOLDER = "/var/lib/jupyter/notebooks"
CSV_VERSION = 1  # add 1 after changing a CSV, then import again

BUFFER = ("B4", 40000)  # well in the Falcon rack, starting uL


# ---- Deck -------------------------------------------------------------------

TUBES = ("opentrons_24_tuberack_eppendorf_2ml_safelock_snapcap", 2)
RESERVOIR = ("ritter430010066_24_wellplate_10000ul", 3)  # P1000 cannot reach all of slot 3
BUFFER_RACK = ("opentrons_10_tuberack_falcon_4x50ml_6x15ml_conical", 5)
TIPS = ("opentrons_96_tiprack_300ul", 1)
BUFFER_TIPS = ("opentrons_96_tiprack_1000ul", 4)
PIPETTE = ("p300_single_gen2", "right")        # stocks
BUFFER_PIPETTE = ("p1000_single_gen2", "left")  # buffer


# ---- How to move ------------------------------------------------------------

# Flow rates in uL/s; pairs are (aspirate, dispense).
BUFFER_RATES = (400, 500)
MIX_RATES = (150, 300)     # slow draw for accuracy, fast push so no drop hangs
STIR_FLOW = 60
BLOW_OUT = 100

# Speeds in mm/s.
TRAVEL_SPEED = 700
WITHDRAW_SPEED = 150      # rising out of the liquid
TOUCH_SPEED = 100

# Heights in mm above the floor of the well or tube.
DRAW_HEIGHT = 2
DISPENSE_HEIGHT = 39.1   # stocks: 39.1 is the tube's rim; must stay above the liquid
BUFFER_DRAW_HEIGHT = 10   # must stay below the buffer surface
BUFFER_DISPENSE_HEIGHT = 20
EXIT_DEPTH = 2           # mm below the rim, for blow-out and touch tip

PAUSE_SECONDS = 0.5
BUFFER_OVERDRAW = 50        # extra uL drawn on a shared buffer trip, then returned
STOCK_BUFFER = 40          # extra uL drawn for a shared stock tip, then returned
STOCK_PUSH_BACK = 20       # uL of that buffer returned before the first tube, because the
                         # first dispense is the least accurate; keep below STOCK_BUFFER
STOCK_AIR_GAP = 10         # uL of air drawn after the stock and after each tube, against
                         # drips; leaves 250 of the 300 uL tip to share between tubes
STOCK_MIX = (3, 200)     # stir a source before each draw: times, uL (0 times = never)


# ---- Protocol ---------------------------------------------------------------

def run(protocol):
    if os.name == "nt":  # on the PC, not the OT-2
        upload(SOURCES_CSV)
        upload(RECIPES_CSV)
    protocol.comment(f"CSV version {CSV_VERSION}")

    tubes = protocol.load_labware(*TUBES)
    reservoir = protocol.load_labware(*RESERVOIR)
    buffer = protocol.load_labware(*BUFFER_RACK)[BUFFER[0]]
    p300 = protocol.load_instrument(*PIPETTE, tip_racks=[protocol.load_labware(*TIPS)])
    p1000 = protocol.load_instrument(*BUFFER_PIPETTE,
                                     tip_racks=[protocol.load_labware(*BUFFER_TIPS)])

    def set_rates(pipette, aspirate, dispense):
        pipette.flow_rate.aspirate = aspirate
        pipette.flow_rate.dispense = dispense

    for pipette, rates in ((p1000, BUFFER_RATES), (p300, MIX_RATES)):
        pipette.default_speed = TRAVEL_SPEED
        set_rates(pipette, *rates)
        pipette.flow_rate.blow_out = BLOW_OUT

    # Check everything before any liquid moves.
    sources = {row["mix"]: (reservoir[row["well"]], float(row["fill"]))
               for row in read(SOURCES_CSV)}
    recipes = read_recipes(sources, tubes, p300, p1000)
    stock_trips = {mix: list(trips([(tubes[tube], recipe[mix])
                                  for tube, recipe in recipes.items() if mix in recipe],
                                 p300.max_volume - STOCK_AIR_GAP, STOCK_BUFFER,
                                 p300.min_volume))
                 for mix in sources}
    check_sources_are_enough(sources, recipes, buffer, BUFFER[1])
    for tube, recipe in recipes.items():
        protocol.comment(f"{tube}: " + ", ".join(f"{uL:g} uL {liquid}"
                                                 for liquid, uL in recipe.items()))

    def pause():
        protocol.delay(seconds=PAUSE_SECONDS)

    def leave(pipette, well, blow_out=False, wipe=True):
        """Rise to just below the rim, blow out if asked, then touch tip.

        Buffer skips the slow rise and the touch: its tip never meets stock.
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

    def give(pipette, tube, volume, height, blow_out):
        pipette.dispense(volume, tube.bottom(height), push_out=0)
        pause()
        leave(pipette, tube, blow_out, wipe=False)

    # Buffer first, while the tubes are empty, so one tip is enough.
    doses = [(tubes[tube], recipe["buffer"]) for tube, recipe in recipes.items()
             if "buffer" in recipe]
    p1000.pick_up_tip()
    for trip in trips(doses, p1000.max_volume, BUFFER_OVERDRAW, p1000.min_volume):
        shared = len(trip) > 1
        draw(p1000, buffer, drawn(trip, BUFFER_OVERDRAW), BUFFER_DRAW_HEIGHT, wipe=False)
        for tube, uL in trip:
            give(p1000, tube, uL, BUFFER_DISPENSE_HEIGHT, blow_out=not shared)
        if shared:
            p1000.blow_out(buffer.top(-EXIT_DEPTH))
    p1000.drop_tip()

    # Then one stock at a time, with one tip per stock. DISPENSE_HEIGHT keeps the
    # tip clear of the liquid, so it can go from tube to tube and back for more.
    for mix, (well, _) in sources.items():
        if not stock_trips[mix]:
            continue
        p300.pick_up_tip()
        for trip in stock_trips[mix]:
            if STOCK_MIX[0]:
                set_rates(p300, STIR_FLOW, STIR_FLOW)
                p300.mix(*STOCK_MIX, well.bottom(DRAW_HEIGHT))
                set_rates(p300, *MIX_RATES)
            shared = len(trip) > 1
            draw(p300, well, drawn(trip, STOCK_BUFFER), DRAW_HEIGHT)
            p300.aspirate(STOCK_AIR_GAP, well.top())
            doses = [(tube.bottom(DISPENSE_HEIGHT), uL) for tube, uL in trip]
            if shared:
                doses.insert(0, (well.top(), STOCK_PUSH_BACK))
            for spot, uL in doses:
                p300.dispense(STOCK_AIR_GAP + uL, spot, push_out=0)  # air, then stock
                pause()
                if shared:
                    p300.aspirate(STOCK_AIR_GAP, spot)
                else:  # no buffer in the tip, so empty it fully
                    p300.blow_out(spot)
            if shared:  # the rest of the buffer goes back to its own well
                p300.blow_out(well.top(-EXIT_DEPTH))
        p300.drop_tip()

    protocol.comment("Done. The tubes are NOT mixed. Cap each one and invert it "
                     "5-6 times before reading it.")


def trips(doses, tip, buffer, smallest):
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


def drawn(trip, buffer):
    """uL to draw for a trip: a shared one carries the buffer as well."""
    return sum(uL for _, uL in trip) + (buffer if len(trip) > 1 else 0)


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
    """{tube: {"buffer": uL, mix: uL, ...}}, leaving out zeros."""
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
        buffer = final - sum(mixes.values())
        recipes[tube] = {"buffer": buffer, **mixes} if buffer > 0 else mixes

        if buffer < 0:
            raise ValueError(f"{tube}: the doses add up to {-buffer:g} uL more "
                             f"than its {final:g} uL.")
        if 0 < buffer < p1000.min_volume:
            raise ValueError(f"{tube}: {buffer:g} uL of buffer is under the "
                             f"P1000's {p1000.min_volume} uL.")
        for mix, uL in mixes.items():
            if not p300.min_volume <= uL <= p300.max_volume:
                raise ValueError(f"{tube}: {uL:g} uL of {mix} is outside "
                                 f"{p300.min_volume}-{p300.max_volume} uL.")
    return recipes


def check_sources_are_enough(sources, recipes, buffer, buffer_fill):
    """Every source must still cover the tip at its last draw."""
    stir = STOCK_MIX[1] if STOCK_MIX[0] else 0
    jobs = [(mix, well, fill, sum(r.get(mix, 0) for r in recipes.values()) + STOCK_BUFFER,
             DRAW_HEIGHT, stir)
            for mix, (well, fill) in sources.items()]
    jobs.append(("buffer", buffer, buffer_fill,
                 sum(r.get("buffer", 0) for r in recipes.values()), BUFFER_DRAW_HEIGHT, 0))
    for name, well, fill, needed, height, stir in jobs:
        area = well.length * well.width if well.diameter is None else 3.142 * (well.diameter / 2) ** 2
        least = needed + stir + (height + 0.5) * area
        if fill < least:
            raise ValueError(f"{name} in {well.well_name}: {fill:g} uL is not enough. It needs "
                             f"{needed:g} uL, plus a {stir:g} uL stir, and must still cover the "
                             f"tip at {height} mm. Start with at least {least:.0f} uL.")
        if fill > well.max_volume:
            raise ValueError(f"{name} in {well.well_name}: {fill:g} uL will not fit.")
