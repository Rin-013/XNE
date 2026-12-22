"""Filter an ioreg -a -r -c IOUSBHostDevice plist from stdin. No device access."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
import plistlib
import sys

from xne.usb_inventory import SCHEMA


def inventory(roots, stage):
    if not isinstance(roots, list) or not roots:
        raise ValueError("Expected USB device roots")
    counts = Counter()
    # Each matching device is a root. Descending into hubs can double count
    # children and include interface records with the same VID and PID.
    for root in roots:
        if not isinstance(root, dict):
            raise ValueError("Invalid USB device record")
        pair = root.get("idVendor"), root.get("idProduct")
        if any(type(v) is not int or not 0 <= v <= 65535 for v in pair):
            raise ValueError("Missing or invalid USB vendor/product ID")
        counts[pair] += 1
    return {
        "schema": SCHEMA,
        "stage": stage,
        "captured_utc": datetime.now(timezone.utc).isoformat(),
        "devices": [
            dict(vid=f"{vid:04X}", pid=f"{pid:04X}", interface=None, count=n)
            for (vid, pid), n in sorted(counts.items())
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("before", "after"))
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    try:
        doc = inventory(plistlib.loads(sys.stdin.buffer.read()), args.stage)
    except (ValueError, TypeError, plistlib.InvalidFileException):
        parser.error("Invalid USB snapshot. Check ioreg output format.")
    args.directory.mkdir(parents=True, exist_ok=True)
    with (args.directory / f"{args.stage}.json").open("x", encoding="utf-8") as out:
        json.dump(doc, out, indent=2)


if __name__ == "__main__":
    main()
