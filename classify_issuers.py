'''Part 3: Classify every issuer in your sample into one of four categories: operating company,
fund ormanagement company, SPV or syndicate vehicle, shell or holding entity
- Operating company : Sells a product or service under its own name
- Fund: A pooled fund with manager, or the manager/general partner itself
- SPV: Single-deal vehicle or syndicate ("a series of" a platform)
- Shell: Exists only to own another entity (holding, acquisition vehicle)

 Run unique_casestudy.py first to download Form D data, 
 Then, run python3 classify_issuers.py 
'''
import pandas as pd
import re, sqlite3
from pathlib import Path
from unique_casestudy import read_data, DATA, RESULTS, REAL_ESTATE, DB_PATH

MONTHS = 18
SEED = 2026
SAMPLE_SIZE = 50
SHARED_PHONE_LIMIT = 10 #indicates a phone number belongs to a platform (shared number)
SPV_WORDS = r"\b(?:SPV|Syndicate|Co-?Invest(?:ment)?|DST|a series of|Series [A-Z0-9-]+)\b"
FUND_WORDS = r"\b(?:Funds?|Feeder|GP|General Partner|Management|Advisors|Investors)\b"
SHELL_WORDS = r"\b(?:Holdings?|HoldCo|Topco|Midco|Parent|Intermediate|Blocker|Acquisitions?)\b"
SEC_URL = "https://www.sec.gov/Archives/edgar/data/"
RULES = {
    "feeder into a fund" : ("fund", r"\bFeeder\b"),
    "deal vehicle words in name" : ("spv", SPV_WORDS),
    "real estate deal LLC or LP" : ("spv", None),
    "Form D pooled fund" : ("fund", None),
    "fund or manager words in name" : ("fund", FUND_WORDS),
    f"phone shared by {SHARED_PHONE_LIMIT}+ issuers" : ("spv", None),
    "holding or acquisition words": ("shell", SHELL_WORDS),
}
RELEVANT_COLUMNS = ["CIK", "ENTITYNAME", "PREVIOUS_NAMES", "ENTITYTYPE", "YEAROFINC_VALUE_ENTERED",
                                 "INDUSTRYGROUPTYPE", "INVESTMENTFUNDTYPE", "REVENUERANGE", "AGGREGATENETASSETVALUERANGE",
                                 "ISEQUITYTYPE", "ISDEBTTYPE", "ISPOOLEDINVESTMENTFUNDTYPE", "ISBUSINESSCOMBINATIONTRANS",
                                 "TOTALOFFERINGAMOUNT", "TOTALAMOUNTSOLD", "MINIMUMINVESTMENTACCEPTED", "TOTALNUMBERALREADYINVESTED",
                                 "STREET1", "CITY", "STATEORCOUNTRY", "ISSUERPHONENUMBER", "PHONE_SHARED_BY","PEOPLE", "SIGNED_BY",
                                 "ACCESSIONNUMBER"]
CATEGORIES = ["operating", "fund", "spv", "shell"]
LABEL_SAMPLE = RESULTS / "label_sample.csv"

def load_issuers():
    '''This function builds one row per issuer: its latest filing in the 18-month window
    with offering details and the number of issuers sharing a phone number'''

    submissions = read_data(DATA, "FORMDSUBMISSION")
    submissions["FILING_DATE"] = pd.to_datetime(submissions["FILING_DATE"], format = "%d-%b-%Y")
    window_end = submissions["FILING_DATE"].max()
    window_start = (window_end.to_period("M") - (MONTHS - 1)).to_timestamp()
    submissions = submissions[submissions["FILING_DATE"] >= window_start]

    issuers = read_data(DATA, "ISSUERS")
    issuers = issuers[issuers["IS_PRIMARYISSUER_FLAG"] == "YES"]
    offerings = read_data(DATA, "OFFERING")
    issuers = issuers.merge(offerings, on = "ACCESSIONNUMBER")
    issuers = issuers.merge(submissions[["ACCESSIONNUMBER", "FILING_DATE"]], on = "ACCESSIONNUMBER")
    issuers = issuers.sort_values("FILING_DATE").drop_duplicates("CIK", keep = "last")

    #count the number of issuers that share a phone number
    issuers["PHONE"] = issuers["ISSUERPHONENUMBER"].astype(str).str.replace(r"\D", "", regex = True).str[-10:]
    issuers["PHONE_SHARED_BY"] = issuers["PHONE"].map(issuers["PHONE"].value_counts())
    issuers.loc[issuers["PHONE"].str.len() != 10, "PHONE_SHARED_BY"] = 1

    return issuers

def form_d_check(issuer, reason):
    '''This function runs the rules that look at form D fields instead of name'''
    if "real estate" in reason:
        return issuer["INDUSTRYGROUPTYPE"] in REAL_ESTATE and issuer["ENTITYTYPE"] != "Corporation"
    elif "pool" in reason:
        return (pd.notna(issuer["INVESTMENTFUNDTYPE"]) or issuer["ISPOOLEDINVESTMENTFUNDTYPE"] == True
                or issuer["INDUSTRYGROUPTYPE"] == "Pooled Investment Fund")
    elif "phone" in reason:
        return issuer["PHONE_SHARED_BY"] >= SHARED_PHONE_LIMIT

def classify_issuer(issuer):
    '''This function goes through RULES in order and returns the first one that fits'''

    for reason, (category, words) in RULES.items():
        if words:
            fits = re.search(words, str(issuer["ENTITYNAME"]), re.I) is not None
        else:
            fits = form_d_check(issuer, reason)

        if fits: return category, reason
        
    return "operating", "no rule"

def draw_label_sample(issuers):
    '''This function picks 50 issuers at random to label by hand
    The classifier's answers are left out to not introduce bias'''
    label_sample = issuers.sample(SAMPLE_SIZE, random_state = SEED)

    people = read_data(DATA, "RELATEDPERSONS")
    people = people[people["ACCESSIONNUMBER"].isin(label_sample["ACCESSIONNUMBER"])]
    roles = people[["RELATIONSHIP_1", "RELATIONSHIP_2", "RELATIONSHIP_3"]].fillna("").agg(", ".join, axis = 1).str.strip(", ")
    people["PERSON"] = people["FIRSTNAME"].fillna("") + " " + people["LASTNAME"].fillna("") + " (" + roles + ")"
    people_summary = people.groupby("ACCESSIONNUMBER")["PERSON"].agg("; ".join).rename("PEOPLE")
    label_sample = label_sample.merge(people_summary, on = "ACCESSIONNUMBER", how = "left")

    signatures = read_data(DATA, "SIGNATURES")
    signatures = signatures[signatures["ACCESSIONNUMBER"].isin(label_sample["ACCESSIONNUMBER"])]
    signatures["SIGNED_BY"] = signatures["NAMEOFSIGNER"].fillna("") + " (" + signatures["SIGNATURETITLE"].fillna("") + ")"
    label_sample = label_sample.merge(signatures.groupby("ACCESSIONNUMBER")["SIGNED_BY"].agg("; ".join), on = "ACCESSIONNUMBER", how = "left")
    label_sample["PREVIOUS_NAMES"] = label_sample[["ISSUER_PREVIOUSNAME_1", "EDGAR_PREVIOUSNAME_1"]].fillna("").agg(" ".join, axis = 1).str.strip()
    label_sample = label_sample[RELEVANT_COLUMNS].copy()
    label_sample["FILING_URL"] = [f"{SEC_URL}{cik}/{accession.replace('-', '')}/xslFormDX01/primary_doc.xml"
                                  for cik, accession in zip(label_sample["CIK"], label_sample["ACCESSIONNUMBER"])]
    label_sample["HAND_LABEL"] = ""
    label_sample["NOTE"] = ""
    return label_sample

def evaluate(issuers, hand_labels):
    '''This function compares the classifier with the hand labels and calculates precision/recall for each category'''
    hand_labels["HAND_LABEL"] = hand_labels["HAND_LABEL"].str.strip().str.lower().replace({"operating company": "operating"})
    compared = hand_labels[["CIK", "HAND_LABEL", "NOTE"]].merge(issuers[["CIK", "ENTITYNAME", "CATEGORY", "REASON"]], on = "CIK")
    compared = compared[compared["HAND_LABEL"].isin(CATEGORIES)]

    print(f"{len(compared)} hand-labelled issuers, {(compared['HAND_LABEL'] == compared['CATEGORY']).mean():.0%} classified correctly")

    for category in CATEGORIES:
        predicted = compared["CATEGORY"] == category
        actual = compared["HAND_LABEL"] == category
        correct = (predicted & actual).sum()
        precision = correct / predicted.sum() if predicted.sum() > 0 else float("nan")
        recall = correct / actual.sum() if actual.sum() > 0 else float("nan")
        print(f"{category}: precision {precision:.2f} ({correct}/{predicted.sum()}), recall {recall:.2f} ({correct}/{actual.sum()})")

    #print(compared[compared["HAND_LABEL"] != compared["CATEGORY"]].to_string(index = False)) #Mistakes (how the two differed, classifier vs. hand labels)


if __name__ == "__main__":

    #Load issuers data
    issuers = load_issuers()

    #Apply classifier with rules
    issuers[["CATEGORY", "REASON"]] = issuers.apply(classify_issuer, axis = 1, result_type = "expand")

    #Store into SQL database
    with sqlite3.connect(DB_PATH) as conn:
        issuers[["CIK", "ENTITYNAME", "CATEGORY", "REASON", "PHONE_SHARED_BY"]].to_sql("issuers", conn, if_exists = "replace", index = False)

    print(f"{len(issuers):,} issuers classified:")
    print(issuers["CATEGORY"].value_counts().to_string())

    #Measure the classifier once the 50 hand labels are complete
    if not LABEL_SAMPLE.exists():
        draw_label_sample(issuers).to_csv(LABEL_SAMPLE, index = False)
        print("Wrote results/label_sample.csv: fill in HAND_LABEL for every row, then run again")
    else:
        hand_labels = pd.read_csv(LABEL_SAMPLE)
        is_valid = hand_labels["HAND_LABEL"].str.strip().str.lower().replace({"operating company": "operating"}).isin(CATEGORIES)
        if is_valid.all():
            evaluate(issuers, hand_labels)
        else:
            print(f"{(~is_valid).sum()} of {len(hand_labels)} rows still need a valid label (operating, fund, spv or shell):")
            print(hand_labels.loc[~is_valid, ["ENTITYNAME", "HAND_LABEL"]].to_string(index = False))
