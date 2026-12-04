"""Write the 12-tube recipes, the readings to expect, and how much of each
pure mix to make, from the matrix in sources_3x3.csv.

Run `python3 make_combinations_12.py`. It writes, next to this file:
  recipes_12.csv          what p1000_combinations_12.py makes (its RECIPES_CSV)
  expected_output_12.csv  well, 485/520 (fluorescein), 570/633 (rhodamine)
  sources_3x3.csv         updated: each well's fill, and the rhodamine and
                          fluorescein stock (uL) to put in it to make that fill

Each source well holds only its pure mix, rhodamine + fluorescein stock in
the ratio of its label (50+100 is 1 part rhodamine to 2 fluorescein), no
water. Every tube gets PER_TUBE different source wells at random volumes,
then water up to FINAL. The draw is seeded: the same SEED, the same CSVs.

Expected readings assume signal is linear in concentration (dilute dye) and
no crosstalk between the dyes. At STOCK_RFU = 1 they are relative to the
undiluted stock; put in what each stock reads on your plate reader to get RFU.
"""
import csv
import math
import random
from pathlib import Path

HERE = Path(__file__).parent
SOURCES_CSV = HERE / "sources_3x3.csv"
RECIPES_CSV = HERE / "recipes_12.csv"
EXPECTED_CSV = HERE / "expected_output_12.csv"

SEED = 1
TUBES = [row + str(col) for row in "ABC" for col in range(1, 5)]  # A1-A4, B1-B4, C1-C4
PER_TUBE = 4
VOLUMES = range(20, 201, 10)  # uL a tube may take from one source
FINAL = 500
MAX_DYE = FINAL - 100         # leaves at least 100 uL of water, the P1000's smallest
DEAD_VOLUME = 20              # extra uL of pure mix made for every source well
STOCK_RFU = {"485/520": 1, "570/633": 1}  # fluorescein, rhodamine


def read_sources():
    """{"50+100": (well, rhodamine parts, fluorescein parts)} in file order."""
    with open(SOURCES_CSV, newline="") as file:
        return {f"{row['rhodamine']}+{row['fluorescein']}":
                (row["well"], float(row["rhodamine"]), float(row["fluorescein"]))
                for row in csv.DictReader(file)}


def draw(sources):
    """{tube: {source name: uL}}: PER_TUBE sources, at most MAX_DYE in all."""
    rng = random.Random(SEED)
    recipes = {}
    for tube in TUBES:
        names = rng.sample(list(sources), PER_TUBE)
        volumes = [rng.choice(VOLUMES) for _ in names]
        while sum(volumes) > MAX_DYE:
            volumes = [rng.choice(VOLUMES) for _ in names]
        recipes[tube] = dict(zip(names, volumes))
    return recipes


def make_up(r, f, uL):
    """Rhodamine and fluorescein stock (uL, rounded up to 10) for uL of an r+f mix."""
    return [10 * math.ceil(uL * part / (r + f) / 10) for part in (r, f)]


def expected(sources, picks):
    """The fraction of each stock that ends up in the tube, times its RFU."""
    rhodamine = fluorescein = 0.0
    for name, uL in picks.items():
        _, r, f = sources[name]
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
    prep = []
    for name, (well, r, f) in sources.items():
        drawn = sum(picks.get(name, 0) for picks in recipes.values())
        stocks = make_up(r, f, drawn + DEAD_VOLUME)
        prep.append([well, f"{r:g}", f"{f:g}", sum(stocks), *stocks])
    write(SOURCES_CSV, ["well", "rhodamine", "fluorescein", "fill",
                        "rhodamine_stock_uL", "fluorescein_stock_uL"], prep)
    print(f"Wrote {len(recipes)} tubes to {RECIPES_CSV.name} and {EXPECTED_CSV.name}, "
          f"and the fills to {SOURCES_CSV.name}")
