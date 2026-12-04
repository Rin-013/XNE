"""Inspect a separate FujiMod checkout without executing firmware or a camera.

This is a catalog inventory, not FujiMod's planner and not proof of a boot.
It never creates or edits upstream records. Firmware bytes stay local.
"""
import argparse
import json
from pathlib import Path
import subprocess

from xne.firmware_inventory import inspect

UPSTREAM_REVISION = "f10731754c03ee7ddfe2aa751c7b8d1907c86b92"


def _record(path):
    if not path.is_file():
        return None
    value = json.loads(path.read_text())
    if not isinstance(value, dict):
        raise ValueError(f"{path.name}: expected a JSON object")
    return value


def inspect_catalog(root, update=None):
    """Return exact-model record gaps; no inference from sibling cameras."""
    root = Path(root)
    body = _record(root / "catalog/bodies/xh1/body.json")
    directory = root / "catalog/firmware/xh1/2.15"
    firmware = _record(directory / "firmware.json")
    startup = _record(directory / "application-startup.generated.json")
    run = _record(root / "configurations/emulator/xh1-215/run.json")
    if body is not None and (body.get("id") != "xh1" or body.get("soc_id") != "xpp"):
        raise ValueError("X-H1 body record does not identify xh1 / xpp")
    if firmware is not None and (firmware.get("id") != "xh1-215"
                     or firmware.get("body_id") != "xh1"
                     or firmware.get("version") != "2.15"):
        raise ValueError("firmware record does not identify X-H1 2.15")
    if startup is not None and (startup.get("firmware_id") != "xh1-215"
                    or startup.get("kind") != "xpp"):
        raise ValueError("startup record does not identify X-H1 / XPP")

    gaps = []
    if body is None:
        gaps.append("body_record")
    if firmware is None:
        gaps.append("firmware_identity")
    if startup is None:
        gaps.append("application_startup")
    # A firmware memory plan can supply a modeled address extent when the
    # body has no DRAM fact. Neither field establishes physical RAM capacity.
    if not (body and body.get("dram_bytes")) and not (
            firmware and firmware.get("dram_address_space")):
        gaps.append("declared_memory_extent")
    hardware = (body or {}).get("hardware", {})
    if not isinstance(hardware, dict):
        raise ValueError("X-H1 hardware record must be an object")
    if not hardware.get("board"):
        gaps.append("body_board_facts")

    identity = None
    if update is not None:
        inventory = inspect(update)
        identity = {key: inventory[key] for key in ("size", "sha256")}
        if firmware is not None and firmware.get("update") != identity:
            raise ValueError("local update does not match the catalog identity")
        if startup is not None and startup.get("firmware_sha256") != identity["sha256"]:
            raise ValueError("local update does not match the startup identity")

    return {
        "schema": "xne.emulator.catalog-probe.v1",
        "body": "xh1",
        "firmware": "2.15",
        "method": "read-only source inspection; FujiMod planner not executed",
        "records": {
            "body": body is not None,
            "firmware_identity": firmware is not None,
            "application_startup": startup is not None,
            "run_configuration": run is not None,
        },
        "local_update": identity,
        "gaps": gaps,
        "execution_verified": False,
        "caution": "Record presence is not validity or boot readiness. Run defaults "
                   "are optional. Memory extents are not measured physical RAM. "
                   "This probe does not inspect devices or validate startup code.",
    }


def probe(root, update=None, git="git"):
    result = subprocess.run(
        [git, "-C", str(root), "rev-parse", "HEAD"], check=True,
        capture_output=True, text=True, timeout=15,
    )
    revision = result.stdout.strip()
    if revision != UPSTREAM_REVISION:
        raise ValueError(f"FujiMod revision {revision} is not the pinned {UPSTREAM_REVISION}")
    changes = subprocess.run(
        [git, "-C", str(root), "status", "--porcelain", "--untracked-files=normal"],
        check=True, capture_output=True, text=True, timeout=15,
    )
    report = inspect_catalog(root, update)
    report["upstream"] = {
        "revision": revision, "working_tree_clean": not bool(changes.stdout.strip())
    }
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upstream", type=Path, required=True)
    parser.add_argument("--update", type=Path)
    parser.add_argument("--git", default="git", help="Git binary; useful with macOS tool shims")
    args = parser.parse_args()
    try:
        report = probe(args.upstream, args.update, args.git)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, f"catalog probe failed: {error}\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
