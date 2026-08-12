import numpy as np
import pandas as pd
import re
import csv
from collections import Counter
from datetime import datetime
from pathlib import Path

#-----------------------------------------------------------------------------------------------------

#NOTE: You will need to delete the top 4 rows of the MSDIAL Data file to get this to work properly
#NOTE: need to convert Retention time in sec to min, label new column as RT


#sheet names in the output workbook; blankfilter reads and rewrites both
SHEET_MERGED = "Merged"
SHEET_FILTERED = "Filtered"

#reads .xlsx/.xls with read_excel and anything else (.csv/.txt) with read_csv
def read_table(path):
    if path.suffix.lower() in (".xlsx", ".xls"):
        return pd.read_excel(path)
    return pd.read_csv(path)

def run_the_beast(MSD_file:str, SIRIUS_file:str, out_dir_name)->str:
    MSD = read_table(Path(MSD_file))
    SIRIUS_pd = read_table(Path(SIRIUS_file))

    output_dir = Path(out_dir_name)
    #creates ./output on first run so the merge doesn't fail on a fresh checkout
    output_dir.mkdir(parents=True, exist_ok=True)

    #timestamped name (local time) so each run keeps its own results, e.g.
    #2026_08_10_14_30_output_061626_SCRECsoil_Neg_PFASlib.csv
    timestamp = datetime.now().strftime("%Y_%m_%d_%H_%M")
    output_location = output_dir / f"{timestamp}_output.xlsx"

    #Update RT and M/Z merge windows
    rt_diff = 0.28 #95% CI RT diff btwn FullScan & AutoMSMS MSD stds
    mz_diff = 0.005 # 95% CI between MSDIAL m/z and SIRUIS m/z

    #----------------------------------------------------------------------------------------------------
    #compares each MSDial aligned feature with every SIRIUS, and selects only features within a Rt of 0.15
    #and the MLinivitro M/Z matches MSDial m/z peaks for a given aligned feature (error of 0.004 Sed, 0.004 Wtr)
    selected_matches = [] # will hold all SIRIUS features that were mactched with MSD featuers
    match_records = [] #one record per (MSD feature, SIRIUS id, SIRIUS match) - unmatched MSD features contribute none

    for label, row in MSD.iterrows():
        #make a dictionary to hold the key (name) and value (mechanistic target) pairs
        tmp_dict = {}
        for title, SIRIUS_row in SIRIUS_pd.iterrows():
            SIRIUS_matches = []
            #95% CI RT diff btwn FullScan & AutoMSMS MSD stds (Sed)
            if (abs(row["Average Rt(min)"] - SIRIUS_row["RT"])) < rt_diff:
                #Seperation based on 95% CI between MSDIAL m/z and SIRUIS m/z
                if abs((row["Average Mz"] - SIRIUS_row["ionMass"])) < mz_diff:
                    tmp2 = str(SIRIUS_row["id"])
                    #SIRIUS information you'd like included the dictionary/MSDIAL match
                    tmp = (SIRIUS_row["name"],SIRIUS_row["Compound_CID"],SIRIUS_row["formulaRank"],SIRIUS_row["SiriusScore"])
                    #Adds a new key(name) to the dictionary if it isn't already there
                    if tmp2 not in tmp_dict:
                        ML_matches = []
                        ML_matches.append(tmp) #Builds associated row.id, score pairing
                        tmp_dict.update({tmp2: ML_matches}) #updated dictionary with new match
                    else:
                        value = tmp_dict[tmp2] #gets list of values associated with a key(name)
                        value.append(tmp) #adds new row.ID, score with the same name match
                        tmp_dict.update({tmp2: value}) #updates dictionary with new match
        #flattens the dict into one record per match; an MSD feature with 2 SIRIUS hits yields 2 records,
        #and one with no hits yields none, so unmatched features drop out of the output entirely
        for sirius_id, ML_matches in tmp_dict.items():
            for name, Compound_CID, formulaRank, SiriusScore in ML_matches:
                match_records.append({
                    "MSD_row": label, #positional handle back into MSD, dropped before export
                    "sirius_id": sirius_id,
                    "name": name,
                    "Compound_CID": Compound_CID,
                    "formulaRank": formulaRank,
                    "SiriusScore": SiriusScore,
                })

    #-------------------------------------------------------------------------------------------------------------------------------

    #Next task: Sort the UA matches by the frequency of names. Keep only the 5 most frequent names for each MSD alignment
    match_cols = ["MSD_row", "sirius_id", "name", "Compound_CID", "formulaRank", "SiriusScore"]
    matches_df = pd.DataFrame(match_records, columns=match_cols)

    sirius_cols = [c for c in match_cols if c != "MSD_row"]

    #FILTERED sheet source: one row per match, the MSDIAL row repeated for each SIRIUS hit
    repeated_MSD = MSD.loc[matches_df["MSD_row"].tolist()].reset_index(drop=True)
    matched = pd.concat([repeated_MSD, matches_df.drop(columns="MSD_row").reset_index(drop=True)], axis=1)

    #MERGED sheet source: every MSDIAL feature exactly once. A feature with several SIRIUS hits
    #gets them joined with '; ' in each SIRIUS column rather than spread over extra rows, so this
    #sheet stays 1:1 with the MSDIAL export. Unmatched features keep empty SIRIUS cells.
    as_text = matches_df.copy()
    for c in sirius_cols:
        as_text[c] = as_text[c].apply(lambda v: "" if pd.isna(v) else str(v))
    collapsed = as_text.groupby("MSD_row")[sirius_cols].agg("; ".join)
    merged_all = MSD.join(collapsed)

    #two sheets in one workbook; blankfilter adds the stat columns and trims the Filtered sheet
    with pd.ExcelWriter(output_location, engine="openpyxl") as xl:
        merged_all.to_excel(xl, sheet_name=SHEET_MERGED, index=False)
        matched.to_excel(xl, sheet_name=SHEET_FILTERED, index=False)
    print(f"Wrote {len(merged_all)} merged rows and {len(matched)} matched rows "
          f"(from {matches_df['MSD_row'].nunique()} MSDIAL features) to {output_location}")

    # return file location of where we put the output
    return output_location

#----------------------
def peakIDmerge(file_name_list, output_dir) -> str:
    MSD_file = file_name_list[0]
    SIRIUS_file = file_name_list[1]
    return run_the_beast(MSD_file, SIRIUS_file, output_dir)
