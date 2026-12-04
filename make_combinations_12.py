"""Write the 12-tube recipes, and the readings to expect, from sources_3x3.csv.

Run `python3 make_combinations_12.py`. It writes, next to this file:
  recipes_12.csv          what p1000_combinations_12.py makes (its RECIPES_CSV)
  expected_output_12.csv  well, 485/520 (fluorescein), 570/633 (rhodamine)

Every tube gets PER_TUBE different source wells at random volumes, then water
up to FINAL. The draw is seeded, so the same SEED always gives the same CSV.

Expected readings assume signal is linear in concentration (dilute dye) and
no crosstalk between the dyes. At STOCK_RFU = 1 they are relative to the
undiluted stock; put in what each stock reads on your plate reader to get RFU.
"""
import csv
import random
from pathlib import Path

HERE = Path(__file__).parent
SOURCES_CSV = HERE / "sources_3x3.csv"
RECIPES_CSV = HERE / "recipes_12.csv"
EXPECTED_CSV = HERE / "expected_output_12.csv"

SEED = 1
TUBES = [row + str(col) for row in "AB" for col in range(1, 7)]  # A1-B6
PER_TUBE = 4
VOLUMES = range(20, 201, 10)  # uL a tube may take from one source
FINAL = 1000
STOCK_RFU = {"485/520": 1, "570/633": 1}  # fluorescein, rhodamine


def read_sources():
    """{"50+100": (rhodamine uL, fluorescein uL)} in file order."""
    with open(SOURCES_CSV, newline="") as file:
        return {f"{row['rhodamine']}+{row['fluorescein']}":
                (float(row["rhodamine"]), float(row["fluorescein"]))
                for row in csv.DictReader(file)}


def draw(sources):
    """{tube: {source name: uL}}, PER_TUBE sources per tube."""
    rng = random.Random(SEED)
    return {tube: {name: rng.choice(VOLUMES) for name in rng.sample(list(sources), PER_TUBE)}
            for tube in TUBES}


def expected(sources, picks):
    """The fraction of each stock that ends up in the tube, times its RFU."""
    rhodamine = fluorescein = 0.0
    for name, uL in picks.items():
        r, f = sources[name]
        rhodamine += uL * r / (r + f)
        fluorescein += uL * f / (r + f)
    return {"485/520": round(fluorescein / FINAL * STOCK_RFU["485/520"], 4),
            "570/633": round(rhodamine / FINAL * STOCK_RFU["570/633"], 4)}


def write(path, header, rows):
    with open(path, "w", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(header)
        writer.writerows(rows)


if __name__ == "__main__":
    sources = read_sources()
    recipes = draw(sources)
    write(RECIPES_CSV, ["well", "final", *sources],
          [[tube, FINAL, *(picks.get(name, 0) for name in sources)]
           for tube, picks in recipes.items()])
    write(EXPECTED_CSV, ["well", "485/520", "570/633"],
          [[tube, *expected(sources, picks).values()] for tube, picks in recipes.items()])
    print(f"Wrote {len(recipes)} tubes to {RECIPES_CSV.name} and {EXPECTED_CSV.name}")
