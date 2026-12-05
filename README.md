# Wealth Graph case study: private-company wealth from Form D

This project measures how much of the SEC's Form D data is usable for finding private wealth (Part 1),
confirms the companies and people behind it against 2 independent sources (Part 2), categorizes
operating companies, funds, SPVs, and shells (Part 3), and scores 30 individuals (Part 4).

## How to run the code

Requirements: Python 3.10+ and the packages in `requirements.txt`.

    pip install -r requirements.txt
    export SEC_USER_AGENT="Your Name your.email@example.com"   # the SEC asks scripts to identify themselves
    python3 run.py

`run.py` runs the four parts in order and stops if one fails. A full run takes about 2.5 hours, almost all
of it the company-website check in Part 2. For a quick test (about 10 minutes), set `WEBSITE_SAMPLE = 300`
in `verify_sources.py`.

Each part can also be run on its own, in this order:

| Part | Script | Reads | Writes |
|---|---|---|---|
| 1 | `unique_casestudy.py` | Form D data sets (downloads them to `data/`) | `results/wealthgraph.db` (companies, people), chart in `results/` |
| 2 | `verify_sources.py` | `wealthgraph.db`, `state_registries.csv` | `DISCOVERED` columns in `wealthgraph.db`; raw matches in `data/raw.db` |
| 3 | `classify_issuers.py` | Form D data, `results/label_sample.csv` (hand labels) | `issuers` table in `wealthgraph.db`; accuracy, precision and recall |
| 4 | `score_people.py` | `wealthgraph.db`, Form D data | `results/scored_individuals.csv` |

## Deliverables

- **Code:** the four scripts above and `run.py`
- **50 hand-labelled issuers:** `results/label_sample.csv` (`HAND_LABEL` and `NOTE` columns)
- **30 scored individuals:** `results/scored_individuals.csv`
- **Breakdown by state and entity type visualization:** `results/Breakdown_by_State_and_Entitytype.jpg`
- **Write-up:** `WRITEUP.md`

## Data sources and retrieval dates

| Source | Where | Retrieved |
|---|---|---|
| SEC Form D data sets, 2025Q1–2026Q3 | https://www.sec.gov/files/datastandardsinnovation/data/form-d-data-sets/ (2026) and https://www.sec.gov/files/structureddata/data/form-d-data-sets/ (earlier) | 3 Dec 2026 |
| State business registries: NY, TX, CO, PA, CT, OR | open-data portals listed in `state_registries.csv` | 4 Dec 2026 |
| Company websites | found through Clearbit's free name-to-domain lookup and domain guesses | 4 Dec 2026 |

Every confirmed company and person carries its own source URL and date (`DISCOVERED_URL`, `DISCOVERED_DATE`),
and every field in the Part 4 CSV has a source URL and retrieval date.

In `scored_individuals.csv`, name, wealth band and introduction path all come from the person's Form D filing
(`FORM_D_URL`, retrieved on `RETRIEVED`); liquidity has its own `LIQUIDITY_SOURCE_URL` because it can come
from a separate deal filing.

**Raw data:** the rows each source returned for companies are kept, unchanged, in `data/raw.db`.
The full downloads (Form D and state registries, about 1.1 GB) are too large for GitHub; they are
re-downloaded by `run.py`.

## What is most likely to break first

1. **The company-website check (Part 2).** Clearbit's name-to-domain lookup is an undocumented free service
   and could be switched off at any time; websites also time out, block scripts or change. The code skips
   failures and carries on (a stopped run resumes where it left off), but coverage would drop.
2. **State open-data portals (Part 2).** Their addresses or column names can change; each state's columns are
   listed in `state_registries.csv`, so a change is a one-line fix there.
3. **The SEC Form D download address (Part 1).** It moved in 2026; the code tries the new address, then the old one.

## Methods, results and AI use

Methods, choices, measured results, limits and how AI was used are explained in `WRITEUP.md`.