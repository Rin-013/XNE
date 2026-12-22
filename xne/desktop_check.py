"""Read-only native host prerequisite inventory; never accesses camera devices."""
# SPDX-License-Identifier: GPL-3.0-only
import argparse
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys

TOOLS = ("git", "clang", "cmake", "ninja", "mise", "rustc", "cargo", "pkg-config")


def check_tool(name, *, which=shutil.which, run=subprocess.run):
    """Distinguish a missing executable from an installed but unusable tool."""
    path = which(name)
    result = {"name": name, "path": path, "status": "missing"}
    if path is None:
        return result
    try:
        proc = run([path, "--version"], capture_output=True, text=True,
                   timeout=10, check=False)
    except subprocess.TimeoutExpired:
        result["status"] = "timeout"
        return result
    except OSError as exc:
        result.update(status="unusable", detail=str(exc))
        return result
    result.update(status="available" if proc.returncode == 0 else "unusable",
                  exit_code=proc.returncode,
                  detail=(proc.stdout or proc.stderr).strip()[:2000])
    return result


def report():
    sdkroot = os.environ.get("SDKROOT")
    return {
        "schema": "xne.desktop.check.v1",
        "read_only": True,
        "host": {"system": platform.system(), "release": platform.release(),
                 "machine": platform.machine(), "macos_version": platform.mac_ver()[0]},
        "python": {"executable": sys.executable, "version": platform.python_version()},
        "tools": [check_tool(name) for name in TOOLS],
        "sdkroot": {"configured": sdkroot,
                    "exists": Path(sdkroot).is_dir() if sdkroot else None},
        "boost_header_candidates": [
            {"path": str(path), "exists": path.is_file()}
            for path in (Path("/opt/homebrew/include/boost/version.hpp"),
                         Path("/usr/local/include/boost/version.hpp"))
        ],
        "note": "Version probes only; availability does not verify compiler/linker "
                "function, pinned versions, Boost search paths, or emulator readiness. "
                "No software installed or camera accessed.",
    }


def main():
    argparse.ArgumentParser(description=__doc__).parse_args()
    print(json.dumps(report(), indent=2))


if __name__ == "__main__":
    main()
