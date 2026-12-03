"""Check that a protocol run from the Opentrons App can read a CSV stored on the OT-2.

1. Upload test/dye_volumes.csv to the robot through Jupyter
   (Opentrons App > Devices > your OT-2 > Robot settings > Advanced > Jupyter Notebook,
   then Upload). It is saved to /var/lib/jupyter/notebooks/.
2. Upload this file in the Opentrons App and run it. No labware or pipettes are needed.
3. The run log should show "exists: True" followed by each CSV row.
"""
import csv
import os

metadata = {"protocolName": "CSV path test"}
requirements = {"robotType": "OT-2", "apiLevel": "2.20"}

CSV_PATH = "/var/lib/jupyter/notebooks/dye_volumes.csv"


def run(protocol):
    protocol.comment(f"path: {CSV_PATH}")
    protocol.comment(f"exists: {os.path.exists(CSV_PATH)}")

    with open(CSV_PATH, newline="") as f:
        rows = list(csv.DictReader(f))

    for row in rows:
        protocol.comment(f"{row['well']}: {row['dye']} {float(row['volume'])} uL")
    protocol.comment(f"read {len(rows)} rows")
