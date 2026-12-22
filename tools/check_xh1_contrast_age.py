"""Offline test of an extra simulated contrast sample. No camera or firmware input."""
import csv
import json
from pathlib import Path
from statistics import mean

from .observe_xh1_focus import checked_peak, check_new_output
from .xh1_live_view import FRAME, grating_score

EVIDENCE = Path(__file__).resolve().parents[1] / "evidence"


def observations(folder=EVIDENCE):
    rows = json.loads((folder / "xh1-af-observer.json").read_text())
    with (folder / "xh1-af-observer-timing.csv").open() as timing, \
            (folder / "xh1-af-contrast-output.csv").open() as outputs:
        for row, t, s in zip(rows, csv.DictReader(timing), csv.DictReader(outputs), strict=True):
            if (row["run"] != t["run"] or row["run"] != s["run"]
                    or row["tick"] != int(t["request"]) or row["tick"] != int(s["request"])):
                raise ValueError("Mismatched scan and timing evidence")
            frame, read, decision = (int(t[key]) for key in ("frame", "read", "decision"))
            produced, position, score = (int(s[key]) for key in ("produced", "position", "score"))
            if not (frame <= read < produced < decision < row["tick"]
                    and frame % FRAME == produced % FRAME == 0
                    and 0 <= position <= 2048 and 0 <= score <= 96 * 1024):
                raise ValueError("Invalid observation or timing")
            yield dict(row, read=read), frame, decision, (produced, position, score)


def compare(row, frame, decision, output, target):
    points, later = row["points"], row["later"]
    original = checked_peak(points, later)
    filtered = check_new_output(points, later, frame, decision, output)
    return row["guest"], target, original, filtered


def retreat(row, frame, decision, output, delay, *, lag=None):
    """Perturb only the post-read trajectory, leaving all earlier inputs fixed."""
    produced, position, recorded = output
    if row["run"] not in ("move_1", "delayed-move") or delay not in range(9):
        raise ValueError("Expected a moving control and a delay of zero to eight frames")
    disc = row["run"] == "delayed-move"
    if (produced != frame + 6 * FRAME or position != 2048
            or recorded != grating_score(position - 1408, disc=disc)
            or checked_peak(row["points"], row["later"]) is None):
        raise ValueError("Expected the verified second moving scan at the endpoint")
    if lag is not None:
        # Counterfactual: a score at every render tick, delayed by lag ticks.
        # Retain the recorded extra output if the alternative is older.
        if lag < 0:
            raise ValueError("Negative latency")
        produced = max(produced, (decision - lag - 1) // FRAME * FRAME)

    def target(tick):
        elapsed = min(8 * FRAME, max(0, tick - frame - delay * FRAME))
        return 1408 - elapsed * 48 // FRAME

    score = grating_score(position - target(produced), disc=disc)
    return compare(row, frame, decision, (produced, position, score), target(row["tick"]))


def summary(results, column):
    errors = []
    proposed = worse = 0
    for row in results:
        guest, target = row[:2]
        estimate = row[column]
        proposed += estimate is not None
        error = abs((guest if estimate is None else estimate) - target)
        worse += error > abs(guest - target)
        errors.append(error)
    return proposed, worse, mean(errors)


def report(label, results):
    print(label, len(results), "requests")
    for index, name in ((0, "guest"), (2, "checked"), (3, "extra sample")):
        count, worse, error = summary(results, index)
        print(f"  {name:12} proposed {count:2}, worse {worse:2}, mean error {error:.2f}")


if __name__ == "__main__":
    scans = list(observations())
    read_ages = [(row["tick"] - frame) / FRAME for row, frame, _, _ in scans]
    output_ages = [(row["tick"] - out[0]) / FRAME for row, _, _, out in scans]
    for name, ages in (("last read frame", read_ages), ("extra output", output_ages)):
        print(f"{name} age at request {min(ages):.3f} to {max(ages):.3f} periods")
    report("Recorded", [compare(*scan, scan[0]["target"]) for scan in scans])
    for name in ("move_1", "delayed-move"):
        _, second = [scan for scan in scans if scan[0]["run"] == name]
        report(name + " unchanged", [compare(*second, second[0]["target"])])
        for label, lag in (("recorded timing", None), ("one-frame lag", FRAME), ("zero lag", 0)):
            results = [retreat(*second, delay, lag=lag) for delay in range(9)]
            report(f"{name} retreat, {label}", results)
            print("  delays still accepted", [i for i, row in enumerate(results) if row[3] is not None])
