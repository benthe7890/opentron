"""Group 3 twofold serial dilutions on the OT-2 with one single-channel P300.

Slot 2: Ritter Riplate SW 24, 10 mL. A1: fluorescein, A2: PBS, A3: dye 2.
Slot 3: 4ti-0136 96-well plate. Rows A-C: fluorescein. Rows D-F: dye 2.
Use the measured Ritter definition and the matching 4ti-0136 definition.
"""

from opentrons import protocol_api

metadata = {
    "protocolName": "Group 3 Two-Dye Serial Dilution (P300, JMP)",
    "description": (
        "Three independent rows per dye. Twofold dilutions in columns 1-11, "
        "PBS blanks in column 12, and 100 uL final volume per well. "
        "One tip for the PBS prefill and one fresh tip per dilution row."
    ),
}
requirements = {"robotType": "OT-2", "apiLevel": "2.26"}

DYE_2_NAME = "Dye 2 working solution"
TRANSFER_UL = 100

# JMP settings for columns 2-11. Each well holds two transfer volumes before mixing.
MIX_REPS = 4  # JMP prediction: 3.967663
MIX_UL = 180  # 180 uL per cycle

# Apply the JMP multipliers once to the original 50 uL/s flow rates.
ASPIRATE_UL_PER_S = 100
DISPENSE_UL_PER_S = 100
TOUCH_TIP_SPEED_MM_PER_S = 60
BLOW_OUT_UL_PER_S = 50
PBS_TOUCH_TIP = False  # True: touch the wall on exit; False: pause near the rim
PBS_DWELL_SECONDS = 1  # after blowout and lift, in pause mode
SETTLE_SECONDS = 1

# Heights above the well bottom or below the well rim, in mm.
SOURCE_ABOVE_BOTTOM_MM = 1
PLATE_ASPIRATE_ABOVE_BOTTOM_MM = 1
PLATE_DISPENSE_ABOVE_BOTTOM_MM = 1
PLATE_MIX_ABOVE_BOTTOM_MM = 2
PLATE_BLOW_OUT_BELOW_TOP_MM = 2
PBS_EXIT_BELOW_TOP_MM = 1
WASTE_Z_OFFSET_MM = -2  # relative to the fixed trash's default discard position


def run(protocol: protocol_api.ProtocolContext):
    tips = protocol.load_labware("opentrons_96_tiprack_300ul", 1)
    reservoir = protocol.load_labware("ritter_riplate_sw_24_wellplate_10000ul", 2)
    plate = protocol.load_labware("4ti0136_96_wellplate_2200ul", 3)
    p300 = protocol.load_instrument("p300_single_gen2", "left", tip_racks=[tips])
    p300.flow_rate.aspirate = ASPIRATE_UL_PER_S
    p300.flow_rate.dispense = DISPENSE_UL_PER_S
    p300.flow_rate.blow_out = BLOW_OUT_UL_PER_S

    fluorescein = protocol.define_liquid(
        name="10 uM fluorescein working solution",
        description="Prepared in 1X PBS before loading the robot",
        display_color="#3CB043",
    )
    pbs = protocol.define_liquid(
        name="1X PBS", description="Diluent and blank", display_color="#4A90E2"
    )
    dye2 = protocol.define_liquid(
        name=DYE_2_NAME, description="Second dye stock for rows D-F", display_color="#C64873"
    )

    fluorescein_src = reservoir["A1"]
    pbs_src = reservoir["A2"]
    dye2_src = reservoir["A3"]
    waste = protocol.fixed_trash.top(z=WASTE_Z_OFFSET_MM)

    # Starting fills in uL. Demand: 600 uL per dye and 6,600 uL PBS.
    fluorescein_src.load_liquid(liquid=fluorescein, volume=1500)
    pbs_src.load_liquid(liquid=pbs, volume=8000)
    dye2_src.load_liquid(liquid=dye2, volume=1500)

    rows = plate.rows_by_name()
    # Fill columns 2-12 before using either dye. Column 12 stays blank.
    p300.pick_up_tip()
    for row_name in "ABCDEF":
        for well in rows[row_name][1:12]:
            p300.aspirate(TRANSFER_UL, pbs_src.bottom(SOURCE_ABOVE_BOTTOM_MM))
            p300.dispense(TRANSFER_UL, well.bottom(PLATE_DISPENSE_ABOVE_BOTTOM_MM))
            p300.blow_out(well.top(-PLATE_BLOW_OUT_BELOW_TOP_MM))
            if PBS_TOUCH_TIP:
                p300.touch_tip(well, v_offset=-PBS_EXIT_BELOW_TOP_MM, speed=TOUCH_TIP_SPEED_MM_PER_S)
            else:
                p300.move_to(well.top(-PBS_EXIT_BELOW_TOP_MM), force_direct=True)
                protocol.delay(seconds=PBS_DWELL_SECONDS)
    p300.drop_tip()

    # Start each replicate from its own 200 uL aliquot of the same dye stock.
    for row_name in "ABCDEF":
        row = rows[row_name]
        dye_src = fluorescein_src if row_name in "ABC" else dye2_src
        protocol.comment(f"Twofold dilution in row {row_name}.")
        p300.pick_up_tip()
        p300.aspirate(2 * TRANSFER_UL, dye_src.bottom(SOURCE_ABOVE_BOTTOM_MM))
        p300.dispense(2 * TRANSFER_UL, row[0].bottom(PLATE_DISPENSE_ABOVE_BOTTOM_MM))
        p300.blow_out(row[0].top(-PLATE_BLOW_OUT_BELOW_TOP_MM))
        p300.mix(MIX_REPS, MIX_UL, row[0].bottom(PLATE_MIX_ABOVE_BOTTOM_MM))
        p300.blow_out(row[0].top(-PLATE_BLOW_OUT_BELOW_TOP_MM))

        # Ten moves within one row. Each destination contains 200 uL before mixing.
        for source, destination in zip(row[:10], row[1:11]):
            p300.aspirate(TRANSFER_UL, source.bottom(PLATE_ASPIRATE_ABOVE_BOTTOM_MM))
            protocol.delay(seconds=SETTLE_SECONDS)
            p300.touch_tip(source, speed=TOUCH_TIP_SPEED_MM_PER_S)
            p300.dispense(TRANSFER_UL, destination.bottom(PLATE_DISPENSE_ABOVE_BOTTOM_MM))
            p300.mix(MIX_REPS, MIX_UL, destination.bottom(PLATE_MIX_ABOVE_BOTTOM_MM))
            p300.blow_out(destination.top(-PLATE_BLOW_OUT_BELOW_TOP_MM))
            p300.touch_tip(destination, speed=TOUCH_TIP_SPEED_MM_PER_S)

        # Remove 100 uL from column 11. The six rows send 600 uL to the fixed trash.
        p300.aspirate(TRANSFER_UL, row[10].bottom(PLATE_ASPIRATE_ABOVE_BOTTOM_MM))
        protocol.delay(seconds=SETTLE_SECONDS)
        p300.touch_tip(row[10], speed=TOUCH_TIP_SPEED_MM_PER_S)
        p300.dispense(TRANSFER_UL, waste)
        p300.blow_out(waste)
        p300.drop_tip()
