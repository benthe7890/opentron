"""Write expected_output_12.csv: the reading to expect from each tube in
recipes_12.csv. Run `python3 expected_12.py` after changing recipes_12.csv.

A source well "r+f" is r parts rhodamine stock to f parts fluorescein stock,
so each uL drawn from it carries r/(r+f) uL of rhodamine stock and f/(r+f) of
fluorescein. Signal is taken as linear in concentration (dilute dye), with no
crosstalk between the dyes. At STOCK_RFU = 1 the readings are relative to the
undiluted stock; put in what each stock reads on your plate reader to get RFU.
"""
import csv
from pathlib import Path

HERE = Path(__file__).parent

STOCK_RFU = {"485/520": 1, "570/633": 1}  # fluorescein, rhodamine
RECIPES_CSV = HERE / "recipes_12.csv"
OUTPUT = HERE / "expected_output_12.csv"

rows = []
with open(RECIPES_CSV, newline="") as file:
    recipes = list(csv.DictReader(file))
for row in recipes:
    tube, final = row.pop("tube"), float(row.pop("final"))
    rhodamine = fluorescein = 0.0
    for name, uL in row.items():
        r, f = map(float, name.split("+"))
        rhodamine += float(uL) * r / (r + f)
        fluorescein += float(uL) * f / (r + f)
    rows.append([tube, round(fluorescein / final * STOCK_RFU["485/520"], 4),
                 round(rhodamine / final * STOCK_RFU["570/633"], 4)])

with open(OUTPUT, "w", newline="") as file:
    writer = csv.writer(file)
    writer.writerow(["well", "485/520", "570/633"])
    writer.writerows(rows)
print(f"Wrote {len(rows)} tubes to {OUTPUT.name}")
