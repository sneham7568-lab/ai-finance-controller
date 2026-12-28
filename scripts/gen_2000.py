"""Synthetic data generator (seeded, no real data). Writes into ../data. Run from anywhere: python scripts/gen_2000.py"""

import random
import pandas as pd
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"
DATA.mkdir(exist_ok=True)
from datetime import datetime, timedelta

random.seed(2000)
N = 2000
fmt = "%Y-%m-%d"

pay = pd.DataFrame({
    "payment_id": [f"P{i:04d}" for i in range(1, N + 1)],
    "amount": [random.randint(200, 5000) for _ in range(N)],
    "date": [(datetime(2026, 12, 1) + timedelta(days=random.randint(0, 20))).strftime(fmt)
             for _ in range(N)]})

ids = list(pay["payment_id"])
random.shuffle(ids)
plan = [("fee_diff", 100), ("date_shift", 80), ("missing", 50),
        ("duplicate", 40), ("id_typo", 60), ("big_diff", 60)]
category = {pid: "exact" for pid in ids}
pos = 0
for name, n in plan:
    for pid in ids[pos:pos + n]:
        category[pid] = name
    pos += n

bank_rows = []
for r in pay.itertuples(index=False):
    pid, amt, d = r.payment_id, int(r.amount), r.date
    cat = category[pid]
    if cat == "missing":
        continue
    if cat == "fee_diff":
        amt -= max(1, round(amt * 0.02))
    if cat == "date_shift":
        d = (datetime.strptime(d, fmt) + timedelta(days=random.choice([-2, -1, 1, 2]))).strftime(fmt)
    if cat == "big_diff":
        amt = round(amt * random.uniform(0.5, 0.85))
    bid = "Q" + pid[1:] if cat == "id_typo" else pid
    bank_rows.append({"payment_id": bid, "amount": amt, "date": d})
    if cat == "duplicate":
        bank_rows.append({"payment_id": bid, "amount": amt, "date": d})

orphan_ids = []
for k in range(1, 51):
    d = (datetime(2026, 12, 1) + timedelta(days=random.randint(0, 20))).strftime(fmt)
    bank_rows.append({"payment_id": f"X{k:04d}", "amount": random.randint(200, 5000), "date": d})
    orphan_ids.append(f"X{k:04d}")

bank = pd.DataFrame(bank_rows).sample(frac=1, random_state=1).reset_index(drop=True)
key = pd.DataFrame({"payment_id": list(category) + orphan_ids,
                    "category": list(category.values()) + ["orphan"] * len(orphan_ids)})

pay.to_csv(DATA / "payments_2000.csv", index=False)
bank.to_csv(DATA / "bank_2000.csv", index=False)
key.to_csv(DATA / "answer_key_2000.csv", index=False)
print("payments:", len(pay), "| bank rows:", len(bank))
print(key["category"].value_counts())
