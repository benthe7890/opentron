"""OD600-driven liquid handling for the OT-2, in two modes.

Set MODE below to pick one:

  "normalise"    A plate already holds culture. Dilute every well down to one
                 common concentration by adding buffer.

  "coinfiltrate" An empty plate. Build a different combination of Agrobacterium
                 strains in each well, every strain at a defined OD600, topped
                 up with buffer to a fixed final volume.

Both modes start from the same measurement and share all the liquid handling.
Only the question differs, and it is the same conservation law either way:

    c = (od - BLANK_OD) * dilution        concentration behind a reading
    c1 * v1 = c2 * v2                     cells in = cells out

  normalise solves it for the buffer to add to a fixed volume of culture:
      dv = v1 * (c - c2) / c2 = (c - c2) / (c2 / v1)
  coinfiltrate solves it for the culture volume that lands in a fixed total:
      V_s = OD_target * V_FINAL_UL / c_s     buffer is then the remainder

ON UNIT CONVERSION. There is deliberately no OD-to-cells conversion factor
anywhere here, because a global one cancels out of both formulas: they depend
only on ratios of concentrations. Scaling every concentration by k leaves dv
and V_s identical, so converting to cells/mL would change the numbers printed
and never the volumes pipetted. Just keep NORM_C2_TARGET, or a strain target,
in the same unit as the readings.

What does NOT cancel is a difference between strains, so dilution and
cells_per_od are per-strain columns in coinfiltrate mode. Reading one culture
1:20 and another 1:10 while calling both 10 is a two-fold volume error.

Dry run, no robot, prints the whole plan:  python od600_normalisation.py
Simulate:        opentrons_simulate -L . od600_normalisation.py

One file holding both modes, with the shared parts written once rather than
split across modules, because the Opentrons App uploads a single .py and local
imports will not resolve there.
"""

import itertools
import random
from dataclasses import dataclass, field

from opentrons import protocol_api

MODE = "coinfiltrate"  # "normalise" or "coinfiltrate"


# ===========================================================================
# SETTINGS SHARED BY BOTH MODES
# ===========================================================================
BLANK_OD = 0.045  # OD600 of buffer or medium only, read on the same instrument

# Pipettes. Volumes below P20_MIN_UL are not trustworthy on either pipette, so
# a well needing one is reported rather than pipetted.
P20_MIN_UL = 1.0
P20_MAX_UL = 20.0
P300_MAX_UL = 300.0

# Plate: 4titude 2.2 mL deep well. The ceiling leaves headroom for mixing.
WELL_MAX_UL = 2000.0

# Buffer reservoir: 4titude 12-trough.
TROUGH_TOTAL_UL = 21000.0
TROUGH_DEAD_UL = 2000.0  # left behind, never available to the tip
BUFFER_TROUGHS = ["A1", "A2", "A3", "A4", "A5", "A6"]

# Mixing at the end. A fresh tip per well, so this is the expensive step.
MIX_AFTER = True
MIX_REPS = 6
MIX_FRACTION = 0.5  # of each well's final volume
MIX_MAX_UL = 200.0

# Heights. Every dispense happens above the liquid surface, so one tip can
# serve many wells without carrying one well's contents into the next.
TROUGH_ABOVE_BOTTOM_MM = 2
TUBE_ABOVE_BOTTOM_MM = 5
DISPENSE_BELOW_TOP_MM = 3
MIX_ABOVE_BOTTOM_MM = 2

# Deck slots.
SLOT_P300_TIPS = (1, 4)
SLOT_P20_TIPS = 5
SLOT_PLATE = 2
SLOT_RESERVOIR = 3
SLOT_TUBES = 6  # coinfiltrate mode only

PLATE_LABWARE = "4ti0136_96_wellplate_2200ul"
RESERVOIR_LABWARE = "4ti0131_12_reservoir_21000ul"
TUBE_LABWARE = "opentrons_15_tuberack_falcon_15ml_conical"

ROWS = "ABCDEFGH"
N_COLS = 12
PLATE_WELLS = [f"{row}{col + 1}" for col in range(N_COLS) for row in ROWS]


# ===========================================================================
# SETTINGS FOR MODE "normalise"
# ===========================================================================
NORM_DILUTION = 10  # how much each sample was diluted before being read
NORM_V1_UL = 500.0  # culture volume already sitting in every well

# Target concentration, in the same unit as the readings.
#   None      use the lowest concentration on the plate, so every well can
#             reach it
#   a number  use that value; wells already below it are reported, not pipetted
NORM_C2_TARGET = None

# True fills the plate with invented readings so the file runs out of the box.
# Set it False and paste the real plate into NORM_OD600_CSV before a robot run.
NORM_USE_DEMO_DATA = True
NORM_DEMO_SEED = 1
NORM_DEMO_OD_RANGE = (0.10, 0.20)

NORM_OD600_CSV = """
0.112,0.134,0.098,0.150,0.121,0.087,0.143,0.109,0.127,0.118,0.101,0.139
0.105,0.129,0.117,0.092,0.148,0.113,0.124,0.136,0.099,0.141,0.120,0.108
0.131,0.097,0.144,0.115,0.103,0.138,0.110,0.125,0.147,0.094,0.133,0.119
0.122,0.140,0.106,0.128,0.137,0.100,0.145,0.116,0.111,0.130,0.096,0.142
0.096,0.118,0.135,0.107,0.124,0.149,0.102,0.139,0.114,0.126,0.145,0.103
0.143,0.109,0.121,0.140,0.098,0.127,0.132,0.105,0.137,0.111,0.124,0.130
0.117,0.146,0.101,0.123,0.134,0.112,0.119,0.148,0.106,0.135,0.108,0.126
0.128,0.104,0.139,0.113,0.142,0.095,0.137,0.120,0.131,0.102,0.144,0.115
"""


# ===========================================================================
# SETTINGS FOR MODE "coinfiltrate"
# ===========================================================================
# Working volume per well, the same for every well. Bigger is more accurate,
# because every strain volume scales with it: a dense culture needing 0.85 uL
# at 200 uL needs a comfortable 4.3 uL at 1000 uL. Raise this first if wells
# get reported for volumes below P20_MIN_UL.
COINF_V_FINAL_UL = 1000.0

COINF_DEFAULT_DILUTION = 10  # for any strain that gives no dilution of its own

# One line per strain. Paste straight from the spreadsheet; blank lines and
# lines starting with # are ignored.
#
#   name, tube position, measured od600 [, dilution [, cells_per_od]]
#
#   dilution      defaults to COINF_DEFAULT_DILUTION. Set it per strain when
#                 the cultures were not all diluted the same before reading.
#   cells_per_od  relative cells per OD unit, 1.0 being the reference strain.
#                 Leave it at 1.0 unless a strain genuinely packs differently.
#                 Away from 1.0, targets become reference-strain OD units, so
#                 that strain's own measured OD in the well is its target
#                 divided by its cells_per_od.
COINF_STRAINS_CSV = """
# name, position, od600, dilution, cells_per_od
GUS,     A1, 1.80, 10
YFP,     A2, 0.90, 10
RFP,     A3, 1.45, 10
HAIRPIN, A4, 1.10, 10
TF1,     A5, 2.05, 20
TF2,     B1, 0.75,  5
p19,     B2, 2.40, 20
"""

# Where the per-well combinations come from.
#   "table"  COINF_COMBINATIONS_CSV below, pasted from your spreadsheet
#   "auto"   generate every combination of COINF_AUTO_SIZES strains
#
# "auto" is a demo so the file runs out of the box. Switch to "table" and paste
# the real layout before a robot run.
COINF_COMBINATIONS = "auto"

# How to read the numbers in COINF_COMBINATIONS_CSV.
#   "od"     each number is the OD600 that strain should reach in the well
#   "ratio"  each number is a relative part and total_od is the sum of all of
#            them, helper strains included. So
#                well, GUS, YFP, p19, total_od
#                A1,   1,   2,   1,   0.8
#            means GUS 0.2, YFP 0.4, p19 0.2. To hold a helper at a fixed OD
#            regardless of the others, use "od" and write it out.
COINF_TABLE_MODE = "od"

# The first line that is not a comment is the header, and must start with "well".
COINF_COMBINATIONS_CSV = """
well, GUS, YFP, RFP, p19
A1,   0.3,    ,    , 0.2
A2,      , 0.3,    , 0.2
A3,   0.3, 0.3,    , 0.2
A4,   0.2, 0.4, 0.2, 0.2
"""

COINF_AUTO_STRAINS = ["GUS", "YFP", "RFP", "HAIRPIN", "TF1", "TF2"]
COINF_AUTO_SIZES = (1, 2)  # singles and all pairs
COINF_AUTO_OD = 0.3  # each test strain at this OD in the mix
COINF_AUTO_ALWAYS = {"p19": 0.2}  # helper strain in every well, at this OD
COINF_AUTO_REPLICATES = 4  # repeat the set until the plate fills

# Culture tubes: 15 mL conical.
TUBE_TOTAL_UL = 15000.0
TUBE_DEAD_UL = 1000.0  # keeps the tip clear of the cone and any pellet


# Opentrons reads this dict statically, without running the file, so every
# value has to be a plain literal: no f-strings, no MODE interpolated in here.
metadata = {
    "protocolName": "OD600 liquid handling: normalise or co-infiltrate",
    "description": (
        "Dilute every well of a culture plate to one concentration, or build "
        "combinatorial Agrobacterium co-infiltration mixes at defined OD600. "
        "Set MODE at the top of the file."
    ),
}
requirements = {"robotType": "OT-2", "apiLevel": "2.26"}


# ===========================================================================
# THE PLAN
#
# Both modes produce the same thing: a list of WellPlan. Everything after the
# planning stage works on that list alone and does not care which mode built
# it, which is what lets the two protocols share their liquid handling.
# ===========================================================================
@dataclass
class WellPlan:
    """One well's finished recipe."""

    well: str  # e.g. "B7"
    buffer_ul: float  # buffer to add
    final_ul: float  # volume once everything is in, used to size the mix
    sources: dict = field(default_factory=dict)  # strain -> uL; empty when normalising
    targets: dict = field(default_factory=dict)  # strain -> true target OD


def concentration(od, dilution, cells_per_od=1.0):
    """Concentration behind a reading: blank off first, then undo the dilution."""
    return (od - BLANK_OD) * dilution * cells_per_od


def split_volume(total, max_per_move):
    """Split a volume into equal parts, none bigger than one tip load."""
    parts = int(max(-(-total // max_per_move), 1))
    return [total / parts] * parts


def csv_rows(text):
    """Pasted text to lists of trimmed fields, dropping blanks and # comments."""
    rows = []
    for line in text.strip().splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            rows.append([value.strip() for value in line.split(",")])
    return rows


def grid_lines(title, grid, number_format):
    """An 8 x 12 grid as rows of text, for the run log."""
    lines = [title, "   " + "".join(f"{col + 1:>8}" for col in range(N_COLS))]
    for row_letter, row in zip(ROWS, grid):
        lines.append(f"{row_letter}  " + "".join(number_format.format(v) for v in row))
    return lines


def strain_demand(plans):
    """Total uL drawn from each culture, most used first."""
    demand = {}
    for plan in plans:
        for name, volume in plan.sources.items():
            demand[name] = demand.get(name, 0.0) + volume
    return dict(sorted(demand.items(), key=lambda item: -item[1]))


# ===========================================================================
# MODE "normalise": one culture per well, add buffer until all match
# ===========================================================================
def normalise_read_plate():
    """The raw OD600 readings as an 8 x 12 grid."""
    if NORM_USE_DEMO_DATA:
        rng = random.Random(NORM_DEMO_SEED)
        low, high = NORM_DEMO_OD_RANGE
        return [[round(rng.uniform(low, high), 3) for _ in range(N_COLS)] for _ in ROWS]

    grid = [[float(value) for value in row] for row in csv_rows(NORM_OD600_CSV)]
    if len(grid) != len(ROWS) or any(len(row) != N_COLS for row in grid):
        raise ValueError("NORM_OD600_CSV must be 8 rows of 12 comma-separated values")
    return grid


def normalise_choose_c2(concentrations):
    """The common target: NORM_C2_TARGET, or the lowest well so all can reach it."""
    if NORM_C2_TARGET is not None:
        return NORM_C2_TARGET, "set manually"

    value, row, col = min(
        (value, row, col)
        for row, values in enumerate(concentrations)
        for col, value in enumerate(values)
    )
    if value <= 0:
        raise ValueError(
            f"The lowest well, {ROWS[row]}{col + 1}, is at {value:.3f}, not "
            "above zero. Check BLANK_OD, or set NORM_C2_TARGET to a number."
        )
    return value, f"lowest well, {ROWS[row]}{col + 1}"


def normalise_plan():
    """Returns (plans, skipped, report_lines)."""
    readings = normalise_read_plate()
    concentrations = [
        [concentration(od, NORM_DILUTION) for od in row] for row in readings
    ]
    c2, c2_source = normalise_choose_c2(concentrations)

    # dv = (c - c2) / y, with y = c2 / v1 constant across the plate.
    y = c2 / NORM_V1_UL
    volumes = [[(c - c2) / y for c in row] for row in concentrations]

    plans, skipped = [], []
    for row, row_letter in enumerate(ROWS):
        for col in range(N_COLS):
            well = f"{row_letter}{col + 1}"
            dv = volumes[row][col]

            if dv < 0:
                skipped.append(
                    (well, f"already below target, would need {dv:.1f} uL removed")
                )
            elif dv < P20_MIN_UL:
                skipped.append((well, "already at target"))
            elif NORM_V1_UL + dv > WELL_MAX_UL:
                skipped.append(
                    (
                        well,
                        f"needs {dv:.1f} uL, over the {WELL_MAX_UL:.0f} uL well "
                        "ceiling. Lower NORM_V1_UL or raise the target.",
                    )
                )
            else:
                plans.append(
                    WellPlan(well=well, buffer_ul=dv, final_ul=NORM_V1_UL + dv)
                )

    lines = [
        f"Target c2 = {c2:.4g} ({c2_source}); {NORM_V1_UL:.0f} uL culture per "
        f"well, dilution {NORM_DILUTION}, blank OD {BLANK_OD}."
    ]
    lines += grid_lines("Raw OD600", readings, "{:8.3f}")
    lines += grid_lines("Concentration", concentrations, "{:8.3f}")
    lines += grid_lines("Buffer to add, uL", volumes, "{:8.1f}")
    return plans, skipped, lines


# ===========================================================================
# MODE "coinfiltrate": many strains per well, each at its own target OD
# ===========================================================================
def coinf_read_strains():
    """Parse COINF_STRAINS_CSV into {name: {position, od, dilution, ..., c}}."""
    strains = {}
    for fields in csv_rows(COINF_STRAINS_CSV):
        if len(fields) < 3:
            raise ValueError(f"A strain line needs name, position, od600: {fields}")

        name, position, od = fields[0], fields[1], float(fields[2])
        dilution = (
            float(fields[3])
            if len(fields) > 3 and fields[3]
            else COINF_DEFAULT_DILUTION
        )
        cells_per_od = float(fields[4]) if len(fields) > 4 and fields[4] else 1.0

        if name in strains:
            raise ValueError(f"Strain {name} is listed twice")
        if dilution <= 0 or cells_per_od <= 0:
            raise ValueError(f"Strain {name}: dilution and cells_per_od must be > 0")

        c = concentration(od, dilution, cells_per_od)
        if c <= 0:
            raise ValueError(
                f"Strain {name} reads {od}, at or below the blank {BLANK_OD}. "
                "No volume of it can reach a target OD."
            )

        strains[name] = {
            "position": position,
            "od": od,
            "dilution": dilution,
            "cells_per_od": cells_per_od,
            "c": c,
        }

    if not strains:
        raise ValueError("No strains found in COINF_STRAINS_CSV")
    return strains


def ratio_to_od(well, parts, total_text):
    """Turn relative parts into true OD values summing to total_od.

    Everything downstream works in true ODs only, so this is the single place
    the ratio form exists.
    """
    if not total_text:
        raise ValueError(f"Well {well} is in ratio mode but has no total_od")
    total = float(total_text)
    if total <= 0:
        raise ValueError(f"Well {well} has total_od {total}, which must be > 0")

    share = sum(parts.values())
    entries = {name: total * part / share for name, part in parts.items()}
    if abs(sum(entries.values()) - total) > 1e-9:
        raise ValueError(
            f"Well {well}: converted ODs sum to {sum(entries.values())}, "
            f"not the requested total_od {total}"
        )
    return entries


def coinf_targets_from_table(strains):
    """Read the pasted layout as [(well, {strain: true target OD})]."""
    rows = csv_rows(COINF_COMBINATIONS_CSV)
    header = rows[0]
    if header[0].lower() != "well":
        raise ValueError("The header of COINF_COMBINATIONS_CSV must start with 'well'")
    if COINF_TABLE_MODE not in ("od", "ratio"):
        raise ValueError("COINF_TABLE_MODE must be 'od' or 'ratio'")

    names = header[1:]
    has_total = bool(names) and names[-1].lower() == "total_od"
    if has_total:
        names = names[:-1]
    for name in names:
        if name not in strains:
            raise ValueError(f"Column '{name}' is not a strain in COINF_STRAINS_CSV")

    layout = []
    for fields in rows[1:]:
        well = fields[0]
        if well not in PLATE_WELLS:
            raise ValueError(f"'{well}' is not a well on a 96-well plate")

        values = fields[1:] + [""] * (len(header) - len(fields))
        entries = {
            name: float(text)
            for name, text in zip(names, values)
            if text and float(text) != 0
        }
        if not entries:
            continue

        if COINF_TABLE_MODE == "ratio":
            entries = ratio_to_od(
                well, entries, values[len(names)] if has_total else ""
            )
        layout.append((well, entries))

    if not layout:
        raise ValueError("No wells found in COINF_COMBINATIONS_CSV")
    return layout


def coinf_targets_from_auto(strains):
    """Every combination of COINF_AUTO_SIZES strains, plus the helper."""
    for name in list(COINF_AUTO_STRAINS) + list(COINF_AUTO_ALWAYS):
        if name not in strains:
            raise ValueError(f"'{name}' is not a strain in COINF_STRAINS_CSV")

    combinations = []
    for size in COINF_AUTO_SIZES:
        for combination in itertools.combinations(COINF_AUTO_STRAINS, size):
            entries = {name: COINF_AUTO_OD for name in combination}
            entries.update(COINF_AUTO_ALWAYS)
            combinations.append(entries)

    layout = []
    for entries in combinations * COINF_AUTO_REPLICATES:
        if len(layout) == len(PLATE_WELLS):
            break
        layout.append((PLATE_WELLS[len(layout)], dict(entries)))
    return layout


def coinf_plan():
    """Returns (plans, skipped, report_lines, strains)."""
    strains = coinf_read_strains()
    if COINF_COMBINATIONS == "table":
        layout = coinf_targets_from_table(strains)
    elif COINF_COMBINATIONS == "auto":
        layout = coinf_targets_from_auto(strains)
    else:
        raise ValueError("COINF_COMBINATIONS must be 'table' or 'auto'")

    plans, skipped = [], []
    for well, targets in layout:
        # V_s = OD_target * V_final / c_s per strain; buffer is what is left.
        volumes = {
            name: target * COINF_V_FINAL_UL / strains[name]["c"]
            for name, target in targets.items()
        }
        culture_ul = sum(volumes.values())

        if culture_ul > COINF_V_FINAL_UL:
            worst = max(volumes, key=volumes.get)
            skipped.append(
                (
                    well,
                    f"strains need {culture_ul:.1f} uL, over the "
                    f"{COINF_V_FINAL_UL:.0f} uL final volume; {worst} alone "
                    f"wants {volumes[worst]:.1f} uL (culture too dilute at OD "
                    f"{strains[worst]['od']})",
                )
            )
            continue

        thin = {name: v for name, v in volumes.items() if v < P20_MIN_UL}
        if thin:
            detail = ", ".join(f"{name} {v:.2f} uL" for name, v in thin.items())
            skipped.append(
                (
                    well,
                    f"volume below the {P20_MIN_UL} uL minimum: {detail}. Raise "
                    "COINF_V_FINAL_UL or pre-dilute that culture.",
                )
            )
            continue

        plans.append(
            WellPlan(
                well=well,
                buffer_ul=COINF_V_FINAL_UL - culture_ul,
                final_ul=COINF_V_FINAL_UL,
                sources=volumes,
                targets=dict(targets),
            )
        )

    return plans, skipped, coinf_report(strains, plans), strains


def coinf_report(strains, plans):
    """The strain table and the per-well recipes, for the run log."""
    demand = strain_demand(plans)
    lines = [
        f"Final volume {COINF_V_FINAL_UL:.0f} uL per well, blank OD {BLANK_OD}.",
        "Strain           pos   od600  dil  cells/od  c        uL needed",
    ]
    for name, info in strains.items():
        lines.append(
            f"{name:<16} {info['position']:<5} {info['od']:<6.2f} "
            f"{info['dilution']:<4.0f} {info['cells_per_od']:<9.2f} "
            f"{info['c']:<8.2f} {demand.get(name, 0.0):>9.1f}"
        )
    if any(info["cells_per_od"] != 1.0 for info in strains.values()):
        lines.append(
            "cells_per_od is not 1.0 everywhere, so the targets below are in "
            "reference-strain OD units, not each strain's own measured OD."
        )

    # strain(target OD)=uL, so the true OD behind every volume is on show.
    lines.append("Well  total OD  buffer uL  strain(target OD)=uL")
    for plan in plans:
        recipe = ", ".join(
            f"{name}({plan.targets[name]:.3f})={plan.sources[name]:.1f}"
            for name in sorted(plan.sources)
        )
        lines.append(
            f"{plan.well:<5} {sum(plan.targets.values()):<9.3f} "
            f"{plan.buffer_ul:<10.1f} {recipe}"
        )
    return lines


# ===========================================================================
# PLANNING THE DECK, SHARED
# ===========================================================================
def plan_buffer_moves(plans):
    """Assign every buffer aspirate to a trough before the run starts.

    Returns (moves, fills): moves is [(well, uL, trough)] in run order, fills
    is {trough: uL that will be drawn from it}.

    Planning each aspirate rather than dividing the bulk total matters. A
    978 uL buffer volume becomes four aspirates of ~245 uL, and an aspirate
    that does not fit the trough in use has to come off the next one. Splitting
    only the total strands an aspirate-sized remainder in every trough, and the
    run then meets an empty trough partway through.
    """
    usable = TROUGH_TOTAL_UL - TROUGH_DEAD_UL
    moves, fills = [], {}
    index = 0

    for plan in plans:
        if plan.buffer_ul < P20_MIN_UL:
            continue  # already within a microlitre of its final volume

        for part in split_volume(plan.buffer_ul, P300_MAX_UL):
            while fills.get(BUFFER_TROUGHS[index], 0.0) + part > usable:
                index += 1
                if index == len(BUFFER_TROUGHS):
                    total = sum(p.buffer_ul for p in plans)
                    raise ValueError(
                        f"Need {total:.0f} uL buffer, more than "
                        f"{len(BUFFER_TROUGHS)} troughs hold "
                        f"({usable * len(BUFFER_TROUGHS):.0f} uL usable). Add "
                        "troughs to BUFFER_TROUGHS or build fewer wells."
                    )
            trough = BUFFER_TROUGHS[index]
            fills[trough] = fills.get(trough, 0.0) + part
            moves.append((plan.well, part, trough))

    return moves, fills


def deck_fill_lines(plans, strains, trough_fills):
    """What to put on the deck, and a check that it fits."""
    lines = [
        f"Buffer needed: {sum(p.buffer_ul for p in plans):.0f} uL across "
        f"{len(plans)} wells."
    ]
    for trough, volume in trough_fills.items():
        lines.append(
            f"  trough {trough}: fill with {volume + TROUGH_DEAD_UL:.0f} uL buffer"
        )

    for name, volume in strain_demand(plans).items():
        needed = volume + TUBE_DEAD_UL
        if needed > TUBE_TOTAL_UL:
            raise ValueError(
                f"Strain {name} needs {needed:.0f} uL including dead volume, "
                f"more than one {TUBE_TOTAL_UL:.0f} uL tube holds. Split it "
                "across tubes or build fewer wells."
            )
        lines.append(
            f"  tube {strains[name]['position']} ({name}): at least "
            f"{needed:.0f} uL of culture"
        )
    return lines


def build_plan():
    """Run the chosen mode's planner. Returns (plans, skipped, lines, strains)."""
    if MODE == "normalise":
        plans, skipped, lines = normalise_plan()
        strains = {}
    elif MODE == "coinfiltrate":
        plans, skipped, lines, strains = coinf_plan()
    else:
        raise ValueError("MODE must be 'normalise' or 'coinfiltrate'")

    lines.append(f"{len(plans)} wells to build, {len(skipped)} left alone.")
    lines += [f"  skip {well}: {reason}" for well, reason in skipped]
    return plans, skipped, lines, strains


# ===========================================================================
# LIQUID HANDLING, SHARED
#
# Order of work, and why:
#   1. buffer into every well, one tip
#   2. then each strain in turn, one tip per strain
#   3. then mix, a fresh tip per well
# Buffer goes first so that when a strain's tip arrives the well holds nothing
# but buffer. Every dispense is above the liquid surface, so a tip never
# touches a mix and can serve all of its wells. Eight strains therefore cost
# nine tips for the additions rather than one tip per well.
# ===========================================================================
def dispense_buffer(protocol, p300, plate, reservoir, moves):
    """Step 1: buffer into every well, following the planned moves."""
    if not moves:
        return

    protocol.comment(f"Adding buffer to {len({well for well, _, _ in moves})} wells")
    p300.pick_up_tip()
    for well, volume, trough in moves:
        target = plate[well]
        p300.aspirate(volume, reservoir[trough].bottom(TROUGH_ABOVE_BOTTOM_MM))
        p300.dispense(volume, target.top(-DISPENSE_BELOW_TOP_MM))
        p300.blow_out(target.top(-DISPENSE_BELOW_TOP_MM))
    p300.drop_tip()


def dispense_strains(protocol, p20, p300, plate, tubes, plans, strains):
    """Step 2: one strain at a time, one tip per strain and pipette."""
    for name in strain_demand(plans):
        jobs = [(plan.well, plan.sources[name]) for plan in plans if name in plan.sources]
        source = tubes[strains[name]["position"]]
        protocol.comment(f"Adding {name} to {len(jobs)} wells")

        for pipette, max_move in ((p20, P20_MAX_UL), (p300, P300_MAX_UL)):
            wants_p20 = pipette is p20
            batch = [job for job in jobs if (job[1] <= P20_MAX_UL) == wants_p20]
            if not batch:
                continue

            pipette.pick_up_tip()
            for well, volume in batch:
                target = plate[well]
                for part in split_volume(volume, max_move):
                    pipette.aspirate(part, source.bottom(TUBE_ABOVE_BOTTOM_MM))
                    pipette.touch_tip(source)  # no drop left on the tip's outside
                    pipette.dispense(part, target.top(-DISPENSE_BELOW_TOP_MM))
                    pipette.blow_out(target.top(-DISPENSE_BELOW_TOP_MM))
            pipette.drop_tip()


def mix_wells(protocol, p300, plate, plans):
    """Step 3: mix each well, fresh tip per well."""
    protocol.comment(f"Mixing {len(plans)} wells")
    for plan in plans:
        target = plate[plan.well]
        p300.pick_up_tip()
        p300.mix(
            MIX_REPS,
            min(MIX_MAX_UL, MIX_FRACTION * plan.final_ul),
            target.bottom(MIX_ABOVE_BOTTOM_MM),
        )
        p300.blow_out(target.top(-DISPENSE_BELOW_TOP_MM))
        p300.drop_tip()


def load_deck(protocol, plans, strains, trough_fills):
    """Put the labware on the deck and declare what is in it."""
    p300_tips = [
        protocol.load_labware("opentrons_96_tiprack_300ul", slot)
        for slot in SLOT_P300_TIPS
    ]
    p20_tips = [protocol.load_labware("opentrons_96_tiprack_20ul", SLOT_P20_TIPS)]
    plate = protocol.load_labware(PLATE_LABWARE, SLOT_PLATE)
    reservoir = protocol.load_labware(RESERVOIR_LABWARE, SLOT_RESERVOIR)
    tubes = protocol.load_labware(TUBE_LABWARE, SLOT_TUBES) if strains else None

    p300 = protocol.load_instrument("p300_single_gen2", "left", tip_racks=p300_tips)
    p20 = protocol.load_instrument("p20_single_gen2", "right", tip_racks=p20_tips)

    buffer_liquid = protocol.define_liquid(
        name="Buffer",
        description="Infiltration buffer, or fresh medium when normalising",
        display_color="#4A90E2",
    )
    for trough, volume in trough_fills.items():
        reservoir[trough].load_liquid(
            liquid=buffer_liquid, volume=volume + TROUGH_DEAD_UL
        )

    if strains:
        for name, volume in strain_demand(plans).items():
            culture = protocol.define_liquid(
                name=f"{name} culture",
                description=(
                    f"Agrobacterium {name}, read at OD600 {strains[name]['od']}"
                ),
                display_color="#C8A951",
            )
            tubes[strains[name]["position"]].load_liquid(
                liquid=culture, volume=volume + TUBE_DEAD_UL
            )
    else:
        culture = protocol.define_liquid(
            name="Culture",
            description="Unnormalised, already in the plate",
            display_color="#C8A951",
        )
        for well in plate.wells():
            well.load_liquid(liquid=culture, volume=NORM_V1_UL)

    return plate, reservoir, tubes, p20, p300


# ===========================================================================
# ENTRY POINTS
# ===========================================================================
def run(protocol: protocol_api.ProtocolContext):
    plans, skipped, lines, strains = build_plan()
    if not plans:
        raise ValueError(
            "No wells can be built. The reasons are listed above; raising the "
            "final volume or lowering the target usually fixes it."
        )

    buffer_moves, trough_fills = plan_buffer_moves(plans)
    for line in lines + deck_fill_lines(plans, strains, trough_fills):
        protocol.comment(line)

    plate, reservoir, tubes, p20, p300 = load_deck(
        protocol, plans, strains, trough_fills
    )

    dispense_buffer(protocol, p300, plate, reservoir, buffer_moves)
    if strains:
        dispense_strains(protocol, p20, p300, plate, tubes, plans, strains)
    if MIX_AFTER:
        mix_wells(protocol, p300, plate, plans)

    protocol.comment(
        f"Done, mode {MODE}. {len(plans)} wells built, {len(skipped)} left alone."
    )


if __name__ == "__main__":
    well_plans, _, report_lines, strain_table = build_plan()
    _, planned_fills = plan_buffer_moves(well_plans)
    for text in report_lines + [""] + deck_fill_lines(
        well_plans, strain_table, planned_fills
    ):
        print(text)
