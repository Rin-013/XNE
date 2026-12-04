"""Read a local X-H1 2.15 update and emit section descriptor metadata only."""
import argparse
import hashlib
import json
import struct
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    parser.add_argument("inventory_path", type=Path)
    options = parser.parse_args()
    path, inventory_path = options.path, options.inventory_path
    inventory = json.loads(inventory_path.read_text())
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != inventory["sha256"]:
        raise ValueError("update hash differs from the scanner inventory")
    image = raw.translate(bytes(reversed(range(256))))
    anchor = inventory["raw_header_candidates"][0]
    compressed = inventory["validated_method4_streams"]
    if len(compressed) != 2:
        raise ValueError("expected two validated X-H1 Method-4 streams")
    W = struct.Struct("<I")
    ROW = struct.Struct("<9I")
    OVERLAY = struct.Struct("<6I")
    base_pattern = W.pack(anchor["declared_base"])
    matches = []
    pos = -1
    while (pos := image.find(base_pattern, pos + 1)) >= 0:
        start = pos - 4
        if start < 0 or start % 4 or start + 10 * ROW.size > len(image):
            continue
        rows = [ROW.unpack_from(image, start + i * ROW.size) for i in range(10)]
        if [row[0] for row in rows] != [*range(9), 0xff] or any(rows[-1][1:]):
            continue
        bias = anchor["dat_offset"] - rows[0][5]
        if rows[0][2] != anchor["size"] or rows[0][8] != 0:
            continue
        if any(
            (rows[idx][1], rows[idx][2], rows[idx][5] + bias, rows[idx][8]) !=
            (stream["inner_header"]["base"], stream["inner_header"]["initialized_size"],
             stream["dat_offset"], 1)
            for idx, stream in zip((5, 6), compressed, strict=True)
        ):
            continue
        matches.append((start, bias, rows[:-1]))
    if len(matches) != 1:
        raise ValueError(f"expected one candidate, got {len(matches)}")
    start, bias, rows = matches[0]
    block_offset = start - 0x40
    if not 0 <= block_offset or block_offset + 1024 > len(image):
        raise ValueError("descriptor block outside update")
    section_address, overlay_group_address = struct.unpack_from("<2I", image, block_offset)
    block_base = section_address - (start - block_offset)
    group_offset = block_offset + (overlay_group_address - block_base)
    if not start + 10 * ROW.size <= group_offset <= block_offset + 1024 - 12:
        raise ValueError("overlay group pointer outside descriptor block")
    overlay_address, group_base, group_size = struct.unpack_from("<3I", image, group_offset)
    overlay_offset = block_offset + (overlay_address - block_base)
    if not group_offset + 12 <= overlay_offset <= block_offset + 1024 - 16 * OVERLAY.size:
        raise ValueError("overlay table pointer outside descriptor block")
    overlays = []
    for index in range(16):
        logical_id, address, size, reserved, flags, semaphore = OVERLAY.unpack_from(
            image, overlay_offset + index * OVERLAY.size
        )
        if logical_id == 0xff and not any((address, size, reserved, flags, semaphore)):
            break
        if not size or reserved or flags or not group_base <= address < address + size <= group_base + group_size:
            raise ValueError("overlay row outside declared group")
        overlays.append({"logical_id": logical_id, "address": address, "size": size,
                         "semaphore": semaphore})
    else:
        raise ValueError("overlay terminator missing")
    if not overlays:
        raise ValueError("overlay table is empty")
    print(json.dumps({
        "update_sha256": inventory["sha256"],
        "section_table_dat_offset": start,
        "descriptor_block_dat_offset": block_offset,
        "descriptor_block_declared_base": block_base,
        "flash_to_dat_bias": bias,
        "section_count": len(rows),
        "section_rows": [
            {"id": row[0], "declared_base": row[1], "declared_extent": row[2],
             "dat_offset": row[5] + bias, "flash_extent": row[6], "encoding_flag": row[8]}
            for row in rows
        ],
        "terminator": 0xff,
        "overlay_group": {"declared_base": group_base, "declared_size": group_size,
                          "max_entry_end_exclusive": max(x["address"] + x["size"] for x in overlays),
                          "entries": overlays, "row7_flash_extent": rows[7][6]},
        "compressed_extent_comparison": [
            {"decoded_size": s["decoded_size"], "declared_size": s["inner_header"]["initialized_size"],
             "decoded_size_rounded_to_4096": (s["decoded_size"] + 4095) & ~4095}
            for s in compressed
        ],
        "schema": "xne.xh1-section-probe.v1",
        "physical_ram_size": None,
        "boot_handoff": None
    }, indent=2))


if __name__ == "__main__":
    main()
