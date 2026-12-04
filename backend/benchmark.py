"""
Speed check for the "reconciles in seconds" claim.

    python benchmark.py            # 1,000 / 5,000 rows
    python benchmark.py 20000      # custom size
"""
import random
import sys
import time
import warnings

import pandas as pd

warnings.filterwarnings("ignore")

from services.anomaly_detector import detect_record_anomalies
from services.reconciler import find_duplicates, reconcile_data
from services.tax_checks import detect_tax_findings

NAMES = [f"COMPANY {i} LTD" for i in range(400)]
TYPES = ["interest", "dividend", "salary", "sale of shares"]


def make(n, seed, noise=False):
    rnd = random.Random(seed)
    rows = []
    for i in range(n):
        rows.append({
            "name": rnd.choice(NAMES),
            "date": pd.Timestamp("2024-04-01") + pd.Timedelta(days=rnd.randint(0, 364)),
            "amount": float(rnd.randint(1, 500) * 100),
            "type": rnd.choice(TYPES),
            "tds": 0.0,
        })
    df = pd.DataFrame(rows)
    if noise:
        df = df.sample(frac=0.95, random_state=seed).reset_index(drop=True)
        df.loc[df.sample(frac=0.05, random_state=seed).index, "amount"] += 500
    return df


def run(n):
    gov = make(n, 1)
    usr = gov.sample(frac=0.95, random_state=2).reset_index(drop=True)
    usr.loc[usr.sample(frac=0.05, random_state=3).index, "amount"] += 500

    start = time.perf_counter()
    results = reconcile_data(gov, usr)
    t_rec = time.perf_counter() - start

    start = time.perf_counter()
    find_duplicates(gov), find_duplicates(usr)
    anomalies = detect_record_anomalies(results)
    findings = detect_tax_findings(results)
    t_rest = time.perf_counter() - start

    print(f"{n:>7,} rows | reconcile {t_rec:7.2f}s | analysis {t_rest:7.2f}s "
          f"| total {t_rec + t_rest:7.2f}s | findings {len(findings):,}")


if __name__ == "__main__":
    sizes = [int(a) for a in sys.argv[1:]] or [1000, 5000]
    for size in sizes:
        run(size)
