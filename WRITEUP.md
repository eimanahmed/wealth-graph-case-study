# Wealth Graph Write Up

## 1. Coverage figures

**Sample:** every Form D and amendment filed in the 18 months to the latest published quarter
(1 Apr 2025 – 30 Sep 2026), from the SEC's quarterly Form D data sets: **90,088 filings**, one row per filing
(the primary issuer).

| Measure | Result |
|---|---|
| State of incorporation | Delaware 69.7%, Cayman Islands 8.1%, Texas 2.4%, Luxembourg 1.6%, California 1.1% |
| Entity type | limited partnership 38.0%, LLC 34.8%, corporation 16.9%, other 9.6% |
| Filings naming at least one individual | **88.06%** |
| Filings whose issuer looks like an operating company | **22.28%** (14,538 companies) |

A *named individual* is an officer, director or promoter whose name is not an organisation or a placeholder.
*Operating* means not a pooled fund, no vehicle words in the name (Fund, SPV, Series…) and not a real-estate
deal entity. The breakdown chart is in `results/Breakdown_by_State_and_Entitytype.jpg`.

## 2. Measured precision

The Part 3 classifier sorts all 70,138 issuers with ordered rules into fund 45%, SPV 35%,
operating 18% and shell 2%. 50 issuers were labeled by hand (random sample, fixed seed) using a written rule,
without seeing the classifier's answers:

| | Precision | Recall |
|---|---|---|
| Operating | 0.38 (3/8) | 0.60 (3/5) |
| Fund | 0.87 (20/23) | 0.71 (20/28) |
| SPV | 0.63 (12/19) | 0.80 (12/15) |
| Shell | never predicted | 0.00 (0/2) |

Accuracy: 70%. Operating companies (5) and shells (2) are rare in a random 50, so those figures are uncertain.

**Error pattern I could not solve: funds set up as corporations.** Four of the five issuers wrongly labeled operating were funds or REITs with corporate names
 (e.g. "LAGO Apex Credit Corp", "EAGLERIDGE REALTY TRUST, INC."). They tick no pooled-fund box and use no fund words, so nothing on Form D separates them from a startup.

## 3. Work I chose not to do, and why

- **Paid or login-only sources:** registry bulk data for California, Illinois and Virginia (paid), Vermont
  (login), LinkedIn (login), and news APIs such as the New York Times (account and key). The brief excludes
  them, and the pipeline has to run on any machine without them.
- **State registries that block scripts or forbid automated use:** California rejected a test script on the
  first request; Delaware's terms prohibit data mining. I used the six states that publish free downloads
  (NY, TX, CO, PA, CT, OR).
- **Automated news search:** GDELT is free but only covers about three months; a test of EDGAR full-text
  search on the 30 companies found only incidental mentions (a lease, a bank relationship).
- **A machine-learning classifier:** Form D has no column saying what an issuer is, so there was nothing to
  train on beyond the 50 labels needed for testing.

## 4. Errors I found in my own work

1. **Texas namesakes:** Texas records no state of incorporation, so name-only matching "confirmed" 3,299
   companies, most of them different companies with the same name. Requiring the company to be based in Texas
   cut this to 906 (Pennsylvania: 881 to 203).
2. **Vehicles counted as operating in Part 1:** 943 "operating" companies share a phone number with 10 or more
   issuers, mostly SPV platforms. Part 3 adds a shared-phone rule, so Part 1's 22.28% is an overcount.
3. **Wrong websites:** matching on name alone found a Belgian consultancy for "Human AI Labs", which trades as
   Personal AI. Requiring a Form D fact on the page (phone, a named person or the city) fixed this.
4. **In the 30 scored people:** three are likely Canadian-listed mining companies (public abroad, private on
   Form D) and one is a vehicle the classifier missed.

## 5. Can this dataset be built?

Form D contains a lot of information about private companies and the people behind them, but on its own it
cannot confirm those people or show how they are connected. Free public sources only partly close the gap: a
state registry or the company's own website confirmed 44% of operating companies (6,358 of 14,538), but only
12% of the people (6,299 of 53,243). The information that matters most (who owns what, when they will have
cash, and who knows them) is not public or not available through free APIs.

A Wealth Graph can be built, but not from free public data alone. It needs paid registry data,
licensed company and news data, and the bank's own client relationships. Without them, what can be built is a
list of people worth approaching, with an estimated wealth range and a source for every fact.

## AI use

I used Claude (Anthropic) as a coding and research assistant for:
- **Explaining and planning:** understanding the Form D data sets and their fields,
  and how to best structure each part of the pipeline.
- **Researching sources:** checking which state registries, APIs and datasets are free, script-friendly and
  allowed by the brief (all 50 states, Wikidata, Clearbit, GDELT, news APIs), and testing them.
- **Code:** evaluating code design, improving code, debugging errors, and testing for robustness. 
- **Writing:** Claude drafted parts of the README and the WRITEUP.

