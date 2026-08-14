import numpy as np
import pandas as pd
import re
import csv
from collections import Counter
from datetime import datetime
from pathlib import Path
from tkinter import simpledialog
from MSD_SIR_merge import SHEET_MERGED, SHEET_FILTERED
#-----------------------------------------------------------------------------------------------------

#the stats this module appends; excluded from the 'Bl' search so re-running on an
#already-filtered file doesn't fold Blank_mean or MaxSample/Bl back into its own average
BLANK_STAT_COLS = ["Blank_mean", "Blank_std", "Blank_mean_plus_3std", "Sample_max", "MaxSample/Bl"]

#threshold multiplier - a feature is kept when its biggest sample beats this many blank thresholds
BLANK_MULTIPLIER = 10

def add_blank_stats(df, source, blank_label, sample_label):
   
    #adds the blank/sample stat columns in place and returns the same frame
    #the blank injections - MeOHBl, MtdBl3/4/5, NoInjBl in the current MSDIAL export
    blanks = df.drop(columns=BLANK_STAT_COLS, errors="ignore").filter(like=blank_label)
    if len(blanks.columns) == 0:
        raise ValueError(f"no columns containing blank label found in {source}")

    #zeros are real non-detects, so they stay in the average and pull the blank level down
    df["Blank_mean"] = blanks.mean(axis=1)
    #sample std (ddof=1), the convention for a detection threshold from replicate blanks
    df["Blank_std"] = blanks.std(axis=1, ddof=1)
    df["Blank_mean_plus_3std"] = df["Blank_mean"] + 3 * df["Blank_std"]

    #ID samples
    #NOTE: this must be changed, hard coded for my sample set
    samples = df.drop(columns=BLANK_STAT_COLS, errors="ignore").filter(like=sample_label)
    if len(samples.columns) == 0:
        raise ValueError(f"no columns containing sample label in {source} - is this the right keyword?")

    # adds new column for sample max
    #NOTE remove later?
    df["Sample_max"] = samples.max(axis=1)
    #inf where every blank read zero, i.e. the threshold is 0 and any signal clears it
    df["MaxSample/Bl"] = df["Sample_max"] / df["Blank_mean_plus_3std"]
    return df

def blankfilter(merged_xlsx):
     #input what common text label IDs blanks vs samples for filtering
    blank_label = simpledialog.askstring("Input Prompt", "What should be used to pick out blanks" \
        "(must be in all blank files)?")
    sample_label = simpledialog.askstring("Input Prompt", "What should be used to pick out samples" \
        "(must be in all sample files)?")
    #takes the workbook peakIDmerge returned, adds blank stats to both sheets, and trims
    #the Filtered sheet to the rows that clear the blank threshold. The Merged sheet keeps
    #every MSDIAL feature so nothing is lost - only the second sheet is filtered.
    merged_xlsx = Path(merged_xlsx)
    sheets = pd.read_excel(merged_xlsx, sheet_name=None)

    merged_all = add_blank_stats(sheets[SHEET_MERGED], SHEET_MERGED, blank_label, sample_label)
    matched = add_blank_stats(sheets[SHEET_FILTERED], SHEET_FILTERED, blank_label, sample_label)

    # you can change how it's filetered- this is ~95% CI = avg + 3*std
    filtered = matched[matched["Sample_max"] > BLANK_MULTIPLIER * matched["Blank_mean_plus_3std"]]

    #rewrites both sheets so one run leaves behind one workbook
    with pd.ExcelWriter(merged_xlsx, engine="openpyxl") as xl:
        merged_all.to_excel(xl, sheet_name=SHEET_MERGED, index=False)
        filtered.to_excel(xl, sheet_name=SHEET_FILTERED, index=False)

    print(f"'{SHEET_MERGED}' sheet: {len(merged_all)} rows (all features, stats added). "
          f"'{SHEET_FILTERED}' sheet: {len(filtered)} of {len(matched)} matched rows "
          f"clear {BLANK_MULTIPLIER}x the blank threshold.")
    return filtered
