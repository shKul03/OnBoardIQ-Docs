"""Generate `sample_candidates.xlsx` with three fake candidates.

Deterministic via a fixed Faker seed so re-running yields identical output.
Run from the repo root:

    python tests/sample_data/generate_sample_data.py
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd
from faker import Faker


SEED = 20260101
NUM_CANDIDATES = 3
OUT_PATH = Path(__file__).resolve().parent / "sample_candidates.xlsx"


def build_dataframe() -> pd.DataFrame:
    fake = Faker("en_IN")
    Faker.seed(SEED)

    rows: list[dict[str, object]] = []
    for idx in range(1, NUM_CANDIDATES + 1):
        rows.append(
            {
                "candidate_id": f"CAND{idx:03d}",
                "candidate_name": fake.name(),
                "email": fake.email(),
                "phone": fake.phone_number(),
                "role_applied": fake.job(),
            }
        )
    return pd.DataFrame(rows)


def main() -> None:
    df = build_dataframe()
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    df.to_excel(OUT_PATH, index=False)
    print(f"wrote {len(df)} candidates -> {OUT_PATH}")


if __name__ == "__main__":
    main()
