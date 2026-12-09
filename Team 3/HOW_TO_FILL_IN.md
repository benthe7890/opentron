# How to fill in the two CSVs

The protocol does no OD600 arithmetic. You work the volumes out in Excel as you do now,
and these two files tell the robot where everything is and how much to move.

You can fill them in by hand, or give this file and the two templates to an AI assistant
along with your volume sheet and your stock-to-well map, and have it return the finished
CSVs. Either way the rules below are what the protocol enforces.

---

## 1. `sources_19_template.csv` — what is in each source well

| column | what goes in it |
| --- | --- |
| `mix` | the stock's name, spelled exactly as you will spell it in the other file |
| `well` | its position in the source plate, `A1`–`D6` |
| `fill` | how many µL you put in that well before the run |

One row per stock. Replace `stock_01`… with your own names.

**`fill` must be what you actually put in the well.** For the current 24 combinations
every well needs at least 1500 µL, because the tip has to stay under the surface at the
last draw; more is fine, up to what the well holds. Put in too little and the protocol
stops before touching anything.

## 2. `recipes_24_template.csv` — how much of each stock goes in each tube

| column | what goes in it |
| --- | --- |
| `tube` | the destination position, `A1`–`D6` |
| `final` | the total volume that tube should end up at, in µL |
| one column per stock | µL of that stock for that tube; **leave blank if it is not used** |

One row per destination.

**You never type the diluent.** The protocol works it out as `final` minus the stocks in
that row, so there is no second number that can disagree with your sheet.

Example row — tube `A1` to 1500 µL from four stocks, the rest blank:

```
tube,final,stock_01,stock_02,stock_03,stock_04,stock_05,…
A1,1500,31.3,32.1,32.9,24.0,,…
```

---

## Rules

Save both from Excel as **CSV UTF-8 (comma delimited)**. Numbers only — no units, no
thousands separators.

Must hold, or the run stops with a message naming the tube or stock:

- every stock column name in the recipe file appears as a `mix` in the source file,
  spelled identically
- no tube listed twice
- `final` fits the tube (2000 µL in the 2 mL rack)
- the stocks in a row add up to no more than `final`
- every dose is between **20 and 300 µL**
- the diluent left over (`final` minus the stocks) is either zero or **at least 100 µL**
- each source `fill` covers what the run draws from that well

Must hold, and nothing checks them:

- each stock name appears once in the source file, and no two stocks share a `well`
- no negative numbers — a negative dose is silently ignored, not rejected
- no stock is named `water`, which is reserved for the derived diluent
- **every tube has a row for every stock it needs.** A blank means "not used", so a
  missing entry is absorbed by the diluent: the tube still reaches exactly `final` and
  the run looks clean. Check each tube's component count before starting.
