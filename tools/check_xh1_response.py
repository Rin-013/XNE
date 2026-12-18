"""Audit AF-C feedback timing and rank simulated pre-rescan crops offline."""
import csv
import math
from pathlib import Path

from .check_xh1_contrast_age import observations
from .xh1_live_view import (FRAME, RELEASE, disc_amplitude, grating_score,
                            track_target, travel_position)

EVENTS = Path(__file__).resolve().parents[1] / "evidence/xh1-af-response.csv"
HISTORY = ("minus3", "minus2", "minus1", "current")


def events(path=EVENTS):
    for run, _, row in rescans(path):
        yield run.split("_")[0], row


def rescans(path=EVENTS):
    """Join on run and request, including both decisions for the same scene."""
    with path.open() as file:
        for (scan, *_), row in zip(observations(), csv.DictReader(file), strict=True):
            run = row.pop("run")
            r = {k: int(v) for k, v in row.items()}
            if run != scan["run"] or r["request"] != scan["tick"]:
                raise ValueError("Unpaired approach")
            f = r["frame"]
            if not (f % FRAME == 0 and r["request"] < r["end"] < f-2*FRAME
                    and r["end"] < r["reply"] < f < r["read"] < r["mode"]
                    < r["drive"] < f+FRAME < RELEASE):
                raise ValueError("Invalid feedback timing")
            if not (r["position"] == r["contrast_position"] == scan["guest"]
                    and r["destination"] == 2048):
                raise ValueError("Unexpected feedback or rescan")
            profile = run.split("_")[0]
            factor = int(run.split("_")[1]) if "_" in run else 1
            after = travel_position(f+FRAME, r["drive"], r["position"], r["destination"],
                                    r["drive"] + factor*2_880_000)
            if r["following"] != after:
                raise ValueError("Following frame disagrees with rescan")
            for i, key in enumerate(HISTORY, -3):
                if r[key] != position(r, f+i*FRAME):
                    raise ValueError("Approach history disagrees with virtual travel")
            error = r["current"] - track_target(profile, f)
            if r["score"] != grating_score(error, disc=profile.startswith("delayed-")):
                raise ValueError("Contrast disagrees with virtual target")
            yield run, scan["guest"], r


def position(row, tick):
    return travel_position(tick, row["request"], 2048, row["position"], row["end"])


def crop(amplitude):
    """Generate the signed chart in the fixture's eight-bit video range."""
    from PIL import Image
    luma = [math.floor(126.5 + amplitude * math.cos(x * math.pi / 4)) for x in range(8)]
    period = bytes((298 * (y - 16) + 128) >> 8 for y in luma)
    return Image.frombytes("L", (64, 48), period * (8 * 48))


def exposure(profile, row, tick, duration, samples=64):
    """Average signed grating amplitude before quantizing. End exposure at tick."""
    disc = profile.startswith("delayed-")
    count = samples if duration else 1
    total = 0.
    for i in range(count):
        t = tick - (2*i+1)*duration//(2*count)
        error = position(row, t) - track_target(profile, t)
        total += disc_amplitude(error) if disc else 96*math.exp(-.5*(error*math.pi/1024)**2)
    return total/count


def pick(images):
    """Use the Mac reviewer's ranking on the fixed central detail."""
    from xne.review import Match, suggested
    from xne.sharpness import detail
    box = (0, 0, 64, 48)
    matches = [Match(detail(image, box)[0], box, False, False) for image in images]
    return suggested(matches, set(), ending_at=len(matches)-1)


def replay(profile, row, duration=0, samples=64):
    if not 0 <= duration <= FRAME or samples <= 0:
        raise ValueError("Invalid exposure")
    frame = row["frame"]
    ticks = range(frame-3*FRAME, frame+1, FRAME)
    amplitudes = [exposure(profile, row, t, duration, samples) for t in ticks]
    images = [crop(a) for a in amplitudes]
    # Compare unquantized response to a stationary chart at the tolerance edge.
    threshold = grating_score(32, disc=profile.startswith("delayed-"))
    hits = [round(abs(a)*1024) >= threshold for a in amplitudes]
    index = pick(images)
    return dict(latest=hits[-1], best=hits[index], available=any(hits), age=3-index)


if __name__ == "__main__":
    rows = list(events())
    for key in ("mode", "drive"):
        gaps = [r[key]-r["read"] for _, r in rows]
        print("ticks from read to", key, min(gaps), max(gaps))
    print("following within tolerance", sum(abs(r["following"] - track_target(p, r["frame"]+FRAME))
                                            <= 32 for p, r in rows))
    print("exposure_ticks latest picked available")
    for duration in (0, FRAME//16, FRAME//8, FRAME//4, FRAME//2, FRAME):
        results = [replay(p, r, duration) for p, r in rows]
        print(duration, *(sum(result[k] for result in results) for k in ("latest", "best", "available")))
