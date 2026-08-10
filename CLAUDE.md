# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

A single-script mass-spectrometry data pipeline. It matches features from an **MSDIAL** alignment export against **SIRIUS** structure annotations by retention time and m/z, then writes the MSDIAL table back out with the SIRIUS hits appended as an extra column.

There is no package, no test suite, no build step, and no dependency manifest.

## Commands

```powershell
python MSD_SIR_merge.py        # the entire pipeline; ~2255 x 37 rows runs in seconds
```

Dependencies are expected to be present in the ambient interpreter (currently Python 3.14, pandas 3.x, numpy 2.x). `openpyxl` is **not** installed — install it before pointing the inputs at `.xlsx` files, or `read_table()` will raise `ImportError`.

`.vscode/launch.json` provides a stock "Python Debugger: Current File" config.

## Data flow

1. `MSD_file` / `SIRIUS_file` (hardcoded paths at the top of the script) are read via `read_table()`, which dispatches on file extension to `pd.read_excel` or `pd.read_csv`.
2. A nested loop compares **every** MSDIAL row against **every** SIRIUS row — O(n×m), fine at current scale, the thing to fix first if inputs grow.
3. A match requires *both* tolerances to pass:
   - `rt_diff = 0.28` min — `Average Rt(min)` vs SIRIUS `RT`
   - `mz_diff = 0.005` Da — `Average Mz` vs SIRIUS `ionMass`

   These are 95% CI values derived from standards; treat them as scientific parameters, not arbitrary constants.
4. Matches for one MSDIAL row collect into a dict keyed by SIRIUS `id`, valued by a list of `(name, pubchemids, formulaRank, SiriusScore)` tuples. Add fields to that tuple to carry more SIRIUS columns through.
5. `pd.DataFrame(matches)` + `pd.concat([MSD, matches_df], axis=1)` produces the output.

## Invariants worth preserving

**One list entry is appended per MSDIAL row, match or not.** Unmatched rows carry an empty dict (`{}` — 2231 of 2255 rows in the sample data). The final `concat(axis=1).reindex(MSD.index)` is purely positional, so skipping non-matching rows would silently misalign every annotation against the wrong feature. This is the easiest way to break the script while it still appears to run.

**Required input columns.** MSDIAL: `Average Rt(min)`, `Average Mz`. SIRIUS: `RT`, `ionMass`, `id`, `name`, `pubchemids`, `formulaRank`, `SiriusScore`.

## Manual preprocessing the script assumes

Both are documented as `#NOTE` comments and are not enforced in code — the script fails with confusing `KeyError`s if they're skipped:

- Delete the **top 4 rows** of the MSDIAL export so the real header lands on row 1.
- Convert SIRIUS retention time from **seconds to minutes** and name the column `RT`.

## Output

Written to `./output/<YYYY_MM_DD_HH_MM>_output_<MSD input stem>.csv`, with the directory created on demand and the timestamp taken from local time. Both `input/` and `output/` are gitignored, so a fresh clone has no data.

Two quirks in the file, both from `to_csv` defaults and the DataFrame construction — preserved deliberately, but likely to confuse anyone opening the CSV:

- The match column is named `0` and holds a **stringified Python dict**, not parsed fields.
- The pandas index is written as a leading `Unnamed: 0` column (135 columns out vs 133 in).

## Known gaps between comments and code

The script's comments over-describe it. Don't trust them as a spec:

- `#Next task: Sort the UA matches by the frequency of names. Keep only the 5 most frequent` is **unimplemented**.
- The closing comment claims columns for "EI spectrum split", "a list of max masses", and "the 5 most frequent UA matches". None exist.
- Because SIRIUS `id` is unique per row (37/37 in the sample), the `else` branch that appends to an existing dict key never executes with current inputs.
- `numpy`, `re`, `csv`, and `Counter` are imported but unused — leftovers from the unimplemented frequency ranking.
