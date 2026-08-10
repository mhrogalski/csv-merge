import numpy as np
import pandas as pd
import re
import csv
from collections import Counter
#-----------------------------------------------------------------------------------------------------

#NOTE: You will need to delete the top 4 rows of the MSDIAL Data file to get this to work properly 
#NOTE: need to convert Retention time in sec to min, label new column as RT

##ADD YOUR FILE NAMES AND LOCATIONS
MSD = pd.read_csv("./input/061626_SCRECsoil_Neg_PFASlib.csv")
SIRIUS_pd = pd.read_csv("./input/061626_SCRECsoil_Neg_SIRIUS.csv")

output_location = "./output/output.csv"

#Update RT and M/Z merge windows
rt_diff = 0.28 #95% CI RT diff btwn FullScan & AutoMSMS MSD stds
mz_diff = 0.005 # 95% CI between MSDIAL m/z and SIRUIS m/z 

#----------------------------------------------------------------------------------------------------
#compares each MSDial aligned feature with every SIRIUS, and selects only features within a Rt of 0.15
#and the MLinivitro M/Z matches MSDial m/z peaks for a given aligned feature (error of 0.004 Sed, 0.004 Wtr)
selected_matches = [] # will hold all SIRIUS features that were mactched with MSD featuers
matches = [] #will hold names of SIRIUS features matched with MSD features

for label, row in MSD.iterrows(): 
  MSDIAL_matches = []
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
          tmp = (SIRIUS_row["name"],SIRIUS_row["pubchemids"],SIRIUS_row["formulaRank"],SIRIUS_row["SiriusScore"])
          #Adds a new key(name) to the dictionary if it isn't already there
          if tmp2 not in tmp_dict:
            ML_matches = []
            ML_matches.append(tmp) #Builds associated row.id, score pairing
            tmp_dict.update({tmp2: ML_matches}) #updated dictionary with new match
          else:
            value = tmp_dict[tmp2] #gets list of values associated with a key(name)
            value.append(tmp) #adds new row.ID, score with the same name match
            tmp_dict.update({tmp2: value}) #updates dictionary with new match
  MSDIAL_matches.append(tmp_dict) #only adds matching compounds to lists
  matches.append(MSDIAL_matches) 

#-------------------------------------------------------------------------------------------------------------------------------

#Next task: Sort the UA matches by the frequency of names. Keep only the 5 most frequent names for each MSD alignment
matches_df = pd.DataFrame(matches) 
results = pd.concat([MSD, matches_df], axis=1).reindex(MSD.index) #Merge SIRIUS results with MSDIAL dataframe & export

#outputs MSDIAL csv with additional columns for EI spectrum split, a list of max masses, and the 5 most frequent UA matches
results.to_csv(output_location)
