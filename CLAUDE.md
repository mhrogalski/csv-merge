# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

A mass-spectrometry data pipeline in one module, `MSD_SIR_merge.py`. It matches features from an **MSDIAL** alignment export against **SIRIUS** structure annotations by retention time and m/z, then writes a CSV of the matches.

There is no package, no test suite, no build step, and no dependency manifest.

## Entry points

The module is **import-only** — it defines functions and calls nothing at module level, so `python MSD_SIR_merge.py` exits 0 having done nothing. There is no `__main__` block. To run the pipeline, call it:

```python
from MSD_SIR_merge import peakIDmerge

out_path = peakIDmerge(["./input/<MSDIAL>.csv", "./input/<SIRIUS>.csv"], "./output")
```

- `peakIDmerge(file_name_list, output_dir)` — the intended entry point. `file_name_list` is positional: **element 0 is MSDIAL, element 1 is SIRIUS**. Swapping them fails with a `KeyError` on a column name, not a clear error.
- `run_the_beast(MSD_file, SIRIUS_file, out_dir_name)` — does the actual work; call directly if you want named arguments.

Both return the path of the CSV they wrote. Nothing validates that `output_dir` is writable beyond `mkdir(parents=True, exist_ok=True)`.

Dependencies are expected to be present in the ambient interpreter (currently Python 3.14, pandas 3.x, numpy 2.x). `openpyxl` is **not** installed — install it before passing `.xlsx` paths, or `read_table()` will raise `ImportError`.

`.vscode/launch.json` provides a stock "Python Debugger: Current File" config, which given the above will run the module to completion without executing the pipeline.

## Data flow

Everything below happens inside `run_the_beast()`; the tolerance windows and all intermediate state are function-local.

1. The `MSD_file` / `SIRIUS_file` arguments are read via `read_table()`, a module-level helper that dispatches on file extension to `pd.read_excel` or `pd.read_csv`.
2. A nested loop compares **every** MSDIAL row against **every** SIRIUS row — O(n×m), fine at current scale, the thing to fix first if inputs grow.
3. A match requires *both* tolerances to pass:
   - `rt_diff = 0.28` min — `Average Rt(min)` vs SIRIUS `RT`
   - `mz_diff = 0.005` Da — `Average Mz` vs SIRIUS `ionMass`

   These are 95% CI values derived from standards; treat them as scientific parameters, not arbitrary constants.
4. Matches for one MSDIAL row collect into a dict keyed by SIRIUS `id`, valued by a list of `(name, pubchemids, formulaRank, SiriusScore)` tuples. Add fields to that tuple to carry more SIRIUS columns through — but update the unpacking in the flattening loop and `match_cols` to match.
5. That dict is flattened into `match_records`, **one record per (MSDIAL feature, SIRIUS id, match tuple)**. Unmatched features contribute zero records and disappear from the output; a feature with two SIRIUS hits contributes two rows carrying identical MSDIAL columns.
6. `MSD.loc[matches_df["MSD_row"]]` repeats the MSDIAL rows to match, and a `concat(axis=1)` glues the SIRIUS columns alongside.

On the sample data this yields **26 rows from 24 matched features**, out of 2255 MSDIAL features — the output is a small match table, not the full alignment.

## Invariants worth preserving

**`MSD_row` carries the join.** The flattening loop stashes the MSDIAL row label in each record, and `MSD.loc[...].reset_index(drop=True)` uses it to repeat source rows before the positional `concat`. Both sides must be index-reset for that concat to line up — dropping either `reset_index` silently reintroduces NaN-filled rows.

**Rows are no longer 1:1 with MSDIAL features.** Anything downstream that assumes one row per feature, or that counts rows to count features, needs `Alignment ID` (which survives in the output) to deduplicate.

**Required input columns.** MSDIAL: `Average Rt(min)`, `Average Mz`. SIRIUS: `RT`, `ionMass`, `id`, `name`, `pubchemids`, `formulaRank`, `SiriusScore`.

## Manual preprocessing the script assumes

Both are documented as `#NOTE` comments and are not enforced in code — the script fails with confusing `KeyError`s if they're skipped:

- Delete the **top 4 rows** of the MSDIAL export so the real header lands on row 1.
- Convert SIRIUS retention time from **seconds to minutes** and name the column `RT`.

## Output

Written to `<output_dir>/<YYYY_MM_DD_HH_MM>_output.csv`, with the directory created on demand and the timestamp taken from local time. Both `input/` and `output/` are gitignored, so a fresh clone has no data.

The timestamp is minute-resolution and the name encodes nothing about the inputs, so two runs over different datasets within the same minute silently overwrite each other.

Columns are the 133 MSDIAL columns followed by five match columns: `sirius_id`, `name`, `pubchemids`, `formulaRank`, `SiriusScore`. Written with `index=False`.

Note that `Unnamed: 37`–`Unnamed: 39` in the output are **empty trailing columns present in the MSDIAL export itself**, not a pandas index artifact.

## Known gaps between comments and code

The script's comments over-describe it. Don't trust them as a spec:

- `#Next task: Sort the UA matches by the frequency of names. Keep only the 5 most frequent` is **unimplemented**.
- Because SIRIUS `id` is unique per row (37/37 in the sample), the `else` branch that appends to an existing dict key never executes with current inputs — so the inner `for ... in ML_matches` loop always runs exactly once. It exists so duplicate ids would flatten to one row per tuple rather than hiding a list in a cell.
- `numpy`, `re`, `csv`, and `Counter` are imported but unused — leftovers from the unimplemented frequency ranking. `selected_matches` and the inner `SIRIUS_matches` are likewise vestigial.
- `run_the_beast` and `peakIDmerge` are annotated `-> str` but return a `pathlib.Path`. Callers doing string operations on the result will break.
