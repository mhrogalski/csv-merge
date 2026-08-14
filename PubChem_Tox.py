import numpy as np
import pandas as pd
import re
import csv
from collections import Counter
import tkinter as tk
from tkinter import filedialog
from datetime import datetime
from pathlib import Path
from MSD_SIR_merge import SHEET_FILTERED
#----------------------------
#Import PubChem tox data as df, then merge into mega sheet
#NOTE - manually added prefix to column headers in downloaded CVS

#Function to select multiple tox csv files
def select_tox_files():
    root = tk.Tk()
    root.withdraw()

    tox_files = filedialog.askopenfilenames(title="Select Tox CSV files",
                                            initialdir="./Tox",
                                            filetypes=[
                                                ("CSV files", "*.csv"),
                                                ("All files", "*.*")])
    
    root.destroy()

    if not tox_files:
        raise SystemExit("No Tox CSV files selected.")
    return [Path(f) for f in select_tox_files]

#activity labels ranked worst to best, so max() picks the strongest call a CID got
ACTIVITY_ORDER = ["Unspecified", "Inconclusive", "Active"]

#The tox CSVs carry one row per (CID, bioassay) - up to 7 assays per CID in PPAR, 15 in ER -
#so merging them raw gives a cross product (~1.8M rows). This collapses each file to exactly
#one row per CID first. About half the CIDs have assays that disagree on the label, so the
#counts ride along with the collapsed call rather than the disagreement vanishing silently.
def collapse_tox(df, prefix, activity_col, value_col, aid_col):
    is_active = df[activity_col].eq("Active")
    work = df.assign(
        _act=pd.Categorical(df[activity_col], categories=ACTIVITY_ORDER, ordered=True),
        _is_active=is_active,
        #potency read only off assays that actually called the compound Active - the raw
        #column also carries values on Inconclusive rows, which mean something different
        _active_value=df[value_col].where(is_active),
        _active_aid=df[aid_col].where(is_active),
    )
    g = work.groupby("Compound_CID")
    out = pd.DataFrame({
        #verified constant within a CID in both files, so first() loses nothing
        "Compound_Name": g["Compound_Name"].first(),
        f"{prefix}_Activity": g["_act"].max().astype(str),
        #measurements, not distinct AIDs - a CID can be tested several times within one assay,
        #so counting AIDs would let n_Active + n_Inconclusive exceed the total
        #most potent confirmed hit; empty when no assay called this CID Active
        f"{prefix}_Activity_Value": g["_active_value"].min(),
        f"{prefix}_BioAssay_AID": g["_active_aid"].apply(
            lambda s: ";".join(str(int(a)) for a in s.dropna().unique())
        ),
    }).reset_index()
    out["Compound_CID"] = out["Compound_CID"].astype("Int64")
    return out

#SIRIUS reports pubchemids as a ';'-separated list of candidate CIDs ("101793196;3473;442793"),
#while merged_ref keys on one integer CID, so the list has to become one row per CID before
#the merge has a key to work on. Features with no pubchemids keep a single row with <NA>.
def explode_pubchem_cids(df):
    cids = df["Compound_CID"].apply(
        lambda v: [] if pd.isna(v) else [c.strip() for c in str(v).split(";") if c.strip()]
    )
    out = df.assign(Compound_CID=cids).explode("Compound_CID")
    #Int64 (nullable) on both sides of the merge - the tox CSVs read as float64 because
    #the outer merge leaves NaN in Compound_CID, and float keys won't match int keys
    out["Compound_CID"] = pd.to_numeric(out["Compound_CID"], errors="coerce").astype("Int64")
    return out

#takes the frame blankfilter returned plus the workbook it came from, and writes the
#tox-annotated version back over the Filtered sheet
def toxcheck(filtered, merged_xlsx, tox_files):
    merged_xlsx = Path(merged_xlsx)
    #PPAR_Activity_Type is dropped in the collapse - it is 'Potency' on every row that has one,
    #so it says nothing per CID; the *_Activity_Value columns are those potencies
    tox_dfs = []

    for tox_file in tox_files:
        #Read csv
        df = pd.read_csv(tox_file)
        #use file name as prefix
        prefix = tox_file.stem

        tox_df = collapse_tox(
            df,
            prefix,
            "Activity",
            "Activity_Value",
            "BioAssay_AID"
        )
        tox_dfs.append(tox_df)

    #merge array of tox dfs into one big df using a loop
    merged_ref = tox_dfs[0]

    for tox_df in tox_dfs[1:]:
        merged_ref = pd.merge(
            merged_ref,
            tox_df,
            on="Compound_CID",
            how="outer"
        )

    #keep 1 Compound_Name colmn
    name_columns = [col for col in merged_ref.columns if col.startswith("Compound_Name")]

    if name_columns:
        merged_ref["Compound_Name"] = merged_ref[name_columns].bfill(axis=1).iloc[:,0]

        #remove duplivate name columns
        duplicate_name_columns = [
            col for col in name_columns if col !="Compound_Name"
        ]

        merged_ref = merged_ref.drop(columns=duplicate_name_columns)

    merged_ref["Compound_CID"] = merged_ref["Compound_CID"].astype("Int64")
#import filtered data
    #every sheet, so the ones this module doesn't touch survive the rewrite below
    filtered = explode_pubchem_cids(filtered)

    #left, not outer - the filtered features are the anchor, so a feature with no tox record
    #keeps its row with empty activity columns, and the ~1.8M merged_ref rows that match
    #nothing in this dataset stay out of the sheet
    merged_filt = pd.merge(filtered,merged_ref, on="Compound_CID",how="left",indicator=True)

    #counted off the merge indicator rather than a tox column name, since the two CSV
    #share only Compound_Name so which columns get an _x/_y suffix is easy to guess wrong
    hits = (merged_filt["_merge"] == "both").sum()
    merged_filt = merged_filt.drop(columns="_merge")
    
    activity_cols = [col for col in merged_filt.columns if "Activity" in col]
    merged_filt["Any_Active"] = merged_filt[activity_cols].eq("Active").any(axis=1)
    merged_filt["Num_Active"] = merged_filt[activity_cols].eq("Active").sum(axis=1)

    #the annotated frame replaces the Filtered sheet; every other sheet is read and written
    #back untouched, since openpyxl drops any sheet the writer doesn't emit
    sheets = pd.read_excel(merged_xlsx, sheet_name=None)
    sheets[SHEET_FILTERED] = merged_filt
    with pd.ExcelWriter(merged_xlsx, engine="openpyxl") as xl:
        for sheet_name, frame in sheets.items():
            frame.to_excel(xl, sheet_name=sheet_name, index=False)

    print(f"'{SHEET_FILTERED}' sheet: {len(merged_filt)} rows after exploding "
          f"pubchemids to one row per CID; {hits} carry a PPAR/ER/AR tox record.")
    return merged_filt
