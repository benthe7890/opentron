"""Combinatorial Agrobacterium co-infiltration mixes on the OT-2.

Each well gets a different combination of strains, every strain at a defined
OD600 in the final mix, topped up with infiltration buffer to a fixed volume.

Maths. For strain s going into well w:

    c_s    = (od_s - BLANK_OD) * DILUTION_FACTOR     measured culture strength
    V_s,w  = OD_target,s,w * V_FINAL_UL / c_s        volume of that culture
    V_buf,w = V_FINAL_UL - sum_s V_s,w               buffer is the remainder

This is cell conservation: the cells pipetted in, V_s * c_s, sit in V_FINAL_UL
of liquid, so the strain's concentration in the well is V_s * c_s / V_FINAL.
Setting that equal to the target and solving for V_s gives the line above.

Note this is NOT the dv_ij formula in od600_normalisation.py. There the well
already holds a fixed volume of culture and the final volume is unknown. Here
the final volume is fixed and the culture volume is unknown. Same conservation
law, different unknown, and the buffer here is a plain subtraction.

A well is impossible when sum_s V_s,w > V_FINAL_UL, i.e. when a culture is too
dilute to reach its target. Those wells are skipped and listed, never part-made.

Order on the deck: buffer into every well first with one tip, then each strain
in turn with one tip per strain, dispensed from above the liquid so the tip
never touches a mix. That is why buffer goes first. Eight strains then cost
nine tips for the additions rather than one per well.

Run `python agro_coinfiltration_mix.py` to print the plan without the robot.
Simulate with: opentrons_simulate -L . agro_coinfiltration_mix.py

Kept self-contained, with some logic shared with od600_normalisation.py, because
the Opentrons App uploads a single file and local imports will not resolve.
"""

import itertools

from opentrons import protocol_api

metadata = {
    "protocolName": "Agrobacterium Combinatorial Co-infiltration Mixes",
    "description": (
        "Per-well strain combinations at defined OD600, each culture volume "
        "computed from its own measured OD, topped up with buffer to a fixed "
        "final volume."
    ),
}
requirements = {"robotType": "OT-2", "apiLevel": "2.26"}

# ---------------------------------------------------------------------------
# 1. Run settings
# ---------------------------------------------------------------------------
V_FINAL_UL = 200.0  # working volume per well, the same for every well
BLANK_OD = 0.045  # OD600 of buffer or medium only, same reader
DILUTION_FACTOR = 10  # how much each culture was diluted before reading

# ---------------------------------------------------------------------------
# 2. The strains. Position is a well in the tube rack, od600 is as read.
#    Paste this straight from the spreadsheet; whitespace and blank lines are
#    ignored and a line starting with # is a comment.
# ---------------------------------------------------------------------------
STRAINS_CSV = """
# name, rack position, measured od600
GUS,     A1, 1.80
YFP,     A2, 0.90
RFP,     A3, 1.45
HAIRPIN, A4, 1.10
TF1,     A5, 2.05
TF2,     B1, 0.75
p19,     B2, 2.40
"""

# ---------------------------------------------------------------------------
# 3. Which combination goes in which well.
#
# "table": use COMBINATIONS_CSV below, pasted from your spreadsheet. The header
#          names the strains; each row is a well and its targets. Blank or 0
#          means that strain is absent from the well.
# "auto":  generate every combination of AUTO_COMBO_SIZES strains drawn from
#          AUTO_STRAINS, with ALWAYS_INCLUDE added to all of them.
#
# NOTE: "auto" is a demo so the file runs out of the box. Switch to "table" and
# paste your real layout before a robot run.
# ---------------------------------------------------------------------------
COMBINATION_SOURCE = "auto"

# --- table mode ---
# "od":    every number is the OD600 that strain should reach in the well.
# "ratio": every number is a relative part and the total_od column is the sum
#          of all of them, helper strains included. So
#              well, GUS, YFP, p19, total_od
#              A1,   1,   2,   1,   0.8
#          means GUS 0.2, YFP 0.4, p19 0.2. If you want the helper at a fixed
#          OD regardless of the others, use "od" mode and write it out.
TABLE_MODE = "od"
# The first non-comment line is the header and must start with "well".
COMBINATIONS_CSV = """
well, GUS, YFP, RFP, p19
A1,   0.3,    ,    , 0.2
A2,      , 0.3,    , 0.2
A3,   0.3, 0.3,    , 0.2
A4,   0.2, 0.4, 0.2, 0.2
"""

# --- auto mode ---
AUTO_STRAINS = ["GUS", "YFP", "RFP", "HAIRPIN", "TF1", "TF2"]
AUTO_COMBO_SIZES = (1, 2)  # singles and all pairs
AUTO_OD_PER_STRAIN = 0.3  # each test strain at this OD in the mix
ALWAYS_INCLUDE = {"p19": 0.2}  # helper strain in every well, at this OD
AUTO_REPLICATES = 4  # repeat the set until the plate fills

# ---------------------------------------------------------------------------
# 4. Liquid handling
# ---------------------------------------------------------------------------
P20_MIN_UL = 1.0  # below this, no pipette on the deck is trustworthy
P20_MAX_UL = 20.0
P300_MAX_UL = 300.0

TROUGH_TOTAL_UL = 21000  # 4titude 12-trough reservoir
TROUGH_DEAD_UL = 2000  # left behind, not available to pipette
BUFFER_TROUGHS = ["A1", "A2", "A3", "A4"]

TUBE_TOTAL_UL = 15000  # 15 mL conical
TUBE_DEAD_UL = 1000  # keeps the tip off the cone and out of the pellet

MIX_AFTER = True
MIX_REPS = 6
MIX_FRACTION = 0.5  # mix half the well volume
MIX_MAX_UL = 200.0

TUBE_ABOVE_BOTTOM_MM = 5  # aspirate height in the culture tubes
TROUGH_ABOVE_BOTTOM_MM = 2
BUFFER_DISPENSE_ABOVE_BOTTOM_MM = 2  # wells are empty when buffer goes in
STRAIN_DISPENSE_BELOW_TOP_MM = 3  # above the liquid, tip stays clean
MIX_ABOVE_BOTTOM_MM = 2

ROWS = "ABCDEFGH"
N_COLS = 12
PLATE_WELLS = [f"{row}{col + 1}" for col in range(N_COLS) for row in ROWS]


# ---------------------------------------------------------------------------
# Input parsing
# ---------------------------------------------------------------------------
def _rows(text):
    """Split pasted CSV into lists of stripped fields, dropping comments."""
    out = []
    for line in text.strip().splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        out.append([field.strip() for field in line.split(",")])
    return out


def load_strains():
    """Return {name: {"position": str, "od": float, "c": float}}."""
    strains = {}
    for fields in _rows(STRAINS_CSV):
        if len(fields) < 3:
            raise ValueError(f"Strain line needs name, position, od600: {fields}")
        name, position, od_text = fields[0], fields[1], fields[2]
        od = float(od_text)
        c = (od - BLANK_OD) * DILUTION_FACTOR
        if c <= 0:
            raise ValueError(
                f"Strain {name} reads {od}, at or below the blank {BLANK_OD}. "
                "No volume of it can reach a target OD."
            )
        if name in strains:
            raise ValueError(f"Strain {name} listed twice")
        strains[name] = {"position": position, "od": od, "c": c}
    if not strains:
        raise ValueError("No strains found in STRAINS_CSV")
    return strains


def targets_from_table(strains):
    """Return [(well, {strain: target_od})] from COMBINATIONS_CSV."""
    rows = _rows(COMBINATIONS_CSV)
    header = rows[0]
    if header[0].lower() != "well":
        raise ValueError("First column of COMBINATIONS_CSV must be 'well'")
    names = header[1:]
    has_total = names and names[-1].lower() == "total_od"
    if has_total:
        names = names[:-1]
    for name in names:
        if name not in strains:
            raise ValueError(f"Column '{name}' is not a strain in STRAINS_CSV")

    plan = []
    for fields in rows[1:]:
        well = fields[0]
        if well not in PLATE_WELLS:
            raise ValueError(f"'{well}' is not a well on a 96-well plate")
        values = fields[1:]
        values += [""] * (len(header) - 1 - len(values))
        total_text = values[len(names)] if has_total else ""
        entries = {}
        for name, text in zip(names, values):
            if text == "" or float(text) == 0:
                continue
            entries[name] = float(text)
        if not entries:
            continue
        if TABLE_MODE == "ratio":
            if not total_text:
                raise ValueError(f"Well {well} is in ratio mode but has no total_od")
            total = float(total_text)
            parts = sum(entries.values())
            entries = {n: total * v / parts for n, v in entries.items()}
        elif TABLE_MODE != "od":
            raise ValueError("TABLE_MODE must be 'od' or 'ratio'")
        plan.append((well, entries))
    return plan


def targets_from_auto(strains):
    """Generate every combination of AUTO_COMBO_SIZES, plus ALWAYS_INCLUDE."""
    for name in list(AUTO_STRAINS) + list(ALWAYS_INCLUDE):
        if name not in strains:
            raise ValueError(f"'{name}' is not a strain in STRAINS_CSV")
    combos = []
    for size in AUTO_COMBO_SIZES:
        for combo in itertools.combinations(AUTO_STRAINS, size):
            entries = {name: AUTO_OD_PER_STRAIN for name in combo}
            entries.update(ALWAYS_INCLUDE)
            combos.append(entries)
    plan = []
    for entries in combos * AUTO_REPLICATES:
        if len(plan) == len(PLATE_WELLS):
            break
        plan.append((PLATE_WELLS[len(plan)], dict(entries)))
    return plan


def load_targets(strains):
    if COMBINATION_SOURCE == "table":
        return targets_from_table(strains)
    if COMBINATION_SOURCE == "auto":
        return targets_from_auto(strains)
    raise ValueError("COMBINATION_SOURCE must be 'table' or 'auto'")


# ---------------------------------------------------------------------------
# The calculation
# ---------------------------------------------------------------------------
def plan_wells(strains, targets):
    """Work out every volume. Returns (wells, skipped).

    wells:   [{"well", "volumes": {strain: uL}, "buffer": uL, "total_od"}]
    skipped: [(well, reason)]
    """
    wells, skipped = [], []
    for well, entries in targets:
        volumes = {
            name: target * V_FINAL_UL / strains[name]["c"]
            for name, target in entries.items()
        }
        used = sum(volumes.values())
        buffer = V_FINAL_UL - used

        if used > V_FINAL_UL:
            worst = max(entries, key=lambda n: volumes[n])
            skipped.append(
                (
                    well,
                    f"strains need {used:.1f} uL, over the {V_FINAL_UL:.0f} uL "
                    f"final volume; {worst} alone wants {volumes[worst]:.1f} uL "
                    f"(culture too dilute at OD {strains[worst]['od']})",
                )
            )
            continue

        too_small = {n: v for n, v in volumes.items() if v < P20_MIN_UL}
        if too_small:
            detail = ", ".join(f"{n} {v:.2f} uL" for n, v in too_small.items())
            skipped.append(
                (well, f"volume below the {P20_MIN_UL} uL minimum: {detail}")
            )
            continue

        wells.append(
            {
                "well": well,
                "volumes": volumes,
                "buffer": buffer,
                "total_od": sum(entries.values()),
            }
        )
    return wells, skipped


def strain_demand(wells):
    """Total uL drawn from each culture, most used first."""
    demand = {}
    for entry in wells:
        for name, volume in entry["volumes"].items():
            demand[name] = demand.get(name, 0.0) + volume
    return dict(sorted(demand.items(), key=lambda kv: -kv[1]))


def split_volume(total, max_per_move):
    """Split a volume into equal parts no bigger than one tip load."""
    parts = int(max(-(-total // max_per_move), 1))
    return [total / parts] * parts


def plan_buffer_troughs(total_buffer):
    """Assign buffer draws to troughs. Returns {trough: uL to put in}."""
    usable = TROUGH_TOTAL_UL - TROUGH_DEAD_UL
    needed = total_buffer
    fills = {}
    for name in BUFFER_TROUGHS:
        if needed <= 0:
            break
        take = min(needed, usable)
        fills[name] = take
        needed -= take
    if needed > 0:
        raise ValueError(
            f"Need {total_buffer:.0f} uL buffer, more than {len(BUFFER_TROUGHS)} "
            f"troughs hold ({usable * len(BUFFER_TROUGHS):.0f} uL). Add troughs "
            "to BUFFER_TROUGHS."
        )
    return fills


# ---------------------------------------------------------------------------
# Reporting
# ---------------------------------------------------------------------------
def report(strains, wells, skipped, emit):
    emit(
        f"Final volume {V_FINAL_UL:.0f} uL per well, blank {BLANK_OD}, "
        f"culture dilution factor {DILUTION_FACTOR}."
    )
    emit("Strain           pos   od600   c      uL needed")
    demand = strain_demand(wells)
    for name, info in strains.items():
        used = demand.get(name, 0.0)
        emit(
            f"{name:<16} {info['position']:<5} {info['od']:<7.2f} "
            f"{info['c']:<6.2f} {used:>9.1f}"
        )

    emit(f"{len(wells)} wells to build, {len(skipped)} skipped.")
    for well, reason in skipped:
        emit(f"  skip {well}: {reason}")

    emit("Well  total OD  buffer uL  strains")
    for entry in wells:
        detail = ", ".join(
            f"{name} {volume:.1f}" for name, volume in sorted(entry["volumes"].items())
        )
        emit(
            f"{entry['well']:<5} {entry['total_od']:<9.3f} "
            f"{entry['buffer']:<10.1f} {detail}"
        )


def fill_instructions(strains, wells, emit):
    """What to put on the deck before starting."""
    total_buffer = sum(entry["buffer"] for entry in wells)
    emit(f"Buffer needed: {total_buffer:.0f} uL across {len(wells)} wells.")
    for trough, volume in plan_buffer_troughs(total_buffer).items():
        emit(f"  trough {trough}: fill with {volume + TROUGH_DEAD_UL:.0f} uL buffer")
    for name, volume in strain_demand(wells).items():
        needed = volume + TUBE_DEAD_UL
        if needed > TUBE_TOTAL_UL:
            raise ValueError(
                f"Strain {name} needs {needed:.0f} uL including dead volume, "
                f"more than one {TUBE_TOTAL_UL} uL tube holds. Split it across "
                "tubes or lower the number of wells."
            )
        emit(
            f"  tube {strains[name]['position']} ({name}): at least "
            f"{needed:.0f} uL of culture"
        )


# ---------------------------------------------------------------------------
# Protocol
# ---------------------------------------------------------------------------
def run(protocol: protocol_api.ProtocolContext):
    strains = load_strains()
    targets = load_targets(strains)
    wells, skipped = plan_wells(strains, targets)
    if not wells:
        raise ValueError("No wells can be built. See the skip reasons above.")

    report(strains, wells, skipped, protocol.comment)
    fill_instructions(strains, wells, protocol.comment)

    total_buffer = sum(entry["buffer"] for entry in wells)
    trough_fills = plan_buffer_troughs(total_buffer)

    # Deck. The 4titude definitions are the JSON files in this folder.
    p300_tips = [
        protocol.load_labware("opentrons_96_tiprack_300ul", slot) for slot in (1, 4)
    ]
    p20_tips = [protocol.load_labware("opentrons_96_tiprack_20ul", 5)]
    plate = protocol.load_labware("4ti0136_96_wellplate_2200ul", 2)
    reservoir = protocol.load_labware("4ti0131_12_reservoir_21000ul", 3)
    tubes = protocol.load_labware("opentrons_15_tuberack_falcon_15ml_conical", 6)
    p300 = protocol.load_instrument("p300_single_gen2", "left", tip_racks=p300_tips)
    p20 = protocol.load_instrument("p20_single_gen2", "right", tip_racks=p20_tips)

    buffer_liquid = protocol.define_liquid(
        name="Infiltration buffer",
        description="MES / MgCl2 / acetosyringone, or your usual recipe",
        display_color="#4A90E2",
    )
    for trough, volume in trough_fills.items():
        reservoir[trough].load_liquid(
            liquid=buffer_liquid, volume=volume + TROUGH_DEAD_UL
        )

    demand = strain_demand(wells)
    for name, volume in demand.items():
        culture = protocol.define_liquid(
            name=f"{name} culture",
            description=f"Agrobacterium {name}, measured OD600 {strains[name]['od']}",
            display_color="#C8A951",
        )
        tubes[strains[name]["position"]].load_liquid(
            liquid=culture, volume=volume + TUBE_DEAD_UL
        )

    # Buffer draws come off the troughs in order as each empties.
    trough_order = list(trough_fills)
    trough_left = dict(trough_fills)

    def buffer_source(volume):
        for trough in trough_order:
            if trough_left[trough] >= volume - 1e-6:
                trough_left[trough] -= volume
                return reservoir[trough]
        raise ValueError("Ran out of buffer; the trough plan and the run disagree")

    # Step 1: buffer into every well first, one tip. Nothing else is in the
    # plate yet, so the tip can go low without touching another strain.
    protocol.comment("Adding buffer to all wells")
    p300.pick_up_tip()
    for entry in wells:
        if entry["buffer"] < P20_MIN_UL:
            continue
        target = plate[entry["well"]]
        for part in split_volume(entry["buffer"], P300_MAX_UL):
            source = buffer_source(part)
            p300.aspirate(part, source.bottom(TROUGH_ABOVE_BOTTOM_MM))
            p300.dispense(part, target.bottom(BUFFER_DISPENSE_ABOVE_BOTTOM_MM))
            p300.blow_out(target.top(-STRAIN_DISPENSE_BELOW_TOP_MM))
    p300.drop_tip()

    # Step 2: one strain at a time, one tip per strain, dispensed from above
    # the liquid so the tip never touches a mix.
    for name in demand:
        jobs = [
            (entry["well"], entry["volumes"][name])
            for entry in wells
            if name in entry["volumes"]
        ]
        protocol.comment(f"Adding {name} to {len(jobs)} wells")
        source = tubes[strains[name]["position"]]
        small = [job for job in jobs if job[1] <= P20_MAX_UL]
        large = [job for job in jobs if job[1] > P20_MAX_UL]
        for pipette, batch, max_move in (
            (p20, small, P20_MAX_UL),
            (p300, large, P300_MAX_UL),
        ):
            if not batch:
                continue
            pipette.pick_up_tip()
            for well_name, volume in batch:
                target = plate[well_name]
                for part in split_volume(volume, max_move):
                    pipette.aspirate(part, source.bottom(TUBE_ABOVE_BOTTOM_MM))
                    pipette.touch_tip(source)
                    pipette.dispense(part, target.top(-STRAIN_DISPENSE_BELOW_TOP_MM))
                    pipette.blow_out(target.top(-STRAIN_DISPENSE_BELOW_TOP_MM))
            pipette.drop_tip()

    # Step 3: mix each well, fresh tip per well.
    if MIX_AFTER:
        protocol.comment("Mixing every well")
        mix_ul = min(MIX_MAX_UL, MIX_FRACTION * V_FINAL_UL)
        for entry in wells:
            target = plate[entry["well"]]
            p300.pick_up_tip()
            p300.mix(MIX_REPS, mix_ul, target.bottom(MIX_ABOVE_BOTTOM_MM))
            p300.blow_out(target.top(-STRAIN_DISPENSE_BELOW_TOP_MM))
            p300.drop_tip()

    protocol.comment(
        f"Done. {len(wells)} co-infiltration mixes at {V_FINAL_UL:.0f} uL; "
        f"{len(skipped)} wells skipped."
    )


if __name__ == "__main__":
    strain_table = load_strains()
    well_targets = load_targets(strain_table)
    built, not_built = plan_wells(strain_table, well_targets)
    report(strain_table, built, not_built, print)
    print()
    fill_instructions(strain_table, built, print)
