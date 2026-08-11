import numpy as np
import pandas as pd
import re
import csv
from collections import Counter
from datetime import datetime
from pathlib import Path
#-----------------------------------------------------------------------------------------------------

#the stats this module appends; excluded from the 'Bl' search so re-running on an
#already-filtered file doesn't fold Blank_mean back into its own average
BLANK_STAT_COLS = ["Blank_mean", "Blank_std", "Blank_mean_plus_3std"]

def blankfilter(merged_csv):
    #takes the path peakIDmerge returned, adds per-row blank stats, writes it back in place
    merged_csv = Path(merged_csv)
    df = pd.read_csv(merged_csv)

    #the blank injections - MeOHBl, MtdBl3/4/5, NoInjBl in the current MSDIAL export
    blanks = df.drop(columns=BLANK_STAT_COLS, errors="ignore").filter(like="Bl")
    if len(blanks.columns) == 0:
        raise ValueError(f"no columns containing 'Bl' found in {merged_csv}")

    #zeros are real non-detects, so they stay in the average and pull the blank level down
    df["Blank_mean"] = blanks.mean(axis=1)
    #sample std (ddof=1), the convention for a detection threshold from replicate blanks
    df["Blank_std"] = blanks.std(axis=1, ddof=1)
    df["Blank_mean_plus_3std"] = df["Blank_mean"] + 3 * df["Blank_std"]

    #ID samples
    #NOTE: this must be changed, hard coded for my sample set
    samples = df.filter(like="Neg")
    if len(samples.columns) == 0:
        raise ValueError(f"no columns containing 'Neg' - is this the right keyword?")

# adds new column for sample max 
#NOTE remove later?
    df["Sample_max"] = samples.max(axis=1)
    df["MaxSample/Bl"] = df["Sample_max"] / df["Blank_mean_plus_3std"]

# you can change how it's filetered- this is ~95% CI = avg + 3*std
    df = df[df["Sample_max"] > 10 * df["Blank_mean_plus_3std"]]


    #overwrites the merge output so one run leaves behind one file
    df.to_csv(merged_csv, index=False)
    print(f"Added blank stats over {len(blanks.columns)} blank columns ({', '.join(blanks.columns)}) to {merged_csv}")
    return df
