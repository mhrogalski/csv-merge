import numpy as np
import pandas as pd
import re
import csv
from collections import Counter
from datetime import datetime
from pathlib import Path
from MSD_SIR_merge import SHEET_FILTERED
#----------------------------
#Import PubChem tox data as df, then merge into mega sheet
#NOTE - manually added ID column headers in downloaded CVS
PPAR = "./Tox/Tox_test1.csv"
ER = "./Tox/Tox_test2.csv"
AR = "./Tox/Tox_test3.csv"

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
def toxcheck(filtered, merged_xlsx):
    merged_xlsx = Path(merged_xlsx)
    #PPAR_Activity_Type is dropped in the collapse - it is 'Potency' on every row that has one,
    #so it says nothing per CID; the *_Activity_Value columns are those potencies
    PPAR_df = collapse_tox(pd.read_csv(PPAR),"PPAR","PPAR_Activity","PPAR_Activity_Value","BioAssay_AID")
    ER_df = collapse_tox(pd.read_csv(ER),"ER","ER_Activity","ER_Activity_Value","ER_BioAssay_AID")
    AR_df = collapse_tox(pd.read_csv(AR), "AR", "AR_Activity", "AR_Activity_Value", "AR_BioAssay_AID")

    #both sides are now one row per CID, so this outer merge is 1:1 - no duplicate CIDs
    merged_1 = pd.merge(PPAR_df,ER_df,on="Compound_CID",how="outer",suffixes=("_ppar","_er"))
    merged_ref = pd.merge(merged_1, AR_df,on="Compound_CID",how="outer",suffixes=("_ppar","_er", "_ar"))
    #one Compound_Name instead of the _ppar/_er pair; a CID absent from one file has it in the other
    merged_ref["Compound_Name"] = merged_ref.pop("Compound_Name_ppar").combine_first(
        merged_ref.pop("Compound_Name_er"))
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
