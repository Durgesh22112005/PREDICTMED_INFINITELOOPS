"""Generate clearly synthetic CKD demo CSVs for local pipeline testing only.

The generated trajectories and labels are simulator scenarios. They are not
sampled from patients and must not be used to estimate clinical performance.
"""

from __future__ import annotations

import csv
import random
from datetime import date, timedelta
from pathlib import Path


SEED = 20261214
PATIENT_COUNT = 1_000
VISIT_MONTHS = (0, 3, 6, 9, 12)
OUTPUT_DIR = Path(__file__).resolve().parents[1] / "data" / "synthetic_demo"

PATIENT_COLUMNS = ("patient_reference", "age", "sex", "ckd_stage")
LAB_COLUMNS = ("patient_reference", "test_name", "test_value", "unit", "observed_at", "source")
ML_COLUMNS = (
    "patient_reference", "patient_group", "index_date", "age", "baseline_egfr",
    "baseline_creatinine", "baseline_bun", "baseline_uacr", "synthetic_progression_12m",
    "label_kind",
)


def stage_for(egfr: float) -> str:
    if egfr >= 90:
        return "G1"
    if egfr >= 60:
        return "G2"
    if egfr >= 45:
        return "G3a"
    if egfr >= 30:
        return "G3b"
    if egfr >= 15:
        return "G4"
    return "G5"


def fmt(value: float, places: int = 2) -> str:
    return f"{value:.{places}f}"


def write_csv(path: Path, columns: tuple[str, ...], rows: list[dict[str, object]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns, extrasaction="raise")
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    rng = random.Random(SEED)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    patients: list[dict[str, object]] = []
    observations: list[dict[str, object]] = []
    model_rows: list[dict[str, object]] = []
    base_day = date(2024, 1, 1)

    for number in range(1, PATIENT_COUNT + 1):
        reference = f"SYN-{number:06d}"
        age = rng.randint(25, 85)
        sex = rng.choice(("Female", "Male", "Unspecified"))
        baseline_egfr = rng.uniform(12, 92)
        progressing = rng.random() < 0.25
        annual_slope = rng.uniform(-9.0, -3.0) if progressing else rng.uniform(-0.8, 0.8)
        baseline_creatinine = max(0.55, 5.2 - baseline_egfr * 0.047 + rng.uniform(-0.15, 0.15))
        baseline_bun = max(5.0, 12.0 + (100 - baseline_egfr) * 0.35 + rng.uniform(-4, 4))
        baseline_uacr = max(3.0, rng.lognormvariate(3.2 + (100 - baseline_egfr) / 55, 0.75))
        index_date = base_day + timedelta(days=rng.randint(0, 60))
        patients.append({
            "patient_reference": reference,
            "age": age,
            "sex": sex,
            "ckd_stage": stage_for(baseline_egfr),
        })
        model_rows.append({
            "patient_reference": reference,
            "patient_group": reference,
            "index_date": index_date.isoformat(),
            "age": age,
            "baseline_egfr": fmt(baseline_egfr),
            "baseline_creatinine": fmt(baseline_creatinine, 3),
            "baseline_bun": fmt(baseline_bun),
            "baseline_uacr": fmt(baseline_uacr),
            "synthetic_progression_12m": int(progressing),
            "label_kind": "SYNTHETIC_SIMULATOR_SCENARIO",
        })

        for month in VISIT_MONTHS:
            elapsed_years = month / 12
            egfr = max(5.0, min(125.0, baseline_egfr + annual_slope * elapsed_years + rng.gauss(0, 1.2)))
            creatinine = max(0.4, baseline_creatinine - (egfr - baseline_egfr) * 0.045 + rng.gauss(0, 0.08))
            bun = max(4.0, baseline_bun - (egfr - baseline_egfr) * 0.30 + rng.gauss(0, 2.0))
            uacr = max(1.0, baseline_uacr * (1 + (baseline_egfr - egfr) / 100) * rng.lognormvariate(0, 0.15))
            observed_at = (index_date + timedelta(days=30 * month)).isoformat() + "T10:00:00Z"
            values = (
                ("eGFR", fmt(egfr), "mL/min/1.73m2"),
                ("serum_creatinine", fmt(creatinine, 3), "mg/dL"),
                ("BUN", fmt(bun), "mg/dL"),
                ("UACR", fmt(uacr), "mg/g"),
            )
            for test_name, test_value, unit in values:
                observations.append({
                    "patient_reference": reference,
                    "test_name": test_name,
                    "test_value": test_value,
                    "unit": unit,
                    "observed_at": observed_at,
                    "source": "SYNTHETIC_SIMULATION_ONLY",
                })

    write_csv(OUTPUT_DIR / "patients.csv", PATIENT_COLUMNS, patients)
    write_csv(OUTPUT_DIR / "lab_observations.csv", LAB_COLUMNS, observations)
    write_csv(OUTPUT_DIR / "ml_training.csv", ML_COLUMNS, model_rows)
    print(f"Generated {len(patients)} synthetic patients")
    print(f"Generated {len(observations)} synthetic lab observations")
    print(f"Generated {len(model_rows)} synthetic ML rows")
    print(f"Output directory: {OUTPUT_DIR}")


if __name__ == "__main__":
    main()
