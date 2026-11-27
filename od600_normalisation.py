"""OD600 normalisation: dilute every culture well to the same concentration c2.

Maths (all matrices are 8 rows x 12 columns, one entry per plate well):

    n_ij   raw OD600 read for well (i, j)
    c_ij   = (n_ij - blank) * DILUTION_FACTOR * CONVERSION_FACTOR
    c2_ij  = c2 everywhere (the target matrix). c2 is C2_TARGET if set,
             otherwise the lowest c_ij on the plate.
    y      = c2 / V1_UL                 (constant)
    dv_ij  = (c_ij - c2_ij) / y         (uL of buffer to add to well (i, j))

This is c1 * v1 = c2 * (v1 + dv) rearranged:
    dv = v1 * (c1 - c2) / c2 = (c1 - c2) / (c2 / v1)

Once dv_ij is known the robot:
    1. Checks each well: below target (dv < 0, cannot be diluted up), already
       at target (dv too small to pipette) or would overflow (v1 + dv too big).
       Those wells get no buffer and are listed in the run log.
    2. Checks the total buffer against the reservoir troughs.
    3. Adds buffer to every other well from above the liquid. One tip per
       pipette is enough because the tip never touches the culture. The P20
       handles volumes up to 20 uL and the P300 the rest. Volumes above 300 uL
       go in as several equal dispenses.
    4. Mixes each well it diluted, with a fresh P300 tip per well (optional).

Run `python od600_normalisation.py` to print the matrices without the robot.
Simulate with: opentrons_simulate -L . od600_normalisation.py
"""

import random

from opentrons import protocol_api

metadata = {
    "protocolName": "OD600 Normalisation to Target Concentration",
    "description": (
        "Converts a 96-well OD600 read into concentrations, computes the buffer "
        "volume each well needs to reach c2, then dispenses and mixes."
    ),
}
requirements = {"robotType": "OT-2", "apiLevel": "2.26"}

# ---------------------------------------------------------------------------
# Inputs. Change these for each run.
# ---------------------------------------------------------------------------
BLANK_OD = 0.045  # OD600 of medium only, read on the same plate reader
DILUTION_FACTOR = 10  # sample was diluted this much before it was read
# Turns blank-corrected OD into your concentration unit. Leave at 1 to work in
# OD units, or use e.g. 8e8 to work in cells/mL (calibrate for your strain).
CONVERSION_FACTOR = 1.0
# Target concentration, same unit as c_ij.
# None: use the lowest c_ij on the plate, so every well can reach it.
# A number (e.g. 0.5): use that value; wells already below it are skipped.
C2_TARGET = None
V1_UL = 500  # culture volume currently in each well, uL

# True: use random OD values (for trying the protocol out).
# False: use OD600_CSV below, pasted from the plate reader (rows A-H, cols 1-12).
USE_RANDOM_DEMO_DATA = True
RANDOM_SEED = 1
RANDOM_OD_RANGE = (0.10, 0.20)

OD600_CSV = """
0.112,0.134,0.098,0.150,0.121,0.087,0.143,0.109,0.127,0.118,0.101,0.139
0.105,0.129,0.117,0.092,0.148,0.113,0.124,0.136,0.099,0.141,0.120,0.108
0.131,0.097,0.144,0.115,0.103,0.138,0.110,0.125,0.147,0.094,0.133,0.119
0.122,0.140,0.106,0.128,0.137,0.100,0.145,0.116,0.111,0.130,0.096,0.142
0.096,0.118,0.135,0.107,0.124,0.149,0.102,0.139,0.114,0.126,0.145,0.103
0.143,0.109,0.121,0.140,0.098,0.127,0.132,0.105,0.137,0.111,0.124,0.130
0.117,0.146,0.101,0.123,0.134,0.112,0.119,0.148,0.106,0.135,0.108,0.126
0.128,0.104,0.139,0.113,0.142,0.095,0.137,0.120,0.131,0.102,0.144,0.115
"""

# ---------------------------------------------------------------------------
# Liquid handling settings
# ---------------------------------------------------------------------------
WELL_MAX_UL = 2000  # 4titude 2.2 mL plate, kept below 2200 uL for headroom
MIN_ADD_UL = 1.0  # below this, the well is treated as already at target
P20_MAX_UL = 20
P300_MAX_UL = 300
TROUGH_USABLE_UL = 19000  # per 21 mL trough, leaving dead volume
BUFFER_TROUGHS = ["A1", "A2", "A3", "A4"]  # used in this order as each empties
MIX_AFTER = True
MIX_REPS = 5
MIX_MAX_UL = 250

SOURCE_ABOVE_BOTTOM_MM = 1
DISPENSE_BELOW_TOP_MM = 2  # dispense from above the liquid
MIX_ABOVE_BOTTOM_MM = 2

ROWS = "ABCDEFGH"
N_COLS = 12


# ---------------------------------------------------------------------------
# Matrix maths (plain Python lists so it runs on any robot software version)
# ---------------------------------------------------------------------------
def load_od_matrix():
    """Return n_ij as an 8 x 12 list of lists."""
    if USE_RANDOM_DEMO_DATA:
        rng = random.Random(RANDOM_SEED)
        low, high = RANDOM_OD_RANGE
        return [
            [round(rng.uniform(low, high), 3) for _ in range(N_COLS)]
            for _ in ROWS
        ]
    rows = [line for line in OD600_CSV.strip().splitlines() if line.strip()]
    matrix = [[float(value) for value in line.split(",")] for line in rows]
    if len(matrix) != len(ROWS) or any(len(row) != N_COLS for row in matrix):
        raise ValueError("OD600_CSV must be 8 rows of 12 comma-separated values")
    return matrix


def full_matrix(value):
    """Matrix with the same value in every well, e.g. c2_ij."""
    return [[value] * N_COLS for _ in ROWS]


def subtract(a, b):
    return [[x - y for x, y in zip(row_a, row_b)] for row_a, row_b in zip(a, b)]


def scale(a, factor):
    return [[x * factor for x in row] for row in a]


def compute_matrices():
    n = load_od_matrix()
    c = scale(subtract(n, full_matrix(BLANK_OD)), DILUTION_FACTOR * CONVERSION_FACTOR)
    c2_value = choose_c2(c)
    c2 = full_matrix(c2_value)
    y = c2_value / V1_UL
    dv = scale(subtract(c, c2), 1 / y)
    return n, c, c2_value, dv


def choose_c2(c):
    """Return C2_TARGET if set, otherwise the lowest concentration on the plate."""
    if C2_TARGET is not None:
        c2_value = C2_TARGET
        source = "set manually"
    else:
        c2_value, i, j = min(
            (value, i, j) for i, row in enumerate(c) for j, value in enumerate(row)
        )
        source = f"lowest well, {ROWS[i]}{j + 1}"
    if c2_value <= 0:
        raise ValueError(
            f"c2 = {c2_value:.3f} ({source}) is not above zero, so no dilution "
            "can reach it. Check BLANK_OD, or set C2_TARGET to a number."
        )
    return c2_value


def plan_additions(dv):
    """Decide what each well gets. Returns (additions, skipped).

    additions: list of (well_name, uL)
    skipped:   list of (well_name, reason)
    """
    additions, skipped = [], []
    for i, row in enumerate(ROWS):
        for j in range(N_COLS):
            well = f"{row}{j + 1}"
            vol = dv[i][j]
            if vol < 0:
                skipped.append((well, f"below target, would need {vol:.1f} uL"))
            elif vol < MIN_ADD_UL:
                skipped.append((well, "already at target"))
            elif V1_UL + vol > WELL_MAX_UL:
                skipped.append(
                    (well, f"needs {vol:.1f} uL, over the {WELL_MAX_UL} uL well limit")
                )
            else:
                additions.append((well, round(vol, 1)))
    return additions, skipped


def format_matrix(name, matrix, fmt="{:8.3f}"):
    header = " " * 3 + "".join(f"{j + 1:>8}" for j in range(N_COLS))
    lines = [name, header]
    for row, values in zip(ROWS, matrix):
        lines.append(f"{row}  " + "".join(fmt.format(v) for v in values))
    return lines


def split_volume(total, max_per_move):
    """Split a volume into equal parts no bigger than one tip load."""
    parts = -(-total // max_per_move)  # ceiling division
    parts = int(max(parts, 1))
    return [total / parts] * parts


# ---------------------------------------------------------------------------
# Protocol
# ---------------------------------------------------------------------------
def run(protocol: protocol_api.ProtocolContext):
    n, c, c2_value, dv = compute_matrices()
    additions, skipped = plan_additions(dv)
    mode = "set manually" if C2_TARGET is not None else "lowest concentration on plate"
    protocol.comment(f"c2 = {c2_value:.4g} ({mode})")

    for line in format_matrix("n_ij (raw OD600)", n):
        protocol.comment(line)
    for line in format_matrix("c_ij (concentration)", c):
        protocol.comment(line)
    for line in format_matrix("dv_ij (uL buffer to add)", dv, "{:8.1f}"):
        protocol.comment(line)
    for well, reason in skipped:
        protocol.comment(f"Skipping {well}: {reason}")

    total_buffer = sum(vol for _, vol in additions)
    protocol.comment(
        f"Adding buffer to {len(additions)} wells, {total_buffer:.0f} uL in total."
    )

    # Plan every move up front: which pipette, which trough, how much.
    # A trough is used until the next move would not fit, then the next one.
    trough_used = {name: 0.0 for name in BUFFER_TROUGHS}
    moves = {"p20": [], "p300": []}
    trough_index = 0
    for well_name, volume in additions:
        key, max_move = ("p20", P20_MAX_UL) if volume <= P20_MAX_UL else ("p300", P300_MAX_UL)
        for part in split_volume(volume, max_move):
            while trough_used[BUFFER_TROUGHS[trough_index]] + part > TROUGH_USABLE_UL:
                trough_index += 1
                if trough_index == len(BUFFER_TROUGHS):
                    raise ValueError(
                        f"Need {total_buffer:.0f} uL buffer, more than "
                        f"{len(BUFFER_TROUGHS)} troughs hold. Add troughs to "
                        "BUFFER_TROUGHS or lower the number of wells."
                    )
            trough = BUFFER_TROUGHS[trough_index]
            trough_used[trough] += part
            moves[key].append((well_name, part, trough))

    # Deck. The 4titude definitions are the JSON files in this folder.
    p300_tips = [
        protocol.load_labware("opentrons_96_tiprack_300ul", slot) for slot in (1, 4)
    ]
    p20_tips = [protocol.load_labware("opentrons_96_tiprack_20ul", 5)]
    plate = protocol.load_labware("4ti0136_96_wellplate_2200ul", 2)
    reservoir = protocol.load_labware("4ti0131_12_reservoir_21000ul", 3)
    p300 = protocol.load_instrument("p300_single_gen2", "left", tip_racks=p300_tips)
    p20 = protocol.load_instrument("p20_single_gen2", "right", tip_racks=p20_tips)

    buffer = protocol.define_liquid(
        name="Buffer / fresh medium",
        description="Diluent used to bring each well down to c2",
        display_color="#4A90E2",
    )
    culture = protocol.define_liquid(
        name="Bacterial culture", description="Unnormalised", display_color="#C8A951"
    )
    for well in plate.wells():
        well.load_liquid(liquid=culture, volume=V1_UL)

    # Fill each trough with what the plan draws from it, plus dead volume.
    dead_ul = 21000 - TROUGH_USABLE_UL
    for name, used in trough_used.items():
        if used > 0:
            reservoir[name].load_liquid(liquid=buffer, volume=used + dead_ul)
            protocol.comment(f"Fill trough {name} with {used + dead_ul:.0f} uL buffer")

    # Step 3: add buffer from above the liquid. One tip per pipette.
    for pipette, jobs in ((p20, moves["p20"]), (p300, moves["p300"])):
        if not jobs:
            continue
        pipette.pick_up_tip()
        for well_name, part, trough in jobs:
            target = plate[well_name]
            pipette.aspirate(part, reservoir[trough].bottom(SOURCE_ABOVE_BOTTOM_MM))
            pipette.dispense(part, target.top(-DISPENSE_BELOW_TOP_MM))
            pipette.blow_out(target.top(-DISPENSE_BELOW_TOP_MM))
        pipette.drop_tip()

    # Step 4: mix each diluted well with a fresh tip.
    if MIX_AFTER:
        for well_name, volume in additions:
            mix_ul = min(MIX_MAX_UL, 0.5 * (V1_UL + volume))
            target = plate[well_name]
            p300.pick_up_tip()
            p300.mix(MIX_REPS, mix_ul, target.bottom(MIX_ABOVE_BOTTOM_MM))
            p300.blow_out(target.top(-DISPENSE_BELOW_TOP_MM))
            p300.drop_tip()

    protocol.comment(
        f"Done. {len(additions)} wells normalised to c2 = {c2_value:.4g}; "
        f"{len(skipped)} wells skipped (see above)."
    )


if __name__ == "__main__":
    n_matrix, c_matrix, c2_used, dv_matrix = compute_matrices()
    print(f"c2 = {c2_used:.4g} ({'set manually' if C2_TARGET is not None else 'lowest concentration on plate'})\n")
    for text in (
        format_matrix("n_ij (raw OD600)", n_matrix)
        + [""]
        + format_matrix("c_ij (concentration)", c_matrix)
        + [""]
        + format_matrix("dv_ij (uL buffer to add)", dv_matrix, "{:8.1f}")
    ):
        print(text)
    planned, not_done = plan_additions(dv_matrix)
    print(f"\n{len(planned)} wells to dilute, {sum(v for _, v in planned):.0f} uL buffer")
    for name, why in not_done:
        print(f"Skip {name}: {why}")
