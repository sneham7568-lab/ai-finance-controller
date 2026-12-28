"""Synthetic stress data set: many payments share the same amount and date, ids carry 1 to 3 typos, and fees and dates sit on the limits.

Writes data/payments_hard.csv, data/bank_hard.csv and data/answer_key_hard.csv (seed 42). No real data.
Unlike the other generators, the answer key here also records the bank id each payment should be linked to (bank_id).
Run from anywhere: python scripts/gen_hard.py
"""
import random
import string
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd

DATA = Path(__file__).resolve().parent.parent / "data"
DATA.mkdir(exist_ok=True)
random.seed(42)
ALNUM = string.ascii_uppercase + string.digits
PRICES = [199, 299, 399, 499, 599, 749, 999, 1299, 1499, 1999, 2499, 2999, 3999, 4999, 5000, 250, 500, 1000, 1500, 2000]
PLAN = [("exact", 600), ("fee_diff", 150), ("edge_fee", 40), ("date_edge", 100), ("typo1", 150), ("typo2", 100),
        ("typo3", 60), ("over_fee", 100), ("date_far", 60), ("missing", 100)]
base = datetime(2026, 12, 14)


def new_id(used):
    while True:
        i = "PAY_" + "".join(random.choices(ALNUM, k=12))
        if i not in used:
            used.add(i)
            return i


def typo(pid, k):
    body = list(pid[4:])
    for pos in random.sample(range(len(body)), k):
        body[pos] = random.choice([c for c in ALNUM if c != body[pos]])
    return "PAY_" + "".join(body)


used, pay, bank, key = set(), [], [], []
for cat, n in PLAN:
    for _ in range(n):
        pid = new_id(used)
        amt = float(random.choice(PRICES))
        d = base + timedelta(days=random.randint(0, 4))
        pay.append(dict(payment_id=pid, amount=amt, date=d.strftime("%Y-%m-%d")))
        bid, bamt, bd = pid, amt, d
        if cat == "fee_diff":
            bamt = round(amt * (1 - random.uniform(0.002, 0.029)), 2)
        elif cat == "edge_fee":
            bamt = round(amt * 0.97, 2)
        elif cat == "date_edge":
            bd = d + timedelta(days=random.choice([-2, 2]))
        elif cat in ("typo1", "typo2", "typo3"):
            bid = typo(pid, int(cat[-1]))
        elif cat == "over_fee":
            bamt = round(amt * (1 - random.uniform(0.035, 0.10)), 2)
        elif cat == "date_far":
            bd = d + timedelta(days=random.choice([-6, -3, 3, 6]))
        if cat != "missing":
            bank.append(dict(payment_id=bid, amount=bamt, date=bd.strftime("%Y-%m-%d")))
        key.append(dict(payment_id=pid, category=cat, bank_id="" if cat == "missing" else bid))
for k in range(60):  # decoys: bank rows with unrelated ids that fit some payment's amount and date
    src = random.choice(pay)
    bank.append(dict(payment_id=f"DECOY_{k:03d}", amount=src["amount"], date=src["date"]))
random.shuffle(bank)
pd.DataFrame(pay).sample(frac=1, random_state=3).to_csv(DATA / "payments_hard.csv", index=False)
pd.DataFrame(bank).to_csv(DATA / "bank_hard.csv", index=False)
pd.DataFrame(key).to_csv(DATA / "answer_key_hard.csv", index=False)
print("payments:", len(pay), "| bank rows:", len(bank))
print(pd.DataFrame(key)["category"].value_counts().to_string())
