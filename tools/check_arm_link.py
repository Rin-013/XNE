"""Link only XNE's observation code for an assumed Cortex-A7. No firmware or devices."""
import argparse
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]


def check(llvm_bin=None, pipeline_dir=None):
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
        sources = [Path("runtime") / (unit + ".c")
                   for unit in ("fit5", "focusnet", "observer", "peak", "selection", "phase", "pursuit")]
        entry = ["--entry=0"]
        if pipeline_dir:
            pipeline_dir = pipeline_dir.resolve()
            sources.insert(0, Path("tests/arm_pipeline.c"))
            cc.extend(["-Iruntime", "-I", pipeline_dir])
            # Synthetic test layout only. No camera addresses or startup code.
            entry = ["--entry=xne_test", "-Ttext=0x10000"]
        for source in sources:
            obj = Path(tmp) / (source.stem + ".o")
            # Default clang can emit an unaligned store in xne_poll.
            subprocess.run([*cc, "-mcpu=cortex-a7", "-mfpu=vfpv4", "-mfloat-abi=hard",
                            "-mno-unaligned-access",
                            "-std=c99", "-O2", "-ffreestanding", "-fno-pie", "-fstack-usage",
                            "-Wall", "-Wextra", "-Werror", "-c", source,
                            "-o", obj], check=True, cwd=ROOT)
            print(obj.with_suffix(".su").read_text(), end="", flush=True)
            objects.append(obj)

        # Retain every function. A relocatable link alone would allow unresolved
        # compiler helpers. The default link has no runnable entry point.
        elf = pipeline_dir / "pipeline.elf" if pipeline_dir else Path(tmp) / "check.elf"
        subprocess.run([*linker, *entry, "--no-undefined", "--fatal-warnings",
                        *objects, "-o", elf], check=True)
        symbols = subprocess.check_output([nm, "--undefined-only", elf], text=True)
        if symbols.strip():
            raise RuntimeError(f"Unresolved runtime symbols {symbols}")
        subprocess.run([size, "-A", elf], check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--llvm-bin", type=Path,
                        help="use Clang and this Rust toolchain's rust-lld, llvm-nm and llvm-size")
    parser.add_argument("--pipeline-dir", type=Path,
                        help="link the synthetic test using cases.h and weights.h here, writing pipeline.elf")
    args = parser.parse_args()
    check(args.llvm_bin, args.pipeline_dir)
