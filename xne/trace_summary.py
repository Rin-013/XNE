"""Summarize offline, camera-filtered USB metadata CSV. No payloads or device access."""
import argparse
from collections import defaultdict
import csv
from decimal import Decimal, InvalidOperation
import json

FIELDS=("frame.time_epoch","frame.cap_len","usb.bus_id","usb.device_address",
        "usb.endpoint_address","usb.transfer_type")

def number(value):
    return int(value,16 if value.lower().startswith("0x") else 10)

def summarize(stream,bus,address):
    reader=csv.DictReader(stream)
    if tuple(reader.fieldnames or ()) != FIELDS:
        raise ValueError("Expected exact metadata-only CSV header")
    groups=defaultdict(lambda:{"frames":0,"captured_frame_bytes":0})
    first=last=None
    for row in reader:
        if None in row or any(row[k] is None for k in FIELDS):
            raise ValueError("Malformed CSV row")
        if not row["usb.bus_id"] or not row["usb.device_address"]:
            continue
        if (number(row["usb.bus_id"]),number(row["usb.device_address"])) != (bus,address):
            continue
        try:
            ts=Decimal(row["frame.time_epoch"])
            length=number(row["frame.cap_len"])
        except (ValueError,InvalidOperation) as exc:
            raise ValueError("Invalid frame metadata") from exc
        if not ts.is_finite() or length<0:
            raise ValueError("Invalid timestamp or length")
        ep=number(row["usb.endpoint_address"]) if row["usb.endpoint_address"] else None
        typ=number(row["usb.transfer_type"]) if row["usb.transfer_type"] else None
        if ep is not None and not 0<=ep<=255:
            raise ValueError("Invalid endpoint")
        if typ is not None and not 0<=typ<=255:
            raise ValueError("Invalid transfer type")
        key=(ep if ep is not None else -1,typ if typ is not None else -1)
        groups[key]["frames"]+=1
        groups[key]["captured_frame_bytes"]+=length
        first=ts if first is None else min(first,ts)
        last=ts if last is None else max(last,ts)
    return {"schema":"xne.usb.trace-summary.v1",
            "duration_s":float(last-first) if first is not None else None,
            "endpoints":[{"endpoint":hex(ep) if ep>=0 else None,
                          "transfer_type":typ if typ>=0 else None,**v}
                         for (ep,typ),v in sorted(groups.items())],
            "caution":"Captured frame bytes include capture headers and possibly both request/completion; not payload bandwidth or command latency. USB address can change on reconnect."}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("csv")
    p.add_argument("--bus",type=int,required=True)
    p.add_argument("--address",type=int,required=True)
    a=p.parse_args()
    with open(a.csv,encoding="utf-8-sig",newline="") as stream:
        print(json.dumps(summarize(stream,a.bus,a.address),indent=2))
if __name__=="__main__":
    main()
