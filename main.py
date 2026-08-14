import MSD_SIR_merge, blankfilter, PubChem_Tox, PubChem_IDCheck
from pathlib import Path
import tkinter as tk
from tkinter import simpledialog
from tkinter import filedialog


##NOTE!!!
#Some column headers in the input files must be changed. As of now, 
#in the MS-DIAL file, samples must have "Neg" and blanks must have "Bl".
#In the SIRIUS file, pubchemid must be changed to "Compound_CID".
#If importing more tox files, must rename with receptor name. 


root = tk.Tk()
root.withdraw()

# Prompt the user for input (Replaces: user_data = input("What is your name?"))
MSD_file = simpledialog.askstring("Input Prompt", "Paste MS-DIAL input relative path:")
SIRIUS_file = simpledialog.askstring("Input Prompt", "Paste SIRIUS input relative path:")


MSD_file = Path(MSD_file.strip('"'))
SIRIUS_file = Path(SIRIUS_file.strip('"'))

OUTPUT_DIR = "./output"

def select_tox_files():
    root = tk.Tk()
    root.withdraw()

    tox_files = filedialog.askopenfilenames(
        title="Select Tox CSV files",
        initialdir="./Tox",
        filetypes=[
            ("CSV files", "*.csv"),
            ("All files", "*.*")
        ]
    )

    root.destroy()

    if not tox_files:
        raise SystemExit("No Tox CSV files were selected.")

    return [Path(f) for f in tox_files]

if __name__ == '__main__':
    tox_files = select_tox_files()
    outfile_merge = MSD_SIR_merge.peakIDmerge([MSD_file,SIRIUS_file], OUTPUT_DIR)
    #print(outfilename)
    outfile_filt = blankfilter.blankfilter(outfile_merge)
    outfile_tox = PubChem_Tox.toxcheck(outfile_filt, outfile_merge,tox_files)
    outfile_cid = PubChem_IDCheck.CIDcheck(outfile_tox, outfile_merge)
    
