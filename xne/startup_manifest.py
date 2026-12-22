"""Validate explicit offline startup evidence; never infer a camera memory map.

This checks raw stored or bit-inverted update extents only. It does not decode
Method-4, authenticate firmware, prove loader semantics, or create a FujiMod run.
"""
import argparse
import hashlib
import json
from pathlib import Path


SCHEMA = "xne.startup.evidence.v1"
PREREQUISITES = [
    "Exact firmware identity and independently verified decode mappings",
    "Per-core entry registers and loader handoff reconstructed from this firmware",
    "Evidence-backed X-H1 hardware inputs and board wiring",
    "Firmware-required emulated address extent, distinguished from physical RAM",
    "NOR backing and any required model assets with explicit provenance",
    "Upstream-generated startup record and successful strict bounded execution",
]


def _integer(value, label, minimum=0, maximum=0xffffffff):
    if type(value) is not int or not minimum <= value <= maximum:
        raise ValueError(f"{label} must be an integer in [{minimum}, {maximum}]")
    return value


def _source(record, label):
    if not isinstance(record, dict) or not isinstance(record.get("source"), str) or not record["source"].strip():
        raise ValueError(f"{label} requires a nonempty source")


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def validate(update, manifest):
    """Check byte identity and explicit ranges; return a metadata-only receipt.

    Address/entry provenance is caller evidence, not independently confirmed by
    this validator. Inputs are bytes and JSON data; no devices or file writes.
    """
    if not isinstance(manifest, dict) or manifest.get("schema") != SCHEMA:
        raise ValueError(f"manifest schema must be {SCHEMA}")
    if manifest.get("body") != "xh1" or manifest.get("firmware") != "2.15":
        raise ValueError("manifest must explicitly select xh1 firmware 2.15")
    _source(manifest, "manifest")
    identity = _sha(update)
    if manifest.get("update_sha256") != identity:
        raise ValueError("update SHA-256 differs from manifest")
    address_space = manifest.get("address_space")
    _source(address_space, "address_space")
    limit = _integer(address_space.get("limit"), "address_space.limit", 4096, 1 << 32)
    if limit % 4096:
        raise ValueError("address_space.limit must be page-aligned")
    images = manifest.get("images")
    if not isinstance(images, list) or not images:
        raise ValueError("images must contain explicit raw extents")
    ranges, checked = [], []
    for index, image in enumerate(images):
        label = f"images[{index}]"
        _source(image, label)
        offset = _integer(image.get("offset"), label + ".offset")
        size = _integer(image.get("size"), label + ".size", 1)
        address = _integer(image.get("address"), label + ".address")
        if offset + size > len(update):
            raise ValueError(f"{label} reads past update")
        if address + size > limit:
            raise ValueError(f"{label} exceeds declared emulated address extent")
        encoding = image.get("encoding")
        if encoding not in ("stored_raw", "inverted_raw"):
            raise ValueError(f"{label}: only stored_raw and inverted_raw are supported; Method-4 needs validated decoder evidence")
        block = update[offset:offset + size]
        if encoding == "inverted_raw":
            block = bytes(byte ^ 255 for byte in block)
        digest = _sha(block)
        if image.get("sha256") != digest:
            raise ValueError(f"{label} SHA-256 differs from extent bytes")
        if any(address < end and start < address + size for start, end in ranges):
            raise ValueError(f"{label} overlaps another placed image")
        ranges.append((address, address + size))
        checked.append({"address": address, "offset": offset, "size": size,
                        "encoding": encoding, "sha256": digest, "source": image["source"]})
    entry = manifest.get("entry")
    _source(entry, "entry")
    pc = _integer(entry.get("pc"), "entry.pc")
    state = entry.get("instruction_set")
    if state not in ("arm", "thumb"):
        raise ValueError("entry.instruction_set must be arm or thumb")
    alignment = 4 if state == "arm" else 2
    if pc % alignment or not any(start <= pc and pc + alignment <= end for start, end in ranges):
        raise ValueError("entry.pc must be aligned and within a checked image")
    handoff = manifest.get("handoff")
    _source(handoff, "handoff")
    handoff_index = _integer(handoff.get("image_index"), "handoff.image_index", 0, len(images) - 1)
    if not isinstance(handoff.get("basis"), str) or not handoff["basis"].strip():
        raise ValueError("handoff requires an explicit loader-semantics basis")
    return {
        "schema": "xne.startup.validation.v1", "body": "xh1", "firmware": "2.15",
        "update": {"size": len(update), "sha256": identity},
        "status": "explicit_raw_extents_validated", "images": checked,
        "entry": entry, "handoff_image_index": handoff_index,
        "address_space": address_space, "source": manifest["source"],
        "executable_configuration": False, "remaining_prerequisites": PREREQUISITES,
        "caution": "Hashes validate byte consistency, not authenticity, loader semantics, physical RAM, or hardware fidelity. No guest instructions executed.",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("update", type=Path)
    parser.add_argument("manifest", type=Path)
    args = parser.parse_args()
    try:
        receipt = validate(args.update.read_bytes(), json.loads(args.manifest.read_text()))
    except (OSError, ValueError) as error:
        parser.exit(1, f"startup evidence refused: {error}\n")
    print(json.dumps(receipt, indent=2))


if __name__ == "__main__":
    main()
