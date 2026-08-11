import MSD_SIR_merge, blankfilter
from pathlib import Path


##ADD YOUR FILE NAMES AND LOCATIONS
MSD_file = "./input/061626_SCRECsoil_Neg_PFASlib.csv"
SIRIUS_file = "./input/061626_SCRECsoil_Neg_SIRIUS.csv"
OUTPUT_DIR = "./output"

if __name__ == '__main__':
    outfilename = MSD_SIR_merge.peakIDmerge([MSD_file,SIRIUS_file], OUTPUT_DIR)
    #print(outfilename)
    outfile_df = blankfilter.blankfilter(outfilename)