"""Link only XNE's observation code for an assumed Cortex-A7. No firmware or devices."""
import argparse
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]


def check(llvm_bin=None):
    if llvm_bin:
        cc = ["clang", "--target=arm-none-eabi"]
        linker = [llvm_bin / "rust-lld", "-flavor", "gnu"]
        nm, size = llvm_bin / "llvm-nm", llvm_bin / "llvm-size"
    else:
        prefix = "arm-linux-gnueabihf-"
        cc, linker = [prefix+"gcc"], [prefix+"ld"]
        nm, size = prefix+"nm", prefix+"size"

    with TemporaryDirectory() as tmp:
        objects = []
        for unit in ("fit5", "focusnet", "observer", "selection"):
            obj = Path(tmp) / (unit+".o")
            subprocess.run([*cc, "-mcpu=cortex-a7", "-mfpu=vfpv4", "-mfloat-abi=hard",
                            "-std=c99", "-O2", "-ffreestanding", "-fno-pie", "-fstack-usage",
                            "-Wall", "-Wextra", "-Werror", "-c", f"runtime/{unit}.c",
                            "-o", obj], check=True, cwd=ROOT)
            print(obj.with_suffix(".su").read_text(), end="", flush=True)
            objects.append(obj)

        # Retain every function. A relocatable link alone would allow unresolved
        # compiler helpers. This ELF has no startup code or runnable entry point.
        elf = Path(tmp) / "check.elf"
        subprocess.run([*linker, "--entry=0", "--no-undefined", "--fatal-warnings",
                        *objects, "-o", elf], check=True)
        symbols = subprocess.check_output([nm, "--undefined-only", elf], text=True)
        if symbols.strip():
            raise RuntimeError(f"Unresolved runtime symbols {symbols}")
        subprocess.run([size, "-A", elf], check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--llvm-bin", type=Path,
                        help="use Clang and this Rust toolchain's rust-lld, llvm-nm and llvm-size")
    check(parser.parse_args().llvm_bin)
