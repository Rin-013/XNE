"""Replay reduced synthetic observations. No emulator or firmware required."""
import json
from pathlib import Path
from random import Random
from statistics import mean

from .observe_xh1_focus import checked_peak, contrast_peak


def compare(rows, sigma=0):
    results = []
    for seed in range(53000, 53100 if sigma else 53001):
        rng = Random(seed)

        def perturb(value):
            return max(0, round(value * (1 + rng.gauss(0, sigma)))) if sigma else value

        for row in rows:
            points = [(x, perturb(score)) for x, score in row["points"]]
            later = [perturb(score) for score in row["later"]]
            raw, checked = contrast_peak(points), checked_peak(points, later)
            guest, target = row["guest"], row["target"]
            if not sigma:
                print(row["run"], row["tick"], guest, target, raw, checked)
            results.append((guest, target, raw, checked))
    print(f"Noise {sigma:.0%}, {len(results)} requests")
    for i, name in [(0, "guest"), (2, "raw"), (3, "checked")]:
        errors = []
        accepted = worse = 0
        for row in results:
            guest, target, *_ = row
            proposal = row[i]
            accepted += proposal is not None
            error = abs((guest if proposal is None else proposal) - target)
            worse += error > abs(guest - target)
            errors.append(error)
        print(f"{name:8} proposals {accepted:4}, worse {worse:3}, MAE {mean(errors):.3f}")


if __name__ == "__main__":
    path = Path(__file__).resolve().parents[1] / "evidence/xh1-af-observer.json"
    scans = json.loads(path.read_text())
    print("Run, request tick, guest, target, raw, checked")
    for noise in (0, .01, .05, .10):
        compare(scans, noise)
    # Same visible data, then a synthetic retreat during the unobserved interval.
    print("Blind reversal control")
    last_move = {row["run"]: row for row in scans if row["run"] in ("move_1", "delayed-move")}
    compare([dict(row, target=1024) for row in last_move.values()])
