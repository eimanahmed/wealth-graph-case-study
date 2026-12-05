'''Part 4: Produce a scored output for 30 individuals from Part 3

For 30 founders of operating companies confirmed by an outside source, this file estimates a wealth band,
when a liquidity event occurs (if possible), and the strength of the Introduction Path with a source URL and retrieval date for every field
Output : results/scored_individuals.csv

First run unique_casestudy.py, verify_sources.py, and classify_issuers.py
Then, run python3 score_people.py
'''
import sqlite3
import pandas as pd
from unique_casestudy import read_data, DATA, RESULTS, DB_PATH
from classify_issuers import SEC_URL, SEED
from datetime import date

PEOPLE_TO_SCORE = 30
OUTPUT_FILE = RESULTS / "scored_individuals.csv"
TITLE_WEIGHTS = {"founder": 3, "executive": 2, "director": 1, "promoter": 0}
WEALTH_BANDS = {1e6: "<$1M", 5e6: "$1-5M", 25e6: "$5-25M", 100e6: "$25-100M", 500e6: "$100-500M", float("inf"): "$500M+"}

def load_database():
    '''This function reads what Part 2 and 3 saved in the wealthgraph.db'''
    with sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri = True) as conn:
        people = pd.read_sql("SELECT * FROM people", conn)
        companies = pd.read_sql("SELECT CIK, ENTITYNAME FROM companies", conn)
        categories = pd.read_sql("SELECT CIK, CATEGORY FROM issuers", conn)

    return people, companies, categories

def load_formd():
    '''This function reads Form D files for Part 4 once - issuers, offerings, related persons'''
    issuers = read_data(DATA, "ISSUERS")
    issuers = issuers[issuers["IS_PRIMARYISSUER_FLAG"] == "YES"]
    offerings = read_data(DATA, "OFFERING")
    related = read_data(DATA, "RELATEDPERSONS")
    return issuers, offerings, related

def load_largest_rounds(issuers, offerings):
    '''This function finds each company's largest round across all its filings'''
    rounds = issuers[["ACCESSIONNUMBER", "CIK"]].merge(offerings[["ACCESSIONNUMBER", "TOTALAMOUNTSOLD"]], on = "ACCESSIONNUMBER")
    rounds["TOTALAMOUNTSOLD"] = pd.to_numeric(rounds["TOTALAMOUNTSOLD"], errors = "coerce")
    return rounds.groupby("CIK")["TOTALAMOUNTSOLD"].max().rename("LARGEST_ROUND")

def load_network(issuers, related, categories):
    '''This function lists every person named on Form D filing and the companies they are listed on with company category's derived from Part 3
    People are matched by first name, last name, and state '''
    network = related.merge(issuers[["ACCESSIONNUMBER", "CIK"]], on = "ACCESSIONNUMBER").merge(categories, on = "CIK", how = "left")
    network["PERSON"] = (network["FIRSTNAME"].astype(str).str.title().str.strip() + "|"
                         + network["LASTNAME"].astype(str).str.title().str.strip() + "|"
                         + network["STATEORCOUNTRY"].astype(str).str.title().str.strip())

    network["ROLES"] = network[["RELATIONSHIP_1", "RELATIONSHIP_2", "RELATIONSHIP_3"]].fillna("").agg(" ".join, axis = 1)
    network["TITLE"] = network["ROLES"].apply(title_of)
    network["WEIGHT"] = network["TITLE"].map(TITLE_WEIGHTS)
    network = network.sort_values("WEIGHT", ascending = False).drop_duplicates(["PERSON", "CIK"])
    return network[["PERSON", "CIK", "CATEGORY", "ACCESSIONNUMBER", "TITLE", "WEIGHT"]]
    
def title_of(roles):
    '''This function turns a person's Form D roles into a title: founder, executive, director or promoter'''
    if "Executive Officer" in roles and "Director" in roles:
        return "founder"
    elif "Executive Officer" in roles:
        return "executive"
    elif "Director" in roles:
        return "director"
    else:
        return "promoter"

def load_wealth(network, largest_round):
    '''This function estimates every person's wealth floor at once based on all the companies they are a part of
    Largest rounds are split between everyone by title and weight '''
    operating = network[network["CATEGORY"] == "operating"].copy()
    operating["COMPANY_WEIGHT"] = operating.groupby("CIK")["WEIGHT"].transform("sum")
    operating["ROUND"] = operating["CIK"].map(largest_round).fillna(0)
    operating["STAKE"] = (operating["ROUND"] * operating["WEIGHT"] / operating["COMPANY_WEIGHT"]).fillna(0)

    return operating.groupby("PERSON").agg(WEALTH = ("STAKE", "sum"), COMPANIES = ("CIK", "nunique"))
    
def wealth_band(person_key, wealth):
    '''This function returns someones total stake into a wealth band'''

    total = wealth.loc[person_key, "WEALTH"] if person_key in wealth.index else 0
    companies = wealth.loc[person_key, "COMPANIES"] if person_key in wealth.index else 0

    for limit, label in WEALTH_BANDS.items():
        if total < limit:
            band = label
            break

    assumptions = (f"{(companies)} operating company(ies)")
    return band, assumptions

def load_facts(issuers, offerings):
    '''This function evaluates an age from Form D for each company (under or over 5 years old)
    First filing that says a round is tied to a merger or acquisition'''
    filings = issuers[["ACCESSIONNUMBER", "CIK"]].merge(offerings[["ACCESSIONNUMBER", "ISBUSINESSCOMBINATIONTRANS"]], on = "ACCESSIONNUMBER")
    deals = filings[filings["ISBUSINESSCOMBINATIONTRANS"] == True].drop_duplicates("CIK").set_index("CIK")["ACCESSIONNUMBER"].rename("DEAL_ACCESSION")
    return deals.to_frame()

def liquidity(cik, facts):
    '''This function reports a liquidity event only where Form D gives evidence of one, otherwise Cannot Tell'''
    deal = facts.loc[cik, "DEAL_ACCESSION"] if cik in facts.index else None
    if pd.notna(deal):
        return "Deal under way", "Form D states this round is tied to a merger/acquisition", deal
    return "Cannot tell", "No Form D tied to merger/acquisition", None

def count_connections(network, operating):
    '''This function counts the other issuers its people also appear on for each operating company'''
    people_at = network[network["CIK"].isin(operating)][["CIK", "PERSON"]]
    others = network[["PERSON", "CIK", "CATEGORY"]].rename(columns = {"CIK":"OTHER_CIK", "CATEGORY": "OTHER_CATEGORY"})
    links = people_at.merge(others, on = "PERSON")
    links = links[links["CIK"] != links["OTHER_CIK"]].drop_duplicates(["CIK","OTHER_CIK"])
    links["IS_FUND"] = links["OTHER_CATEGORY"].isin(["fund", "spv"])

    connections = links.groupby("CIK").agg(LINKS = ("OTHER_CIK", "nunique"), FUND_LINKS = ("IS_FUND", "sum"))
    return connections.reindex(operating.unique(), fill_value = 0)

def intro_path(cik, connections, connected_median):
    '''This function rates the path by how many other Form D filings the people at a company share'''
    links = connections.loc[cik, "LINKS"] if cik in connections.index else 0 
    fund_links = connections.loc[cik, "FUND_LINKS"] if cik in connections.index else 0 
    detail = f"{links} other filing(s): {links - fund_links} companies, {fund_links} funds or SPVs"

    if links == 0:
        return "Weak", "no one at the company appears on another Form D filing"
    elif links <= connected_median:
        return "Average", f"people at the company appear on {detail}"
    return "Strong", f"people at the company appear on {detail}"

def load_candidates(people, companies, operating):
    '''This function picks 30 people at random (fixed seed) from those named at operating companies (Part 3)
    who were confirmed by an outside source (Part 2)'''
    candidates = people[(people["DISCOVERED"] == 1) & people["CIK"].isin(operating)].merge(companies, on = "CIK")
    if len(candidates) == 0:
        raise SystemExit("No confirmed people found: run verify_sources.py and classify_issuers.py first")
    return candidates.sample(PEOPLE_TO_SCORE, random_state = SEED)

def person_key(person, network):
    '''This function finds a persons network key from their company if it exists'''
    name = f"{str(person['FIRSTNAME']).title().strip()}|{str(person['LASTNAME']).title().strip()}|"
    keys = network.loc[(network["CIK"] == person["CIK"]) & network["PERSON"].str.startswith(name), "PERSON"]
    return keys.iloc[0] if len(keys) > 0 else name

def filing_url(cik, accession):
    '''This builds a readable Form D filing on the SEC website'''
    return f"{SEC_URL}{cik}/{accession.replace('-', '')}/xslFormDX01/primary_doc.xml"

def main():
    '''Load everything and compute the answers to Part 4 of the case study'''
    issuers, offerings, related = load_formd()
    people, companies, categories = load_database()
    operating = categories.loc[categories["CATEGORY"] == "operating", "CIK"]
    form_d_date = date.fromtimestamp(next(DATA.rglob("RELATEDPERSONS.tsv")).stat().st_mtime).isoformat()

    #Build information collection for every record
    largest_round = load_largest_rounds(issuers, offerings)
    network = load_network(issuers, related, categories)
    wealth = load_wealth(network, largest_round)
    facts = load_facts(issuers, offerings)
    connections = count_connections(network, operating)
    connected_median = connections.loc[connections["LINKS"] > 0 , "LINKS"].median()

    #One record per person for the output file for Part 4 (30 records total)
    records = []
    for index, person in load_candidates(people, companies, operating).iterrows():
        band, wealth_note = wealth_band(person_key(person, network), wealth)
        liquidity_estimate, liquid_reason, deal = liquidity(person["CIK"], facts)
        intro, intro_reason = intro_path(person["CIK"], connections, connected_median)
        form_d = filing_url(person["CIK"], person["ACCESSIONNUMBER"])

        records.append({
            "NAME": person["FULLNAME"],
            "TITLE": person["TITLE"],
            "COMPANY": person["ENTITYNAME"],
            "WEALTH_BAND": band,
            "WEALTH_ASSUMPTIONS": wealth_note,
            "LIQUIDITY": liquidity_estimate, 
            "LIQUIDITY_REASON": liquid_reason,
            "INTRO_PATH": intro,
            "INTRO_REASON": intro_reason,
            "FORM_D_URL" : form_d,
            "LIQUIDITY_SOURCE_URL": filing_url(person["CIK"], deal) if deal else form_d,
            "RETRIEVED": form_d_date,
        })

    scored = pd.DataFrame(records)
    scored.to_csv(OUTPUT_FILE, index = False)
    print(f"Wrote {len(scored)} people to {OUTPUT_FILE.name}")

if __name__ == "__main__":
    main()