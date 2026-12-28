"""Synthetic data generator (seeded, no real data). Writes into ../data. Run from anywhere: python scripts/gen_real.py"""
import numpy as np
import pandas as pd
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"
DATA.mkdir(exist_ok=True)

rng = np.random.default_rng(7)
N = 5000
ALNUM = list("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789")
PRICE_POINTS = [199, 299, 399, 499, 599, 749, 999, 1299, 1499, 1999, 2499, 2999, 3999]
days = pd.bdate_range("2026-12-01", "2026-12-21")


def new_id():
    return "pay_" + "".join(rng.choice(ALNUM, 14))


ids = set()
while len(ids) < N:
    ids.add(new_id())
ids = sorted(ids)
rng.shuffle(ids)

amount = np.where(rng.random(N) < 0.45, rng.choice(PRICE_POINTS, N),
                  np.round(rng.uniform(50, 5000, N), 2)).astype(float)
method = rng.choice(["upi", "card", "netbanking", "wallet"], N, p=[0.5, 0.3, 0.15, 0.05])
rate = np.where(method == "upi", 0.0, 0.0236)
pdate = rng.choice(days, N)

cats = rng.choice(
    ["clean", "date_shift", "id_case", "id_prefix", "id_typo", "missing", "big_diff", "duplicate"],
    N, p=[0.70, 0.08, 0.04, 0.03, 0.04, 0.03, 0.03, 0.05])

pay = pd.DataFrame({"payment_id": ids, "amount": amount, "date": pd.to_datetime(pdate).strftime("%Y-%m-%d")})
brows = []


def typo(s):
    body = list(s[4:])
    kind = rng.integers(0, 3)
    i = int(rng.integers(0, len(body)))
    if kind == 0:
        swap = {"0": "O", "O": "0", "1": "l", "l": "1", "I": "l", "5": "S", "S": "5"}
        body[i] = swap.get(body[i], rng.choice([c for c in ALNUM if c != body[i]]))
    elif kind == 1 and i < len(body) - 1:
        body[i], body[i + 1] = body[i + 1], body[i]
        if body[i] == body[i + 1]:
            body[i] = rng.choice([c for c in ALNUM if c != body[i]])
    else:
        del body[i]
    return "pay_" + "".join(body)


for k in range(N):
    pid, c = ids[k], cats[k]
    amt, d = float(amount[k]), pd.Timestamp(pdate[k])
    if c == "missing":
        if rng.random() < 0.5:
            brows.append((f"UTR{rng.integers(10**9, 10**10)}", amt, d + pd.Timedelta(days=int(rng.integers(0, 2)))))
        continue
    net = round(amt * (1 - rate[k]), 2)
    bdate = d
    bid = pid
    if c == "date_shift":
        bdate = d + pd.Timedelta(days=int(rng.integers(1, 3)))
    elif c == "id_case":
        bid = pid.upper() if rng.random() < 0.7 else pid.lower()
    elif c == "id_prefix":
        bid = pid[4:] if rng.random() < 0.6 else " " + pid + " "
    elif c == "id_typo":
        bid = typo(pid)
    elif c == "big_diff":
        net = round(amt * rng.uniform(0.4, 0.9), 2)
    brows.append((bid, net, bdate))
    if c == "duplicate":
        brows.append((bid, net, bdate))

for _ in range(int(0.02 * N)):
    brows.append((f"NEFT{rng.integers(10**9, 10**10)}", float(rng.choice(PRICE_POINTS)) if rng.random() < 0.6
                  else round(float(rng.uniform(50, 5000)), 2), pd.Timestamp(rng.choice(days))))

bank = pd.DataFrame(brows, columns=["payment_id", "amount", "date"])
bank["date"] = pd.to_datetime(bank["date"]).dt.strftime("%Y-%m-%d")
bank = bank.sample(frac=1, random_state=7).reset_index(drop=True)

key = pd.DataFrame({"payment_id": ids, "category": np.where(cats == "duplicate", "clean", cats)})
key["category"] = key["category"].replace({"date_shift": "date_shift", "id_prefix": "id_typo", "id_case": "id_typo"})
key.loc[key.payment_id.isin([ids[i] for i in range(N) if cats[i] == "clean"]), "category"] = "clean"

pay.to_csv(DATA / "payments_real.csv", index=False)
bank.to_csv(DATA / "bank_real.csv", index=False)
key.to_csv(DATA / "answer_key_real.csv", index=False)
print(len(pay), len(bank), key["category"].value_counts().to_dict())
