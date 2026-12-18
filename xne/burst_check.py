"""Compare automatic picks with labels collected before showing any prediction."""
from collections import Counter
from dataclasses import dataclass
import json
import re
from time import perf_counter

from .photos import is_raf
from .sharpness import _frames, _measure, _region, _track_frame, regions, track_frames

METHODS = ("fixed", "track", "wider")
TURN_METHODS = ("turns", "wide turns")


def _tracking_options(method):
    if method not in ("track", "wider", *TURN_METHODS):
        raise ValueError("Unknown method")
    return dict(reacquire=method in ("wider", "wide turns"), rotate=method in TURN_METHODS)


@dataclass(frozen=True)
class Label:
    grade: str
    box: tuple | None = None

    def __post_init__(self):
        if self.grade not in ("sharp", "soft", "absent", "unsure"):
            raise ValueError("Unknown label")
        if (self.grade in ("sharp", "soft")) != (self.box is not None):
            raise ValueError("Only visible subjects need a box")


def overlap(a, b):
    """Intersection over union of two oriented pixel boxes."""
    if a is None or b is None:
        return 0.
    def area(box):
        l, t, r, d = box
        return max(0, r-l)*max(0, d-t)
    shared = area((max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])))
    return shared / (area(a) + area(b) - shared)


def predictions(paths, box, method, low_light):
    """The initial selection is the only human input to any automatic method."""
    if method == "fixed":
        for path, crop in regions(paths, box):
            yield _measure(crop, low_light)[0], path, box
    else:
        yield from track_frames(paths, box, low_light=low_light, **_tracking_options(method))


def numbering_breaks(paths):
    """Index known jumps in selected file numbers without inferring shutter times."""
    breaks = {}
    previous = None
    for i, path in enumerate(paths):
        match = re.fullmatch(r"(.*?)([0-9]+)", path.stem)
        current = (match[1], int(match[2])) if match else None
        if previous and current:
            if current[0] != previous[0]:
                breaks[i] = "New prefix"
            elif current[1] == previous[1]:
                breaks[i] = "Same number"
            elif current[1] != previous[1]+1:
                breaks[i] = "Gap before"
        previous = current
    return breaks


def return_events(labels, results, breaks):
    """Count only uninterrupted Absent runs bracketed by visible labels."""
    events = []
    start = None
    for i, label in enumerate(labels):
        if i in breaks:
            start = None
            continue
        if label.grade == "absent":
            if i and labels[i-1].box is not None:
                start = i
            continue
        if start is not None and label.box is not None:
            hits = results[start:i].count("false_match")
            events.append(dict(first_absent=start+1, frame=i+1, result=results[i],
                               false_matches=hits, clean=hits == 0 and results[i] == "matched"))
        start = None
    return events


def score(labels, rows, *, breaks=()):
    """Keep every frame in the ranking, including absent and uncertain ones."""
    scores, boxes = zip(*rows)
    best = max((i for i, v in enumerate(scores) if v is not None), key=scores.__getitem__)
    results = []
    for label, box in zip(labels, boxes, strict=True):
        if label.grade == "unsure":
            result = "unknown"
        elif label.grade == "absent":
            result = "clear" if box is None else "false_match"
        elif box is None:
            result = "missed"
        elif overlap(label.box, box) >= .75:
            result = "matched"
        else:
            result = "off_target"
        results.append(result)

    # A supplied template is always a hit. It remains eligible to win.
    counts = Counter(results[1:])
    outcome = labels[best].grade if results[best] == "matched" else results[best]
    return dict(pick=best+1, outcome=outcome, matched=counts["matched"],
                missed=counts["missed"], off_target=counts["off_target"],
                false_matches=counts["false_match"], results=results,
                returns=return_events(labels, results, breaks))


def snapshot(paths):
    """Local-only file identity and edit check. No file identifiers enter a report."""
    return tuple((s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns) for s in (p.stat() for p in paths))


def compare(paths, labels, *, low_light=False, original=None, rotate=False):
    """Yield progress per file, then one report. Never accept an edited tracking run."""
    paths, labels = tuple(paths), tuple(labels)
    if (len(paths) < 2 or len(labels) != len(paths) or not all(isinstance(x, Label) for x in labels)
            or labels[0].box is None):
        raise ValueError("Label every frame, starting with a visible subject")
    before = snapshot(paths)
    if original is not None and original != before:
        raise ValueError("The burst changed during labeling. Reopen the images.")
    if len({s[:2] for s in before}) != len(paths):
        raise ValueError("Each frame must be a separate file")
    report = dict(schema="xne.burst.check.v1", low_light=low_light,
                  labels=[label.grade for label in labels],
                  visible_after_first=sum(label.box is not None for label in labels[1:]),
                  methods={})
    if is_raf(paths[0]):
        report["source"] = "raf_preview"
    breaks = numbering_breaks(paths)
    if breaks:
        report["numbering_breaks"] = [i+1 for i in breaks]
    methods = METHODS + TURN_METHODS if rotate else METHODS
    total = len(paths)*len(methods)
    anchor = labels[0].box
    frames = _frames(paths)
    rows = {name: [] for name in methods}
    trackers = {}
    elapsed = Counter()
    for i in range(len(paths)):
        start = perf_counter()
        _, image = next(frames)
        load = perf_counter()-start
        try:
            for index, name in enumerate(methods):
                start = perf_counter()
                if name == "fixed":
                    box = _region(image, anchor)
                    value = _measure(image.crop(box), low_light)[0]
                else:
                    trackers[name], value, box = _track_frame(
                        image, anchor, trackers.get(name), low_light=low_light, **_tracking_options(name))
                # Each method's standalone cost includes the same shared decode.
                elapsed[name] += load + (perf_counter()-start)
                rows[name].append((value, box))
                yield i*len(methods)+index+1, total
        finally:
            image.close()
    for name in methods:
        result = score(labels, rows[name], breaks=breaks)
        result["ms_per_file"] = round(1000*elapsed[name]/len(paths), 3)
        report["methods"][name] = result
    if snapshot(paths) != before:
        raise ValueError("The burst changed during comparison. Reopen the images.")
    return report


def save_report(path, report):
    """Create a new local summary without file names, metadata or pixels."""
    with path.open("x", encoding="utf-8") as out:
        json.dump(report, out, indent=2, allow_nan=False)
        out.write("\n")
