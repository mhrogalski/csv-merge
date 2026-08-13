import MSD_SIR_merge, blankfilter, PubChem_Tox, PubChem_IDCheck
from pathlib import Path


##ADD YOUR FILE NAMES AND LOCATIONS
MSD_file = "./input/merge_MSDtest.csv"
SIRIUS_file = "./input/merge_SIRIUStest.csv"
OUTPUT_DIR = "./output"

if __name__ == '__main__':
    outfile_merge = MSD_SIR_merge.peakIDmerge([MSD_file,SIRIUS_file], OUTPUT_DIR)
    #print(outfilename)
    outfile_filt = blankfilter.blankfilter(outfile_merge)
    outfile_tox = PubChem_Tox.toxcheck(outfile_filt, outfile_merge)
    outfile_cid = PubChem_IDCheck.CIDcheck(outfile_tox, outfile_merge)
