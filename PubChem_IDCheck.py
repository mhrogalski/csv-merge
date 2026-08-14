import numpy as np
import pandas as pd
import re
import csv
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path
from MSD_SIR_merge import SHEET_FILTERED
#---------------------------------------------

#where the CID list written for upload to PubChem lands - a scratch dir, separate from
#./output, since this file is a hand-off to the PubChem web form rather than a result
TEMP_DIR = "./temp"

PUG_REST = "https://pubchem.ncbi.nlm.nih.gov/rest/pug"

#cheap, one batched request for all CIDs at once. 'Title' is prefixed on the way into the
#sheet because it means the same thing as the tox stage's Compound_Name; the other three
#don't collide with anything already there, so they keep PubChem's own names.
IDENTITY_PROPS = ["Title", "InChIKey", "MolecularFormula", "MolecularWeight"]

#exact PubChem source strings - membership in the source is what "on the list" means here.
#These must match PubChem's SourceName values character for character; a string that is not
#a real source name silently makes every compound look absent rather than raising.
NORMAN_SOURCE = "NORMAN Suspect List Exchange"
TOX21_SOURCE = "Tox21"

#PubChem asks for no more than 5 requests/second, so pause between calls
REQUEST_PAUSE = 0.25

#PatentID and PubMedID lists run to megabytes for a well-studied compound (aspirin's patent
#list alone is ~3MB), so they are fetched one CID at a time with a long timeout. Asking for
#both at once, or for several CIDs at once, times out.
XREF_TIMEOUT = 120
BATCH_TIMEOUT = 60


#POSTs the CID list rather than putting it in the URL - a GET URL caps out around 200 CIDs,
#and PubChem documents POST as the route for longer ID lists. Returns parsed JSON, or None
#when PubChem reports the IDs unknown (404) or malformed (400) rather than raising.
def pug_post(path, cids, timeout):
    url = f"{PUG_REST}/{path}"
    data = urllib.parse.urlencode({"cid": ",".join(str(c) for c in cids)}).encode()
    req = urllib.request.Request(
        url, data=data, headers={"Content-Type": "application/x-www-form-urlencoded"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            return json.loads(response.read())
    except urllib.error.HTTPError as err:
        #404 = none of these CIDs have this kind of record, which is an answer, not a failure
        if err.code in (400, 404):
            return None
        raise


#one batched request for the identity properties; returns {cid: {prop: value}}
def fetch_identity(cids):
    payload = pug_post(
        f"compound/cid/property/{','.join(IDENTITY_PROPS)}/JSON", cids, BATCH_TIMEOUT)
    if payload is None:
        return {}
    return {row["CID"]: {p: row.get(p) for p in IDENTITY_PROPS}
            for row in payload["PropertyTable"]["Properties"]}


#one batched request returning {cid: set of source names}. Both the NORMAN and the Tox21
#check read the same SourceName payload, so it is fetched once rather than once per list.
#SourceName is small enough per compound (hundreds of entries) to batch safely.
def fetch_sources(cids):
    payload = pug_post("compound/cid/xrefs/SourceName/JSON", cids, BATCH_TIMEOUT)
    if payload is None:
        return {}
    return {row["CID"]: set(row.get("SourceName", []))
            for row in payload["InformationList"]["Information"]}


#length of one xref list for one CID. None means the count could not be established, which is
#kept distinct from 0 - "PubChem has no patents for this compound" is not "we never found out".
#The usual cause of None is PubChem answering 504 PUGREST.Timeout: for a heavily patented
#compound it refuses to assemble the list at all, so retrying or waiting longer does not help.
def fetch_xref_count(cid, xref):
    try:
        payload = pug_post(f"compound/cid/xrefs/{xref}/JSON", [cid], XREF_TIMEOUT)
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError):
        return None
    if payload is None:
        return 0
    entries = payload["InformationList"]["Information"]
    return len(entries[0].get(xref, [])) if entries else 0


#builds one row per unique CID. Queried on uniques, not on sheet rows, because the same CID
#can appear against more than one feature and PubChem should only be asked once.
def fetch_pubchem_records(cids):
    identity = fetch_identity(cids)
    time.sleep(REQUEST_PAUSE)
    sources = fetch_sources(cids)

    records = []
    for cid in cids:
        time.sleep(REQUEST_PAUSE)
        patents = fetch_xref_count(cid, "PatentID")
        time.sleep(REQUEST_PAUSE)
        references = fetch_xref_count(cid, "PubMedID")
        props = identity.get(cid)
        #None, not False, when the CID is missing from the SourceName response - "not on the
        #list" has to stay distinguishable from "never got an answer for this CID"
        srcs = sources.get(cid)
        records.append({
            "Compound_CID": cid,
            "PubChem_Title": (props or {}).get("Title"),
            "InChIKey": (props or {}).get("InChIKey"),
            "MolecularFormula": (props or {}).get("MolecularFormula"),
            "MolecularWeight": (props or {}).get("MolecularWeight"),
            "Patent_Count": patents,
            "Reference_Count": references,
            "NORMAN_List": None if srcs is None else NORMAN_SOURCE in srcs,
            "Tox21_List": None if srcs is None else TOX21_SOURCE in srcs,
            #'ok' only when PubChem actually returned identity for the CID; 'not_found'
            #means the CID is a positive integer that PubChem does not know
            "PubChem_Status": "ok" if props else "not_found",
        })
    out = pd.DataFrame(records)
    #Int64 so a missing count stays blank rather than making the whole column float
    for col in ("Compound_CID", "Patent_Count", "Reference_Count"):
        out[col] = out[col].astype("Int64")
    #NORMAN_List is deliberately left as object holding True/False/None rather than cast to
    #pandas' 'boolean' dtype: openpyxl writes a nullable boolean out as 1.0/0.0, while plain
    #Python bools become real TRUE/FALSE cells in the sheet
    return out


def CIDcheck(filtered, merged_xlsx):
    merged_xlsx = Path(merged_xlsx)
    temp_dir = Path(TEMP_DIR)
    temp_dir.mkdir(parents=True, exist_ok=True)

    cids = filtered["Compound_CID"]
    #minute-resolution like the other stages, so two runs in one minute overwrite each other
    cid_csv = temp_dir / f"{datetime.now().strftime('%Y_%m_%d_%H_%M')}_CIDs.csv"
    #header=False - PubChem's ID-list upload wants bare CIDs, one per line, no column name
    cids.to_csv(cid_csv, index=False, header=False)

    #a single non-positive CID makes PUG REST reject the whole batch with HTTP 400, taking
    #every valid CID down with it, so they are filtered out before anything is requested
    valid = cids.dropna().astype("Int64")
    valid = valid[valid > 0]
    queryable = sorted(set(int(c) for c in valid))

    cid_checked = (fetch_pubchem_records(queryable) if queryable
                   else pd.DataFrame(columns=["Compound_CID"]))
    cid_checked["Compound_CID"] = cid_checked["Compound_CID"].astype("Int64")

    #merge, not concat - concat aligns on position, which would attach PubChem's rows to the
    #wrong features. One row per unique CID on the right, so row count is unchanged.
    merged_filt = pd.merge(filtered, cid_checked, on="Compound_CID", how="left")

    #rows never sent get their own reason, so a blank PubChem column is always explainable
    never_sent = pd.Series(
        np.where(merged_filt["Compound_CID"].isna(), "no_cid", "invalid_cid"),
        index=merged_filt.index)
    merged_filt["PubChem_Status"] = merged_filt["PubChem_Status"].fillna(never_sent)

    #the left merge leaves NaN, not None, on rows with no PubChem record - openpyxl writes
    #None as an empty cell but NaN as the text 'nan', so swap them back
    merged_filt["NORMAN_List"] = merged_filt["NORMAN_List"].where(
        merged_filt["NORMAN_List"].notna(), None)
    
    merged_filt["Tox21_List"] = merged_filt["Tox21_List"].where(
            merged_filt["Tox21_List"].notna(), None)


    #the modified frame replaces the Filtered sheet; every other sheet is read and written
    #back untouched, since openpyxl drops any sheet the writer doesn't emit
    sheets = pd.read_excel(merged_xlsx, sheet_name=None)
    sheets[SHEET_FILTERED] = merged_filt
    with pd.ExcelWriter(merged_xlsx, engine="openpyxl") as xl:
        for sheet_name, frame in sheets.items():
            frame.to_excel(xl, sheet_name=sheet_name, index=False)

    status = merged_filt["PubChem_Status"].value_counts().to_dict()
    #blank counts on an otherwise-ok row mean PubChem refused to serve that list (504)
    unavailable = (merged_filt["PubChem_Status"].eq("ok")
                   & (merged_filt["Patent_Count"].isna()
                      | merged_filt["Reference_Count"].isna())).sum()
    print(f"'{SHEET_FILTERED}' sheet: {len(merged_filt)} rows. "
          f"Wrote {cids.notna().sum()} CIDs to {cid_csv}; "
          f"queried {len(queryable)} unique CIDs on PUG REST; status {status}; "
          f"{unavailable} rows PubChem could not count (504 on the xref list)")
    return merged_filt
