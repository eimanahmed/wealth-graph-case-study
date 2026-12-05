'''This file runs the whole case study end to end: python3 run.py

Part 1 - unique_casestudy.py : downloads Form D, coverage figures, builds results/wealthgraph.db 
Part 2 - verify_sources.py : confirms companies and people against state registries and company websites
Part 3 - classify_issuers.py : classifies every issuer and measures the classifier against hand labels
Part 4 - score_people.py : scores 30 individuals into results/scored_individuals.csv'''

import subprocess
import sys
from pathlib import Path

STEPS = {"unique_casestudy.py": "PART 1: Coverage of Form D",
         "verify_sources.py": "PART 2: Confirming companies and people (state registries, company websites)",
         "classify_issuers.py": "PART 3: Classifying issuers and measuring the classifier",
         "score_people.py": "PART 4: Scoring 30 individuals"}
BASE = Path(__file__).resolve().parent

def main():
    '''This function runs each part in order'''
    for step, title in STEPS.items():
        print(f"\n{'=' * 70}\n{title}\n{'=' * 70}", flush = True)
        subprocess.run([sys.executable, step], check = True, cwd = BASE)

    print("\nCase study completed. Results are stored in the results folder")

if __name__ == "__main__":
    main()