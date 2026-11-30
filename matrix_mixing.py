"""Build any mixing array on an OT-2.

Paste the array into MATRIX as it comes from the spreadsheet (tabs or commas):
first row = component names, first column = destination wells, cells = volumes.
Blank or 0 cells are skipped. Set the hardware in EQUIPMENT; each transfer uses
whichever fitted pipette does it in the fewest moves (smaller one on a tie).
The run stops before moving if anything doesn't fit the deck.

Simulate: opentrons_simulate -L . matrix_mixing.py
"""

import math
import re

metadata = {"protocolName": "Mixing array"}
requirements = {"robotType": "OT-2", "apiLevel": "2.26"}

# ---- ARRAY
UNITS = "uL"  # "uL" or "mL"
MATRIX = """
	dye1	dye2	buffer
a1	100	600	800
a2	200	500	800
a3	300	400	800
a4	400	300	800
a5	500	200	800
a6	600	100	800
"""

# ---- EQUIPMENT
LABWARE = {  # name: (load name, slot)
    "plate": ("4ti0136_96_wellplate_2200ul", 2),
    "stocks": ("4ti0131_12_reservoir_21000ul", 3),
}
DEST = "plate"
SOURCES = {  # component: (labware name, well)
    "dye1": ("stocks", "A1"),
    "dye2": ("stocks", "A2"),
    "buffer": ("stocks", "A3"),
}
PIPETTES = [  # (instrument, mount, tip rack, tip rack slots)
    ("p300_single_gen2", "left", "opentrons_96_tiprack_300ul", [1]),
    ("p20_single_gen2", "right", "opentrons_96_tiprack_20ul", [4]),
]

# ---- HANDLING
ORDER = None  # component order; None = column order
NEW_TIP_PER_WELL = False  # False: one tip per component, dispensed from above
SOURCE_DEAD_UL = 500.0  # left behind in each stock well
SOURCE_H, DISPENSE_H, TOP_H = 1.0, 2.0, -2.0  # mm above bottom / below top
MIX_REPS = 3  # 0 to skip


def read_matrix():
    """MATRIX -> (component names, {well: {component: uL}})."""
    scale = {"uL": 1.0, "mL": 1000.0}[UNITS]
    lines = [re.split(r"[\t,]", l) for l in MATRIX.strip("\n").splitlines() if l.strip()]
    names = [n.strip() for n in lines[0][1:] if n.strip()]
    wells = {}
    for row in lines[1:]:
        well = row[0].strip().upper()
        if well in wells:
            raise ValueError(f"Well {well} is listed twice")
        cells = dict(zip(names, (c.strip() for c in row[1:])))
        wells[well] = {n: float(v) * scale for n, v in cells.items() if v and float(v)}
    return names, wells


def run(protocol):
    names, wells = read_matrix()
    lab = {k: protocol.load_labware(*v) for k, v in LABWARE.items()}
    dest = lab[DEST]
    pips = {}
    for inst, mount, rack, slots in PIPETTES:
        racks = [protocol.load_labware(rack, s) for s in slots]
        pips[inst] = protocol.load_instrument(inst, mount, tip_racks=racks)
    # usable range of each pipette, capped by its tip
    span = {k: (p.min_volume, min(p.max_volume, p.tip_racks[0].wells()[0].max_volume))
            for k, p in pips.items()}
    biggest = max(span, key=lambda k: span[k][1])

    def route(vol):
        """(pipette, [equal parts]) in the fewest moves, or None."""
        options = [(math.ceil(vol / hi - 1e-9), hi, k) for k, (_, hi) in span.items()]
        options = [o for o in options if vol / o[0] >= span[o[2]][0] - 1e-9]
        if options:
            n, _, k = min(options)
            return k, [vol / n] * n

    # plan: [(component, pipette, [(well, parts)])]
    jobs, bad = [], []
    for name in ORDER or names:
        if name not in SOURCES:
            bad.append(f"no source well for {name}")
        by_pip = {}
        for well, mix in wells.items():
            if name in mix:
                r = route(mix[name])
                if r:
                    by_pip.setdefault(r[0], []).append((well, r[1]))
                else:
                    bad.append(f"{well} {name} {mix[name]:g} uL is outside every pipette")
        jobs += [(name, k, todo) for k, todo in by_pip.items()]

    # check everything before the first move
    used = {n: sum(m.get(n, 0) for m in wells.values()) for n in names}
    tips = {k: 0 for k in pips}
    for _, k, todo in jobs:
        tips[k] += len(todo) if NEW_TIP_PER_WELL else 1
    if MIX_REPS:
        tips[biggest] += len(wells)
    bad += [f"{dest.load_name} has no well {w}" for w in wells if w not in dest.wells_by_name()]
    bad += [f"{w} totals {sum(m.values()):g} uL, over the well" for w, m in wells.items()
            if w in dest.wells_by_name() and sum(m.values()) > dest[w].max_volume]
    for n, (where, w) in SOURCES.items():
        if n in used and used[n] + SOURCE_DEAD_UL > lab[where][w].max_volume:
            bad.append(f"{n} needs {used[n] + SOURCE_DEAD_UL:g} uL in {w}, too much")
    bad += [f"{k} needs {t} tips, has {96 * len(pips[k].tip_racks)}"
            for k, t in tips.items() if t > 96 * len(pips[k].tip_racks)]
    if bad:
        raise ValueError("; ".join(bad))

    for n in names:
        protocol.comment(f"Fill {n} ({SOURCES[n][1]}): at least {used[n] + SOURCE_DEAD_UL:g} uL")
    protocol.comment(f"Tips: {tips}")

    for name, k, todo in jobs:
        pip, src = pips[k], lab[SOURCES[name][0]][SOURCES[name][1]]
        if not NEW_TIP_PER_WELL:
            pip.pick_up_tip()
        for well, parts in todo:
            if NEW_TIP_PER_WELL:
                pip.pick_up_tip()
            for part in parts:
                pip.aspirate(part, src.bottom(SOURCE_H))
                pip.dispense(part, dest[well].bottom(DISPENSE_H) if NEW_TIP_PER_WELL
                             else dest[well].top(TOP_H))
                pip.blow_out(dest[well].top(TOP_H))
            if NEW_TIP_PER_WELL:
                pip.drop_tip()
        if not NEW_TIP_PER_WELL:
            pip.drop_tip()

    if MIX_REPS:
        pip, (lo, hi) = pips[biggest], span[biggest]
        for well, mix in wells.items():
            vol = min(hi, sum(mix.values()) / 2)
            if vol >= lo:
                pip.pick_up_tip()
                pip.mix(MIX_REPS, vol, dest[well].bottom(DISPENSE_H))
                pip.blow_out(dest[well].top(TOP_H))
                pip.drop_tip()
