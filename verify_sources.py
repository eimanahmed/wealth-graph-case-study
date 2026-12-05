'''Part 2: Confirm who is behind each issuer, defined as any of the following: 
operating company, fund, SVP, shell, based on Part 3 of the problem

This file begins by reading the "companies" and "people" tables that unique_casestudy.py writes to results/wealthgraph.db , 
then it checks them against Available State Registries, Company Websites, and the News
- Confirmed information is saved in wealthgraph.db as DISCOVERED, DISCOVERED_SOURCE, DISCOVERED_URL, and DISCOVERED_DATE

Raw data is kept in data/raw.db 
Run unique_casestudy.py first, then: python3 verify_sources.py
'''
import re
import sqlite3
import pandas as pd
import requests as rq
from datetime import date
from pathlib import Path
from urllib.parse import urlencode
import socket, threading, time
from concurrent.futures import ThreadPoolExecutor

BASE = Path(__file__).resolve().parent
DATA = BASE / "data"
RESULTS = BASE / "results"
RAW_DB = DATA / "raw.db"                   
DB_PATH = RESULTS / "wealthgraph.db"
STATES_PATH = BASE / "state_registries.csv"

LEGAL_SUFFIX = r"\b(?:INC|INCORPORATED|CORP|CORPORATION|LLC|L L C|LTD|LIMITED|CO|COMPANY|LP|PBC)\b"
STATE_CODES = {"AL": "ALABAMA", "AK": "ALASKA", "AZ": "ARIZONA", "AR": "ARKANSAS", "CA": "CALIFORNIA",
               "CO": "COLORADO", "CT": "CONNECTICUT", "DE": "DELAWARE", "DC": "DISTRICT OF COLUMBIA",
               "FL": "FLORIDA", "GA": "GEORGIA", "HI": "HAWAII", "ID": "IDAHO", "IL": "ILLINOIS",
               "IN": "INDIANA", "IA": "IOWA", "KS": "KANSAS", "KY": "KENTUCKY", "LA": "LOUISIANA",
               "ME": "MAINE", "MD": "MARYLAND", "MA": "MASSACHUSETTS", "MI": "MICHIGAN", "MN": "MINNESOTA",
               "MS": "MISSISSIPPI", "MO": "MISSOURI", "MT": "MONTANA", "NE": "NEBRASKA", "NV": "NEVADA",
               "NH": "NEW HAMPSHIRE", "NJ": "NEW JERSEY", "NM": "NEW MEXICO", "NY": "NEW YORK",
               "NC": "NORTH CAROLINA", "ND": "NORTH DAKOTA", "OH": "OHIO", "OK": "OKLAHOMA", "OR": "OREGON",
               "PA": "PENNSYLVANIA", "RI": "RHODE ISLAND", "SC": "SOUTH CAROLINA", "SD": "SOUTH DAKOTA",
               "TN": "TENNESSEE", "TX": "TEXAS", "UT": "UTAH", "VT": "VERMONT", "VA": "VIRGINIA",
               "WA": "WASHINGTON", "WV": "WEST VIRGINIA", "WI": "WISCONSIN", "WY": "WYOMING"}
SEC_FIELDS = ["CIK", "ENTITYNAME", "ENTITYTYPE", "JURISDICTIONOFINC", "STATEORCOUNTRY"]

WEBSITE_SAMPLE = None
WEB_HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; WealthGraphCaseStudy/1.0)"}
WEB_TIMEOUT = (5, 10)
MAX_PAGE_BYTES = 500_000
CLEARBIT_URL = "https://autocomplete.clearbit.com/v1/companies/suggest"   
CLEARBIT_GAP = 0.3
WORKERS = 32  
SAVE_EVERY = 100
PARKED = re.compile(r"domain (?:is )?for sale|buy this domain|this domain may be for sale|hugedomains|afternic|dan\.com", re.I)
EXTRA_PAGES = ["/about", "/team", "/contact", "/about-us"]
clearbit_lock = threading.Lock()
last_clearbit = [0.0]

def load_tables():
    '''This function reads the operating companies and the people behind them from the wealthgraph.db'''
    with sqlite3.connect(DB_PATH) as conn:
        companies = pd.read_sql("SELECT * FROM companies", conn)
        people = pd.read_sql("SELECT * FROM people", conn)

    return companies, people

def clean_name(name):
    '''This function cleans a companies name to standardize them throughout the df'''
    name = re.sub(r"[^A-Z0-9 ]", " ", str(name).upper())   
    name = re.sub(LEGAL_SUFFIX, " ", name)                  
    return re.sub(r"\s+", "", name)           

def download(url, columns, file_path):
    '''This function donwloads the columns we use from a state table
    If the data is already available, no download occurs'''   
    file_path.parent.mkdir(exist_ok = True)
    if not file_path.exists():
        params = {"$select": ",".join(columns), "$limit": 100_000_000}
        with rq.get(url, params = params, stream = True, timeout = (10, 3600)) as response:
            response.raise_for_status() 
            temporary_path = file_path.with_suffix(".part")
            with open(temporary_path, "wb") as file:
                for chunk in response.iter_content(1_000_000):
                    file.write(chunk) #using chunks so memory has more space while download occurs
            temporary_path.rename(file_path)          #only a complete download gets the real name

def check_state_registry(companies, people, each_state, fields):
    '''This function checks states registries to return match companies and people'''

    state = each_state["state"]
    file_path = DATA / state / f"{state}.csv"

    columns = [each_state[field] for field in fields if each_state[field]]
    download(each_state["url"] + ".csv", columns, file_path)
    state_registry = pd.read_csv(file_path, dtype = str)

    #match based on the fields in the list below
    match_on = ["CLEAN_NAME"]
    state_registry["CLEAN_NAME"] = state_registry[each_state["name"]].map(clean_name)
    sec_companies = companies[SEC_FIELDS].copy()
    sec_companies["CLEAN_NAME"] = sec_companies["ENTITYNAME"].map(clean_name)
    sec_companies["JURISDICTIONOFINC"] = sec_companies["JURISDICTIONOFINC"].str.upper().str.strip()
    sec_companies["IS_LLC"] = sec_companies["ENTITYTYPE"].str.contains("Limited Liability", na = False)

    if each_state["jurisdiction"]:
        state_registry["JURISDICTIONOFINC"] = state_registry[each_state["jurisdiction"]].str.upper().str.strip().replace(STATE_CODES)
        match_on.append("JURISDICTIONOFINC")
    else:
        state_registry["STATEORCOUNTRY"] = state
        match_on.append("STATEORCOUNTRY")

    if each_state["type"]:
        state_registry["IS_LLC"] = state_registry[each_state["type"]].str.upper().str.contains("LLC|LIMITED LIABILITY", na = False)
        match_on.append("IS_LLC")

    #Create dataframe of company matches from both sources
    company_matches = sec_companies.merge(state_registry, on = match_on)
    company_matches = company_matches.drop(columns = ["ENTITYNAME", "ENTITYTYPE"])
    company_matches["SOURCE"] = f"{state} registry"
    company_matches["SOURCE_URL"] = [each_state["url"] + ".json?" + urlencode({each_state["name"]: name})
                                     for name in company_matches[each_state["name"]]]
    company_matches["RETRIEVED"] = date.fromtimestamp(file_path.stat().st_mtime).isoformat()

    #Create a dataframe of people matches from both source
    people_matches = pd.DataFrame()
    if each_state["person"]:
        people_matches = company_matches.merge(people[["CIK", "FIRSTNAME", "LASTNAME"]], on = "CIK")
        registry_words = people_matches[each_state["person"]].fillna("").str.upper().str.split()
        
        people_matches["PERSON_MATCH"] = [
            last.upper() in words and (len(words) == 1 or words[0][:1] == first.upper()[:1])
        
        for words, first, last in zip(registry_words, people_matches["FIRSTNAME"], people_matches["LASTNAME"])]
        people_matches = people_matches[people_matches["PERSON_MATCH"]]

    return company_matches, people_matches

def mark_discovered(conn, table, matches):
    '''This function goes through SQL tables and updates them with matches/their information'''

    #depending on the table, the fields selected are different
    if table == "people":
        match_rows = "CIK = :CIK AND FIRSTNAME = :FIRSTNAME AND LASTNAME = :LASTNAME"
        columns = ["CIK", "FIRSTNAME", "LASTNAME", "SOURCE", "SOURCE_URL", "RETRIEVED"]
    else:
        match_rows = "CIK = :CIK"
        columns = ["CIK", "SOURCE", "SOURCE_URL", "RETRIEVED"]

    conn.executemany(f'''
        UPDATE {table}
        SET DISCOVERED = 1,
            DISCOVERED_SOURCE = CASE WHEN DISCOVERED_SOURCE = 'N/A' THEN :SOURCE     ELSE DISCOVERED_SOURCE || '; ' || :SOURCE     END,
            DISCOVERED_URL    = CASE WHEN DISCOVERED_URL    = 'N/A' THEN :SOURCE_URL ELSE DISCOVERED_URL    || '; ' || :SOURCE_URL END,
            DISCOVERED_DATE   = CASE WHEN DISCOVERED_DATE   = 'N/A' THEN :RETRIEVED  ELSE DISCOVERED_DATE   || '; ' || :RETRIEVED  END
        WHERE {match_rows} AND DISCOVERED_SOURCE NOT LIKE '%' || :SOURCE || '%' ''',
        matches[columns].drop_duplicates(subset = columns[:-3]).to_dict("records"))
    conn.commit()

def domain_exists(domain):
    '''This function checks whether a domain exists before requesting it'''
    try:
        socket.getaddrinfo(domain, 443)
        return True
    except (socket.gaierror, UnicodeEncodeError):
        return False

def fetch_page(url):
    '''This function downloads the start of one web page and returns its text, or None if it fails.
    Dead or slow sites are skipped'''
    try:
        with rq.get(url, headers = WEB_HEADERS, timeout = WEB_TIMEOUT, stream = True) as response:
            if response.status_code >= 400:
                return None, None
            body = b""
            for chunk in response.iter_content(65_536):
                body += chunk
                if len(body) >= MAX_PAGE_BYTES:
                    break
            return body.decode(response.encoding or "utf-8", "replace"), response.url
    except rq.exceptions.RequestException:
        return None, None

def phone_pattern(phone):
    '''This function finds variations of phone numbers"'''
    digits = re.sub(r"\D", "", str(phone))[-10:]
    if len(digits) != 10:
        return None
    return re.compile(rf"(?<!\d){digits[:3]}\D{{0,3}}{digits[3:6]}\D{{0,3}}{digits[6:]}(?!\d)")

def clearbit_domains(company_name):
    '''This function asks Clearbit for the domains of companies with the same name.'''
    search_name = " ".join(re.sub(LEGAL_SUFFIX, " ", re.sub(r"[^A-Z0-9& ]", " ", company_name.upper())).split())
    with clearbit_lock:
        wait = CLEARBIT_GAP - (time.time() - last_clearbit[0])
        if wait > 0:
            time.sleep(wait)
        last_clearbit[0] = time.time()
    try:
        suggestions = rq.get(CLEARBIT_URL, params = {"query": search_name}, headers = WEB_HEADERS, timeout = WEB_TIMEOUT).json()
    except (rq.exceptions.RequestException, ValueError):
        return []
    return [s["domain"] for s in suggestions if s.get("domain") and clean_name(s.get("name")) == clean_name(company_name)]

def check_company_website(company, company_people):
    '''This function finds a company's website and checks it against Form D.
    Websites come from Clearbit and from guesses (name.com, .ai, .io, .co).
    A site counts as found only if it shows the company name AND a Form D fact: the phone, a person, or the city.'''
    company_key = clean_name(company["ENTITYNAME"]).lower()
    result = {"CIK": company["CIK"], "STATUS": "none", "SOURCE": "website", "SOURCE_URL": None,
              "FOUND_BY": None, "EVIDENCE": None, "TITLE": None, "RETRIEVED": date.today().isoformat()}
    if len(company_key) < 3:
        return result, []

    #Candidate domains, remembering where each one came from
    candidates = {domain: "clearbit" for domain in clearbit_domains(company["ENTITYNAME"])[:3]}
    for ending in ["com", "ai", "io", "co"]:
        domain = f"{company_key}.{ending}"
        candidates[domain] = "both" if domain in candidates else "guess"

    phone = phone_pattern(company["ISSUERPHONENUMBER"])
    city = str(company["CITY"]).lower().strip()
    best = None

    for domain, found_by in candidates.items():
        #Skip domains that do not exist, and sites that are down, parked or about another company
        if not domain_exists(domain):
            continue
        home_page, home_url = fetch_page(f"https://{domain}")
        if not home_page:
            continue
        if PARKED.search(home_page[:20000]) or company_key not in re.sub(r"[^a-z0-9]", "", home_page.lower()):
            continue

        #The company name is on the page: read the about, team and contact pages too
        pages = [home_page]
        for path in EXTRA_PAGES:
            extra_page, _ = fetch_page(home_url.rstrip("/") + path)
            if extra_page:
                pages.append(extra_page)
        text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", " ".join(pages))).lower()

        #Look for the Form D facts
        evidence = []
        if phone and phone.search(text):
            evidence.append("phone")
        people_found = [(first, last) for first, last in zip(company_people["FIRSTNAME"], company_people["LASTNAME"])
                        if len(str(last)) > 1 and re.search(rf"\b{re.escape(str(first).lower())}\b.{{0,30}}\b{re.escape(str(last).lower())}\b", text)]
        if people_found:
            evidence.append("person")
        if len(city) > 2 and re.search(rf"\b{re.escape(city)}\b", text):
            evidence.append("city")

        #Keep the candidate with the most evidence, and stop as soon as one is verified
        title = re.search(r"<title[^>]*>(.*?)</title>", home_page, re.I | re.S)
        if best is None or len(evidence) > len(best["evidence"]):
            best = {"url": home_url, "found_by": found_by, "evidence": evidence, "people": people_found,
                    "title": " ".join(title.group(1).split())[:150] if title else None}
        if evidence:
            break

    if best is None:
        return result, []
    result.update(STATUS = "found" if best["evidence"] else "possible", SOURCE_URL = best["url"], FOUND_BY = best["found_by"],
                  EVIDENCE = ";".join(best["evidence"]) or None, TITLE = best["title"])
    people_rows = [{"CIK": company["CIK"], "FIRSTNAME": first, "LASTNAME": last, "SOURCE": "website",
                    "SOURCE_URL": best["url"], "RETRIEVED": result["RETRIEVED"]} for first, last in best["people"]]
    return result, people_rows

def check_websites(companies, people, conn, raw_conn):
    '''This function checks every company's website, many at a time, and saves as it goes:
    every SAVE_EVERY companies the results go to raw.db and confirmed rows are marked in wealthgraph.db.
    Companies already in raw.db are skipped, so a stopped run carries on where it left off'''
    already_checked = set()
    if raw_conn.execute("SELECT name FROM sqlite_master WHERE name = 'websites'").fetchone():
        already_checked = set(pd.read_sql("SELECT CIK FROM websites", raw_conn)["CIK"])
    to_check = companies[~companies["CIK"].isin(already_checked)]
    if WEBSITE_SAMPLE:
        to_check = to_check.sample(min(WEBSITE_SAMPLE, len(to_check)), random_state = 2026)
    print(f"Websites: {len(already_checked):,} already checked, {len(to_check):,} to check")

    people_by_company = dict(tuple(people.groupby("CIK")))
    no_people = people.iloc[0:0]
    start = time.time()

    for batch_start in range(0, len(to_check), SAVE_EVERY):
        batch = to_check.iloc[batch_start:batch_start + SAVE_EVERY]
        with ThreadPoolExecutor(max_workers = WORKERS) as pool:
            batch_results = list(pool.map(lambda company: check_company_website(company, people_by_company.get(company["CIK"], no_people)),
                                          [company for _, company in batch.iterrows()]))

        #Save the results, then mark what was confirmed
        website_results = pd.DataFrame([result for result, _ in batch_results])
        people_found = pd.DataFrame([row for _, rows in batch_results for row in rows])
        website_results.to_sql("websites", raw_conn, if_exists = "append", index = False)
        mark_discovered(conn, "companies", website_results[website_results["STATUS"] == "found"])
        if len(people_found) > 0:
            mark_discovered(conn, "people", people_found)

        done = batch_start + len(batch)
        minutes_left = (time.time() - start) / done * (len(to_check) - done) / 60
        print(f"  {done:,}/{len(to_check):,} checked, about {minutes_left:.0f} min left")

def main():
    companies, people = load_tables()

    states_df = pd.read_csv(STATES_PATH, keep_default_na = False)
    fields = states_df.columns.drop(["state", "url"])
    conn = sqlite3.connect(DB_PATH)
    raw_conn = sqlite3.connect(RAW_DB)

    #Source 1: State registries
    for index, each_state in states_df.iterrows():
        company_matches, people_matches = check_state_registry(companies, people, each_state, fields)

        company_matches.to_sql(f"registry_{each_state['state']}", raw_conn, if_exists = "replace", index = False)
        mark_discovered(conn, "companies", company_matches)

        if len(people_matches) > 0 : 
            mark_discovered(conn, "people", people_matches)

        confirmed_companies = company_matches["CIK"].nunique()
        confirmed_people = len(people_matches.drop_duplicates(["CIK", "FIRSTNAME", "LASTNAME"])) if len(people_matches) > 0 else 0
        print(f"{each_state['state']}: {confirmed_companies:,} companies and {confirmed_people:,} people confirmed")

    check_websites(companies, people, conn, raw_conn)

    #Summary of everything confirmed so far
    print(pd.read_sql("SELECT COUNT(*) AS companies, SUM(DISCOVERED) AS discovered FROM companies", conn))
    print(pd.read_sql("SELECT COUNT(*) AS people, SUM(DISCOVERED) AS discovered FROM people", conn))
    conn.close()
    raw_conn.close()

if __name__ == "__main__":
    main()