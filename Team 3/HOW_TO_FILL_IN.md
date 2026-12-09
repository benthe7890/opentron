# How to fill in the two CSVs

You work the volumes out elsewhere as you do now eg. in Excel,
and these two files tell the robot where everything is and how much to move.

You can fill them in by hand, or give this file and the two templates to an AI assistant
along with your volume sheet and your stock-to-well map, and have it return the finished
CSVs.

---

## 1. `sources_19_template.csv` — what is in each source well

| column | what goes in it |
| --- | --- |
| `mix` | the stock's name, spelled exactly as you will spell it in the other file |
| `well` | its position in the source plate, `A1`–`D6` |
| `fill` | how many µL you put in that well before the run |

One row per stock. Replace `stock_01`… with your own names.

**`fill` must be what you actually put in the well.** The template says 2000 µL; the minimum for the current 24 combinations is about 1500, because the tip has to stay under the surface at the last draw. Put in too little and the protocol stops before touching anything.

## 2. `recipes_24_template.csv` — how much of each stock goes in each tube

| column | what goes in it |
| --- | --- |
| `tube` | the destination position, `A1`–`D6` |
| `final` | the total volume that tube should end up at, in µL |
| one column per stock | µL of that stock for that tube; **leave blank if it is not used** |

One row per destination. **Every dose must be between 20 and 300 µL**, and what is left over for the diluent must be at least 100 µL —> those are the pipettes' limits.

**A row with all stock cells blank requests diluent only.** Delete rows for destinations you do not want to prepare.

**You never type the diluent.** The protocol works it out as `final` minus the stocks in
that row, so there is no second number that can disagree with your sheet.

Each stock column heading in the recipe CSV must exactly match a value in the source CSV's `mix` column. The protocol matches on the names and stops if it meets one it does not know.

