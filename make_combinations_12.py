"""Write the 12-tube recipes, and the readings to expect, from sources_3x3.csv.

Run `python3 make_combinations_12.py`. It writes, next to this file:
  recipes_12.csv          what p1000_combinations_12.py makes (its RECIPES_CSV)
  expected_output_12.csv  well, 485/520 (fluorescein), 570/633 (rhodamine)

Each source well holds only its pure mix, rhodamine + fluorescein stock with
no water (fill = the two added up), so it runs dry fast. Every tube gets
PER_TUBE different source wells at random volumes, then water up to FINAL.
Sources are picked in proportion to what each well has left, and no well is
drawn below DEAD_VOLUME. The draw is seeded: the same SEED, the same CSV.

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
TUBES = [row + str(col) for row in "ABC" for col in range(1, 5)]  # A1-A4, B1-B4, C1-C4
PER_TUBE = 4
# uL a tube may take from one source: 20 is the P300's smallest, and 40 keeps
# all 48 draws within the 1800 uL the nine pure mixes hold.
VOLUMES = range(20, 41, 10)
DEAD_VOLUME = 20  # uL left in every source well
FINAL = 500
STOCK_RFU = {"485/520": 1, "570/633": 1}  # fluorescein, rhodamine


def read_sources():
    """{"50+100": (rhodamine uL, fluorescein uL, fill uL)} in file order."""
    with open(SOURCES_CSV, newline="") as file:
        return {f"{row['rhodamine']}+{row['fluorescein']}":
                (float(row["rhodamine"]), float(row["fluorescein"]), float(row["fill"]))
                for row in csv.DictReader(file)}


def draw(sources, attempts=1000):
    """{tube: {source name: uL}}, PER_TUBE sources per tube, within each fill."""
    rng = random.Random(SEED)
    for _ in range(attempts):
        left = {name: fill - DEAD_VOLUME for name, (_, _, fill) in sources.items()}
        recipes = {tube: {} for tube in TUBES}
        for picks in recipes.values():
            for _ in range(PER_TUBE):
                options = [name for name in left if name not in picks and left[name] >= min(VOLUMES)]
                if not options:
                    break
                name = rng.choices(options, weights=[left[name] for name in options])[0]
                picks[name] = rng.choice([uL for uL in VOLUMES if uL <= left[name]])
                left[name] -= picks[name]
        if all(len(picks) == PER_TUBE for picks in recipes.values()):
            return recipes
    raise ValueError("The source wells cannot supply every tube: lower VOLUMES or PER_TUBE.")


def expected(sources, picks):
    """The fraction of each stock that ends up in the tube, times its RFU."""
    rhodamine = fluorescein = 0.0
    for name, uL in picks.items():
        r, f, _ = sources[name]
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
