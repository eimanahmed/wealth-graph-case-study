'''Part 1: Work out how much of that population is useful for the Wealth Graph using
the last 18 months of SEC Form D Filings - Here the last 18 months are not available
since Q4 is still in effect, so the last 18 available months are used instead 
Analysis window: 2025-04-01 to 2026-09-30
'''
import requests as rq
import pandas as pd
from datetime import date, timedelta
from pathlib import Path
import io, os, zipfile
import math
import matplotlib.pyplot as plt
import sqlite3

URL = "https://www.sec.gov/files/datastandardsinnovation/data/form-d-data-sets/"
ALT_URL = "https://www.sec.gov/files/structureddata/data/form-d-data-sets/"
HEADERS = {"User-Agent": os.environ.get("SEC_USER_AGENT", "WealthGraph case study research-contact@example.org")}
RELEVANT_FILES = ["FORMDSUBMISSION", "ISSUERS", "OFFERING", "RELATEDPERSONS", "RECIPIENTS", "SIGNATURES"]
ORGS = (r"\b(?:LLC|INC|LTD|LIMITED|CORP|CORPORATION|"
    r"CAPITAL|SECURITIES|PARTNERS|MANAGEMENT|"
    r"INVESTMENTS|FINANCIAL|ADVISORS|GROUP|"
    r"SERVICES|COMPANY|ASSOCIATES|LP|LLP|"
    r"GMBH|SARL|BANK|HOLDINGS|MULTIPLE)\b")
VEHICLES = r"\b(?:Funds?|SPV|Syndicate|Feeder|Series|DST|Investors|Co-?Invest|Aggregator|Master|Portfolio)\b"
REAL_ESTATE = ["Commercial", "Residential", "Other Real Estate", "REITS and Finance", "Investing"]
BASE = Path(__file__).resolve().parent
DB_PATH = BASE / "results" / "wealthgraph.db"
DATA = BASE / "data"
RESULTS = BASE / "results"
DATA_VIS = RESULTS / "Breakdown_by_State_and_Entitytype.jpg"

def download_data(months):
    """This function converts months into quarters to retrieve data from the SEC.gov website"""

    #Determine current quarter and total number of quarters of data needed in total
    todays_date = date.today()
    quarter = math.ceil(todays_date.month / 3)
    total_quarters = math.ceil(months / 3) + 1
    year = todays_date.year

    #Retrieve data per quarter in descending order
    for i in range(total_quarters):
        if quarter == 1:
            quarter = 4
            year = year - 1
        else:
            quarter = quarter - 1

        #Create a folder for each quarter within a folder called data
        folder_name = f"{year}q{quarter}"
        url = URL + folder_name + "_d.zip"
        folder_path = Path(f"{DATA}/{folder_name}")

        #Download quarter if it has not been downloaded
        if not folder_path.exists():

            #If the data cannot be retrieved using the new URL, apply the alternative URL
            response = rq.get(url, headers = HEADERS)
            if response.status_code != 200:
                response = rq.get(ALT_URL + folder_name + "_d.zip", headers = HEADERS)

            #Confirm the data was successfully retrieved and unzip the information
            if response.status_code == 200:
                with zipfile.ZipFile(io.BytesIO(response.content)) as zip:
                    zip.extractall(folder_path)
            else:
                print(f"Warning: There was a problem downloading {folder_name} (status {response.status_code})")
                
def read_data(folder_path, file_name):
    '''This function goes through the data folder and merges files with the same name into one dataframe per file'''
    all_df = []

    for file in folder_path.rglob(f'{file_name}.tsv'):
        df = pd.read_csv(file, sep = "\t", low_memory = False)
        all_df.append(df)

    return pd.concat(all_df)

def main():

    #Create a folder to download the data
    if not DATA.exists():
        DATA.mkdir()

    #Create a folder to store the results and visualizations
    if not RESULTS.exists():
        RESULTS.mkdir()

    #Download the data using the helper function if it has not been downloaded
    download_data(18)

    #Combine data from separate files into one DF for each of the files instead
    dfs = []
    for each_file in RELEVANT_FILES:
        dfs.append(read_data(DATA, each_file))

    #Filter data to be 18 monts from the last downloaded date
    submissions = dfs[0]
    submissions["FILING_DATE"] = pd.to_datetime(submissions["FILING_DATE"], format = "%d-%b-%Y")
    window_end = submissions["FILING_DATE"].max()
    window_start = (window_end.to_period("M") - 17).to_timestamp()
    in_window = submissions.loc[submissions["FILING_DATE"] >= window_start, "ACCESSIONNUMBER"]
    dfs = [df[df["ACCESSIONNUMBER"].isin(in_window)] for df in dfs]

    #Unpack dataframes into separate variables
    submissions, issuers, offerings, related_persons, recipients, signatures = dfs

    #Part 1: Report 
    #A) The number of filings in your sample 
    print(f"There are a total of {len(submissions['ACCESSIONNUMBER'].unique()):,} filings in the sample")

    #B) Breakdown by state of registration and by entity type 
    primary_issuers = issuers[issuers["IS_PRIMARYISSUER_FLAG"] == "YES"]
    by_state = primary_issuers.groupby('JURISDICTIONOFINC', dropna = False)['ACCESSIONNUMBER'].nunique() #There are 3 missing values
    by_state = by_state.sort_values(ascending = False)
    by_entity = primary_issuers.groupby('ENTITYTYPE')['ACCESSIONNUMBER'].nunique()
    by_entity = by_entity.sort_values(ascending = False)

    fig, axes = plt.subplots(1, 2, figsize = (16, 6))

    by_state.head(10).plot(kind = 'barh', ax = axes[0], width = 0.65, color="#2F883A")
    axes[0].set_title('Top 10 Jurisdictions of Registration')
    axes[0].set_xlabel('Number of Filings')
    axes[0].set_ylabel('State or Jurisdiction')
    axes[0].invert_yaxis()
    axes[0].spines[['top', 'right', 'left']].set_visible(False)
    axes[0].grid(axis = 'x', alpha = 0.15)
    axes[0].set_axisbelow(True)

    percentages = by_entity / by_entity.sum() * 100
    labels = [f"{name} ({p:.2f}%)" for name, p in percentages.items()]
    by_entity.head(10).plot(kind = 'pie', ax = axes[1], autopct=lambda p: f"{p:.1f}%" if p >= 2 else "", startangle = 90, pctdistance = .78, 
                            wedgeprops={"width": 0.45, "edgecolor": "white"}, textprops={"fontsize": 11}, labeldistance = None)
    axes[1].legend(labels, loc = 'lower center', ncol = 2, frameon = False, bbox_to_anchor = (0.5, -0.15))
    axes[1].set_title('Distribution of Entity Types')
    axes[1].set_ylabel("")

    plt.tight_layout()
    plt.savefig(DATA_VIS)
    print(f"Saved breakdown by state and entity type in: {DATA_VIS}")
    plt.close()

    #C) The share of filings where you can identify at least one named individual
    # Here a named individual is someone directly connected to the company (officers, directors, promoters).
    for col in ["FIRSTNAME", "LASTNAME"]:
        related_persons[col] = (related_persons[col].str.strip().replace(["-", "--", "", ".", "n/a", "N/A", "NA", "na", "None", "none"], pd.NA))
    related_persons["FULLNAME"] = related_persons["FIRSTNAME"] + " " + related_persons["LASTNAME"] 
    named_individuals = related_persons.dropna(subset = ["FIRSTNAME", 'LASTNAME'])[["ACCESSIONNUMBER", "FIRSTNAME", "LASTNAME", "FULLNAME","RELATIONSHIP_1", "RELATIONSHIP_2"]]
    named_individuals = named_individuals[~named_individuals["FULLNAME"].str.contains(ORGS, case=False, na=False)]
    named_individuals["SOURCE"] = "RELATEDPERSONS"

    #Combine data by standardizing columns and remove duplicates
    named_individuals = named_individuals.rename(columns = {"RELATIONSHIP_1": "TITLE", "RELATIONSHIP_2": "SECONDARY TITLE"})
    all_named_individuals = pd.concat([named_individuals], ignore_index = True) 
    for col in ["FIRSTNAME", "LASTNAME", "FULLNAME"]:
        all_named_individuals[col] = all_named_individuals[col].str.strip().str.title()
    all_named_individuals = all_named_individuals.drop_duplicates()

    #Determine percentage of filings with a named individual
    named_filings = submissions[submissions["ACCESSIONNUMBER"].isin(all_named_individuals["ACCESSIONNUMBER"])]["ACCESSIONNUMBER"].nunique()
    total_filings = submissions["ACCESSIONNUMBER"].nunique()
    percentage = named_filings / total_filings * 100
    print(f"The number of filings with a named individual (at least one officer, director, or promoter) are {percentage:.2f}%")

    #D) The share where the issuer looks like a genuine operating company
    companies = primary_issuers.merge(offerings, on = "ACCESSIONNUMBER", how = "left")
    companies["ISFUND"] = (companies["INVESTMENTFUNDTYPE"].notna() | (companies["ISPOOLEDINVESTMENTFUNDTYPE"] == True) | (companies["INDUSTRYGROUPTYPE"].str.contains("Pooled Investment Fund", case = False, na = False)))
    companies["ISVEHICLE"] = companies["ENTITYNAME"].str.contains(VEHICLES, case = False, na = False)
    companies["FINANCING"] = ((companies["ISEQUITYTYPE"] == True) | (companies["ISDEBTTYPE"] == True) | (companies["ISOPTIONTOACQUIRETYPE"] == True))
    companies["ISDEAL"] = companies["INDUSTRYGROUPTYPE"].isin(REAL_ESTATE) & (companies["ENTITYTYPE"] != "Corporation")
    companies["ISOPERATING"] = (~companies["ISFUND"] & ~companies["ISVEHICLE"] &  ~companies["ISDEAL"])
    operating_companies = companies[companies["ISOPERATING"] == True]

    percent_operating = len(operating_companies) / total_filings * 100
    print(f"The percent of filings from genuine operating companies are roughly {percent_operating:.2f}%")

    #Store relevant information for remainder of case study in SQL DB 
    company_table = operating_companies.merge(submissions[["ACCESSIONNUMBER", "FILING_DATE"]], on = "ACCESSIONNUMBER")
    company_table["TOTALAMOUNTSOLD"] = pd.to_numeric(company_table["TOTALAMOUNTSOLD"], errors = "coerce")
    max_sold = company_table.groupby("CIK")["TOTALAMOUNTSOLD"].max()
    company_table = company_table.sort_values("FILING_DATE").drop_duplicates("CIK", keep = "last")
    company_table["MAX_SOLD"] = company_table["CIK"].map(max_sold)
    company_table = company_table[["CIK", "ENTITYNAME", "ENTITYTYPE", "JURISDICTIONOFINC", "CITY", "STATEORCOUNTRY",
                                "ISSUERPHONENUMBER", "INDUSTRYGROUPTYPE", "ACCESSIONNUMBER", "FILING_DATE"]]

    people_table = all_named_individuals.merge(company_table[["CIK", "ACCESSIONNUMBER"]], on = "ACCESSIONNUMBER")
    people_table = people_table.rename(columns = {"SECONDARY TITLE": "TITLE_2"})
    for table in [company_table, people_table]:
        table["DISCOVERED"] = False
        table["DISCOVERED_SOURCE"] = "N/A"
        table["DISCOVERED_URL"] = "N/A"    
        table["DISCOVERED_DATE"] = "N/A"

    conn = sqlite3.connect(DB_PATH)
    company_table.to_sql("companies", conn, if_exists = "replace", index = False)
    people_table.to_sql("people", conn, if_exists = "replace", index = False)
    conn.close()

if __name__ == "__main__":
    main()