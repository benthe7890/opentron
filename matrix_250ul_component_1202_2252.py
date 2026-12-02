"""Mixing array: a single P300 adds buffer first, then dispenses each dye across the tubes.

Use six empty 1.5 mL tubes. Volumes are in uL. Edit VOLUMES to change the dyes.
Use one tip per stock. The optional final mix uses a fresh tip per tube.
Check the dye dispense height with 250 uL of water in the actual sample tube.
Simulate with the measured Ritter JSON in this directory:
    opentrons_simulate -L . matrix_250ul_component_first.py
"""

metadata = {"protocolName": "Mixing array - buffer first, by component"}
requirements = {"robotType": "OT-2", "apiLevel": "2.26"}


# ==================== EDIT HERE ====================

FINAL_VOLUME = 250
VOLUMES = {
    #      dye1  dye2
    "A1": [  30,   70],
    "A2": [  40,   60],
    "A3": [  50,   50],
    "A4": [  60,   40],
    "A5": [  70,   30],
    "A6": [  80,   20],
}

# Addition order, source well, starting fill in uL, and display color.
COMPONENTS = [
    ("buffer", "A3", 2500, "#4A90E2"),
    ("dye1",   "A1", 1200, "#3CB043"),
    ("dye2",   "A2", 1200, "#C64873"),
]

# Deck. Use the tube rack definition that matches the physical tubes and rack.
TIPS = ("opentrons_96_tiprack_300ul", 1)
TUBES = ("opentrons_24_tuberack_eppendorf_1.5ml_safelock_snapcap", 2)
RESERVOIR = ("ritter_riplate_sw_24_wellplate_10000ul", 3)
PIPETTE = ("p300_single_gen2", "left")

# Starting settings for the water test. Flow rates are in uL/s, moves in mm/s.
DILUENT_ASPIRATE = 40
DILUENT_DISPENSE = 30
DYE_ASPIRATE = 15
DYE_DISPENSE = 10
BLOW_OUT = 10
TRAVEL_SPEED = 60
WITHDRAW_SPEED = 5
TOUCH_SPEED = 10
DWELL_SECONDS = 1

SOURCE_ABOVE_BOTTOM_MM = 1
BUFFER_DISPENSE_ABOVE_BOTTOM_MM = 2
# Water-test starting height. Aim 2-3 mm above the surface at the FINAL volume.
DYE_DISPENSE_ABOVE_BOTTOM_MM = 18
MIX_ABOVE_BOTTOM_MM = 2
EXIT_BELOW_TOP_MM = 2
DYE_MIX_TIMES = 3
DYE_MIX_UL = 100
MIX_TIMES = 3  # Set to 0 if mixing the capped tubes off the robot.
MIX_UL = 100

# ===================================================


def run(protocol):
    tips = protocol.load_labware(*TIPS)
    tubes = protocol.load_labware(*TUBES)
    reservoir = protocol.load_labware(*RESERVOIR)
    p300 = protocol.load_instrument(*PIPETTE, tip_racks=[tips])
    p300.default_speed = TRAVEL_SPEED
    p300.flow_rate.blow_out = BLOW_OUT

    # Check each tube and calculate the buffer before moving any liquid.
    recipes = {}
    for tube_name, dyes in VOLUMES.items():
        if len(dyes) != 2:
            raise ValueError(f"{tube_name}: expected dye1 and dye2 volumes.")
        if not 0 < FINAL_VOLUME <= tubes[tube_name].max_volume:
            raise ValueError(f"{tube_name}: check the final volume ({FINAL_VOLUME} uL).")
        if not 0 < DYE_DISPENSE_ABOVE_BOTTOM_MM < tubes[tube_name].depth - EXIT_BELOW_TOP_MM:
            raise ValueError(f"{tube_name}: check the dye dispense height.")
        recipe = {"buffer": FINAL_VOLUME - sum(dyes), "dye1": dyes[0], "dye2": dyes[1]}
        for name, volume in recipe.items():
            if volume != 0 and not p300.min_volume <= volume <= p300.max_volume:
                raise ValueError(f"{tube_name}, {name}: check the dose ({volume} uL).")
        recipes[tube_name] = {name: v for name, v in recipe.items() if v > 0}
    if MIX_TIMES and not p300.min_volume <= MIX_UL <= min(FINAL_VOLUME, p300.max_volume):
        raise ValueError("Check the final mixing volume.")
    if DYE_MIX_TIMES and not p300.min_volume <= DYE_MIX_UL <= p300.max_volume:
        raise ValueError("Check the dye stock mixing volume.")

    for name, source_well, fill, color in COMPONENTS:
        stock = reservoir[source_well]
        doses = [recipe[name] for recipe in recipes.values() if name in recipe]
        needed = sum(doses)
        if name != "buffer" and doses and DYE_MIX_TIMES:
            needed = max(needed, sum(doses[:-1]) + DYE_MIX_UL)
        if not needed <= fill <= stock.max_volume:
            raise ValueError(f"{source_well}, {name}: check the source fill ({fill} uL).")
        liquid = protocol.define_liquid(name=name, description=f"Stock in Ritter {source_well}", display_color=color)
        stock.load_liquid(liquid=liquid, volume=fill)

    # One tip per stock. Draw the exact dose for one tube on each visit to the stock.
    for name, source_well, _, _ in COMPONENTS:
        if not any(name in recipe for recipe in recipes.values()):
            continue
        stock = reservoir[source_well]
        is_dye = name != "buffer"
        p300.pick_up_tip()
        p300.flow_rate.aspirate = DYE_ASPIRATE if is_dye else DILUENT_ASPIRATE
        p300.flow_rate.dispense = DYE_DISPENSE if is_dye else DILUENT_DISPENSE
        for tube_name, recipe in recipes.items():
            if name not in recipe:
                continue
            volume = recipe[name]
            tube = tubes[tube_name]
            protocol.comment(f"{tube_name}: {volume} uL {name} from Ritter {source_well}")

            # Mix dye in its own well, draw one dose, then withdraw before travelling.
            if is_dye and DYE_MIX_TIMES:
                p300.mix(DYE_MIX_TIMES, DYE_MIX_UL, stock.bottom(SOURCE_ABOVE_BOTTOM_MM),
                         final_push_out=0)
            p300.aspirate(volume, stock.bottom(SOURCE_ABOVE_BOTTOM_MM))
            protocol.delay(seconds=DWELL_SECONDS)
            p300.move_to(stock.top(-EXIT_BELOW_TOP_MM), force_direct=True, speed=WITHDRAW_SPEED)
            p300.touch_tip(stock, v_offset=-EXIT_BELOW_TOP_MM, speed=TOUCH_SPEED)

            exit_position = tube.top(-EXIT_BELOW_TOP_MM)
            if is_dye:
                # Deliver above the liquid. Keep the shared dye tip off the tube wall.
                outlet = tube.bottom(DYE_DISPENSE_ABOVE_BOTTOM_MM)
                p300.dispense(volume, outlet, push_out=0)
                p300.blow_out(outlet)
                protocol.delay(seconds=DWELL_SECONDS)
                p300.move_to(exit_position, force_direct=True, speed=WITHDRAW_SPEED)
            else:
                # The tubes are empty on this pass. Blow out after lifting above the buffer.
                p300.dispense(volume, tube.bottom(BUFFER_DISPENSE_ABOVE_BOTTOM_MM), push_out=0)
                protocol.delay(seconds=DWELL_SECONDS)
                p300.move_to(exit_position, force_direct=True, speed=WITHDRAW_SPEED)
                p300.blow_out(exit_position)
                p300.touch_tip(tube, v_offset=-EXIT_BELOW_TOP_MM, speed=TOUCH_SPEED)
            protocol.delay(seconds=DWELL_SECONDS)
        p300.drop_tip()

    # Mix only after dispensing all stocks. Each mixing tip stays in its own tube.
    if MIX_TIMES:
        p300.flow_rate.aspirate = DYE_ASPIRATE
        p300.flow_rate.dispense = DYE_DISPENSE
        for tube_name in recipes:
            tube = tubes[tube_name]
            exit_position = tube.top(-EXIT_BELOW_TOP_MM)
            p300.pick_up_tip()
            p300.mix(MIX_TIMES, MIX_UL, tube.bottom(MIX_ABOVE_BOTTOM_MM), final_push_out=0)
            p300.move_to(exit_position, force_direct=True, speed=WITHDRAW_SPEED)
            p300.blow_out(exit_position)
            p300.touch_tip(tube, v_offset=-EXIT_BELOW_TOP_MM, speed=TOUCH_SPEED)
            protocol.delay(seconds=DWELL_SECONDS)
            p300.drop_tip()
