# Metal Sheet Optimizer

A local planning tool for arranging rectangular blanks on sheet metal. It compares a simple row-by-row layout with MaxRects packing, checks every placement against the cutting constraints, and shows the difference in sheets used and material utilization.

**The four-blank demo fits on one sheet at 92.16% utilization.** Row-by-row packing uses two sheets at 46.08% for the same order. On 80 synthetic development orders, the strongest fixed strategy completed 74 orders, compared with 50 for the row-by-row baseline. The [results](#measured-results) explain how those numbers were measured.

## Run locally

Tested on Windows with Python 3.13. From the project folder, run:

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m streamlit run app.py --server.address 127.0.0.1
```

If you already have `.venv`, start with the install command. Open [http://127.0.0.1:8501](http://127.0.0.1:8501). The demo order loads automatically. Set **Available sheets** to **1** and click **Run comparison**. The baseline places three blanks and reports **B2** as unplaced. The optimized layout places all four.

### Load your own order

Upload a UTF-8 CSV with these columns. Dimensions are in millimetres on a 0.1 mm grid. Use `0` to lock orientation or `0|90` to permit a quarter turn. Every row has a unique part ID and a positive whole-number quantity.

```csv
part_id,width_mm,height_mm,quantity,allowed_rotations_deg
A,580,480,2,0
B,380,480,2,0
```

Set the sheet dimensions, available quantity, grade, thickness, edge margin, and gap in the sidebar. Run the comparison, switch sheets, and export a **Placements CSV** for the full layout or a **Sheet SVG** for the selected sheet. Placement coordinates refer to the lower-left corner of a part after rotation.

### Enable optional plain-language entry

Copy [`.env.example`](.env.example) to `.env` if the file does not exist. Add your key after `OPENAI_API_KEY=` and restart Streamlit. The app defaults to `gpt-6-luna`. You can set `OPENAI_ORDER_MODEL` to use another compatible model. Git ignores the secret file.

Select **Describe your order** and try:

> I have one 1,000 × 1,000 mm sheet. I need two 580 × 480 mm blanks and two 380 × 480 mm blanks. Leave a 10 mm edge margin and a 10 mm gap. Keep the original orientation.

Click **Draft order**, review the editable parts and stock fields, then click **Confirm reviewed order** and **Run comparison**. An ambiguity such as missing units, gap, or rotation is meant to leave a field for the planner to resolve. Drafting sends the description to OpenAI. Use synthetic or approved order text. The CSV workflow runs locally without an API key.

## Features

| Feature | What it does |
|---|---|
| **Side-by-side layouts** | Compares labeled, same-scale drawings, sheet counts, completed quantities, utilization, and runtime. |
| **Independent validation** | Checks copy identity and quantity, permissible rotation, dimensions, sheet bounds, edge margins, and part spacing. |
| **Unplaced-part explanations** | Shows the required and usable dimensions when a part is too large. Reports insufficient stock or an unsuccessful search when applicable. |
| **Stock-cost comparison** | Tests the current stock size against an alternative and shows unused area and total cost for complete results. Enter both prices in the same currency. |
| **Offcut reuse** | Finds a rectangular edge-strip candidate. After the planner confirms it is physically available, a later order can try it when grade and thickness match. Inventory persists within the browser session. |
| **Order batching** | Compares separate and combined layouts for two orders that share stock and cutting rules. Combined part IDs retain the order prefix. |
| **Placement lock** | Fixes one copy at a chosen sheet, coordinate, and rotation, then packs around it and shows the effect on sheet usage. |
| **LLM-assisted entry** | Turns a description into a structured, editable draft. Confirmed inputs pass through the same parser, optimizer, and validator as CSV orders. |

## How it works

1. **Normalize the order.** Expand quantities into individual copies and convert decimal dimensions into integer tenths of a millimetre.
2. **Build the baseline.** The row-by-row method places parts from left to right in input order and moves on when a row fills.
3. **Search for a better arrangement.** MaxRects tracks available rectangular regions and splits any region a placement intersects. The app tries short-side fit and area fit with different part orderings. It keeps the checked layout that places the most copies and, among those, uses the fewest sheets.
4. **Validate and compare.** Geometry and copy counts are checked independently of the packer. Utilization is finished-part area divided by the gross area of all sheets used. Savings are shown when both compared layouts complete the same order.

## Measured results

### Four-blank demonstration

Both runs use 1,000 × 1,000 mm stock, a 10 mm edge margin, a 10 mm part gap, and locked orientations.

| Method | Copies placed | Sheets used | Utilization | Gross sheet area left outside finished parts |
|---|---:|---:|---:|---:|
| Row-by-row | 4/4 | 2 | 46.08% | 1,078,400 mm² |
| MaxRects | 4/4 | 1 | 92.16% | 78,400 mm² |

The optimized layout pairs one wide blank with one narrow blank on each row. It leaves **one sheet unopened**, reduces gross stock use by **1,000,000 mm²**, and improves utilization by **46.08 percentage points**. Unused area can include reusable material. Measuring scrap requires distinguishing recovered offcuts from discarded material.

### Development benchmark

The seeded benchmark covers 80 synthetic orders across five families, including repeated blanks, long strips, locked orientations, and tight stock limits.

| Strategy | Orders completed | Sheets on the 50 orders all methods completed | Net sheets saved vs. baseline | Wins / ties / losses vs. baseline |
|---|---:|---:|---:|---:|
| Row-by-row | 50/80 | 219 | — | — |
| MaxRects short-side fit | 73/80 | 181 | 38 (17.4%) | 28 / 21 / 1 |
| MaxRects area fit | 74/80 | 183 | 36 (16.4%) | 30 / 20 / 0 |

Sheet savings use the same 50 completed orders for all three methods. Short-side fit saved the most sheets on those orders. Area fit completed the most orders overall, so it was selected as the fixed strategy for the machine-learning evaluation. The benchmark runs each method independently and reports timings alongside its checked outcome.

### What the AI experiments showed

**Strategy selection.** A shallow scikit-learn decision tree used order features such as part counts, aspect ratios, rotation permissions, and stock pressure to select a MaxRects strategy. Tree depth was chosen on development families. On 40 reserved synthetic orders, the tree picked area fit every time. Both approaches completed **32/40** orders and used the same sheet count on every completed order. The tree added runtime, so **area fit remains the recommended single-strategy choice**.

**Order entry.** The optional OpenAI integration addresses a separate question: can planners enter a correct order faster in plain language? Automated tests cover the draft, review, and packing flow with simulated API responses. Live extraction quality and time savings still need to be measured.

The reported material savings come from synthetic tests. A historical job with an approved prior layout, real stock availability, and cutting constraints is the next step for estimating plant impact. The prototype covers rectangular layouts for independent cutting and is intended for planning review.

## Tech stack

| Layer | Technology |
|---|---|
| Dashboard | Streamlit and pandas |
| Packing and validation | Python, row-by-row packing, two MaxRects heuristics, integer geometry |
| Inputs and exports | CSV for parts and placements, JSON for stock profiles and scores, SVG for drawings |
| Strategy-selection experiment | scikit-learn decision tree and family-based cross-validation |
| Optional plain-language entry | OpenAI Responses API with structured output, configured through python-dotenv |
| Verification | Python `unittest`, Streamlit AppTest, seeded synthetic benchmarks |

## Screenshots

Save the captures under `docs/screenshots/` with the filenames below, then uncomment the matching image lines. The first three tell the quickest story. Use synthetic orders in any images you plan to share.

| Screenshot | What to capture |
|---|---|
| **`01-layout-comparison.png`** | Default sample with **two sheets available** and **Sheet 1** selected. Include both drawings, the **Sheets saved** banner, and the 46.08% and 92.16% utilization cards. Use this as the main image. |
| **`02-one-sheet-limit.png`** | Set **Available sheets** to **1** and rerun. Keep the baseline’s **B2** unplaced message and the optimized layout’s **4/4** count visible. |
| **`03-llm-order-review.png`** | Paste the sample description and click **Draft order**. Capture the editable part rows, stock fields, and **Confirm reviewed order** button before confirming. |
| **`04-stock-costs.png`** | Under **Planning tools**, compare current and alternative stock sizes. Include the size, sheets used, unused area, cost table, and lowest-cost result. |
| **`05-offcut-reuse.png`** | Save the baseline’s **Sheet 2** strip from the sample. Run a second CSV order for one 380 × 480 mm blank using the same material, try the offcut, and capture its layout with **Fresh sheets saved = 1**. |
| **`06-batch-and-lock.png`** | Use two captures side by side. For batching, run the sample split into one CSV containing the A blanks and one containing the B blanks. For locking, capture the locked coordinate and the new sheet count. |
| **`07-benchmark-and-ai.png`** | Capture the benchmark and selector terminal summaries. Keep the 80 development orders, 40 held-out orders, fixed-strategy name, and completion or savings lines visible. |

<!-- ![Baseline and optimized layouts with utilization metrics](docs/screenshots/01-layout-comparison.png) -->
<!-- ![One-sheet stock limit with B2 unplaced in the baseline](docs/screenshots/02-one-sheet-limit.png) -->
<!-- ![Editable plain-language order draft](docs/screenshots/03-llm-order-review.png) -->
<!-- ![Stock-size and cost comparison](docs/screenshots/04-stock-costs.png) -->
<!-- ![Offcut layout saving one fresh sheet](docs/screenshots/05-offcut-reuse.png) -->
<!-- ![Combined order and locked placement examples](docs/screenshots/06-batch-and-lock.png) -->
<!-- ![Development benchmark and held-out ML evaluation](docs/screenshots/07-benchmark-and-ai.png) -->

## Reproduce the results

```powershell
# Compare the four-blank order from the command line
.\.venv\Scripts\python.exe baseline.py examples/four_blanks.csv --stock examples/stock.json --optimize

# Rebuild the 80-order development scorecard
.\.venv\Scripts\python.exe -m benchmarks.run

# Rebuild the 40-order strategy-selection evaluation
.\.venv\Scripts\python.exe -m pip install -r requirements-ml.txt
.\.venv\Scripts\python.exe -m benchmarks.evaluate_selector

# Run the automated suite
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

The development runner writes `benchmark-results/development.csv` and `benchmark-results/summary.json`. The selector writes `holdout.csv`, `summary.json`, and `tree.txt` under `benchmark-results/selector/`. Both use seeded order families so layouts and completion outcomes can be compared across runs. Timing varies by machine and run.

## Repository map

```text
app.py                    Dashboard and layout comparison
planning_ui.py            Stock costs, offcuts, batch orders, and placement locks
order_draft_ui.py          Editable review of LLM-generated drafts
baseline.py               CLI for packing, comparison, and saved-layout validation
src/                      Order parsing, packing, validation, drawing, and planning
benchmarks/               Synthetic jobs, fixed-strategy scorecard, and ML evaluation
examples/                 Sample orders, a stock profile, and reference layouts
tests/                    Geometry, workflow, and benchmark regression checks
```
