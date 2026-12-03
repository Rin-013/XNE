"""Compare sanitized OS USB inventories. Never opens a USB device."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re

SCHEMA = "xne.usb.inventory.v1"

def load(path, expected_stage):
    doc = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if doc.get("schema") != SCHEMA or doc.get("stage") != expected_stage:
        raise ValueError("Unexpected inventory schema or stage")
    result = Counter()
    for row in doc["devices"]:
        vid, pid, interface = row["vid"], row["pid"], row["interface"]
        count = row["count"]
        if not all(isinstance(v,str) and re.fullmatch(r"[0-9A-Fa-f]{4}",v)
                   for v in (vid,pid)):
            raise ValueError("Invalid VID/PID")
        if interface is not None and not (
            isinstance(interface,str) and re.fullmatch(r"[0-9A-Fa-f]{2}",interface)):
            raise ValueError("Invalid interface")
        if type(count) is not int or count < 1:
            raise ValueError("Invalid count")
        key = (vid.upper(),pid.upper(),interface.upper() if interface else "")
        result[key] += count
    return result

def compare(before,after):
    def rows(counts):
        return [dict(vid=k[0],pid=k[1],interface=k[2] or None,count=v)
                for k,v in sorted(counts.items())]
    return {"schema":"xne.usb.diff.v1",
            "added":rows(after-before),"removed":rows(before-after),
            "interpretation":"Candidates only: confirm camera identity with USBView; PnP rows are not physical device counts."}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("before")
    p.add_argument("after")
    a=p.parse_args()
    print(json.dumps(compare(load(a.before,"before"),load(a.after,"after")),indent=2))
if __name__=="__main__":
    main()
