import os,random,shlex,shutil,subprocess,tempfile,unittest
from pathlib import Path
from xne.fixed import *

ROOT=Path(__file__).resolve().parents[1]

def fixture():
    r=random.Random(123)
    return [([[r.uniform(-.7,.7) for _ in range(ni)] for _ in range(no)],
             [r.uniform(-.2,.2) for _ in range(no)]) for ni,no in DIMS]

def rescan_header(folder):
    """Export available observations and request timing, excluding target truth."""
    import csv
    import json
    from tools.observe_xh1_focus import checked_peak, gaussian_peak

    data = ROOT / "evidence"
    scans = json.loads((data / "xh1-af-observer.json").read_text())
    with (data / "xh1-af-observer-timing.csv").open() as source:
        timing = list(csv.DictReader(source))
    previous = None
    with (folder / "scans.h").open("w") as output:
        for scan, row in zip(scans, timing, strict=True):
            run = row["run"]
            frame, read, decision, request = (int(row[k]) for k in
                                              ("frame", "read", "decision", "request"))
            if (run, request) != (scan["run"], scan["tick"]) or not frame <= read < decision < request:
                raise ValueError("Unpaired archived scan and timing")
            points, later = scan["points"], scan["later"]
            peak = checked_peak(points, later)
            expected = -1 if peak is None else peak
            log_peak = gaussian_peak(points, later)
            log_expected = -1 if log_peak is None else log_peak
            pairs = ",".join(f"{{{x},{score}}}" for x, score in points)
            scores = ",".join(map(str, later)) or "0"
            print(f"{{{int(run != previous)},{frame},{read},{decision},{request},"
                  f"{scan['guest']},{expected},{log_expected},{len(points)},{len(later)},"
                  f"{{{pairs}}},{{{scores}}}}},", file=output)
            previous = run


def pipeline_headers(folder, model):
    """Generate independent integer answers for the freestanding ARM test."""
    from tools.check_xh1_delivery import FRAME, fit5, limit_projection, turn_projection

    rescan_header(folder)
    save_header(model, folder / "weights.h")
    rng = random.Random(158000)
    with (folder / "cases.h").open("w") as output:
        for i in range(512):
            history = [rng.randrange(2049) for _ in range(5)]
            if i % 4 == 0:
                history[4] = max(0, min(2048, history[2] + rng.randint(-20, 20)))
            if i % 4 == 1:
                history[1] = None
            if i < 2:
                history = [0, 2048, 0, 2048, 0] if i else [2048]*5
            horizon = (3134119, 3747744)[i % 2]
            lead = round(4096 * horizon / (10 * FRAME))
            a, b, c = history[-3:]
            x = [2*c, 2*(c-b), 2*(b-a), lead]
            fit = fit5(history, horizon)
            turn = turn_projection(history, horizon, limit_projection(history, fit))
            raw = predict_q(model, x)
            slots = ",".join(str(-1 if v is None else v) for v in history)
            print(f"{{{{{slots}}},{horizon},{lead},{fit},{turn},{raw},{motion_q(x, raw)}}},",
                  file=output)


class FixedTests(unittest.TestCase):
    def test_freestanding_pipeline(self):
        cc = shutil.which(os.environ.get("CC", "cc"))
        if not cc:
            self.skipTest("no C compiler")
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            pipeline_headers(folder, quantize(fixture()))
            exe = folder / ("pipeline.exe" if os.name == "nt" else "pipeline")
            units = [ROOT / "runtime" / (unit + ".c")
                     for unit in ("fit5", "focusnet", "observer", "peak", "selection")]
            subprocess.run([cc, "-std=c99", "-O2", "-ffreestanding", "-DXNE_TEST_MAIN",
                            "-Wall", "-Wextra", "-Werror", "-I", tmp, "-I", ROOT / "runtime",
                            ROOT / "tests/arm_pipeline.c", *units, "-o", exe], check=True)
            subprocess.run(shlex.split(os.environ.get("XNE_RUNNER", "")) + [str(exe)],
                           check=True, timeout=30)

    def test_shapes_and_ranges(self):
        m=quantize(fixture())
        self.assertEqual(sum(len(l["w"]) for l in m),336)
        self.assertEqual(sum(len(l["b"]) for l in m),33)
        self.assertTrue(all(-127<=v<=127 for l in m for v in l["w"]))
        with self.assertRaises(ValueError): quantize([])
        with self.assertRaises(ValueError): qinput([float("nan"),0,0,0])
    def test_float_agreement(self):
        layers=fixture()
        m=quantize(layers)
        r=random.Random(55)
        errors=[abs(predict(m,f)-float_predict(layers,f))
                for f in ([r.random(),r.uniform(-.1,.1),r.uniform(-.1,.1),.3] for _ in range(200))]
        self.assertLess(max(errors),.035)
    def test_c_parity(self):
        cc=shutil.which(os.environ.get("CC","cc"))
        if not cc:
            self.skipTest("no C compiler")
        model=quantize(fixture())
        r=random.Random(33)
        vectors=[[0]*4,[32767]*4,[-32768]*4]+[[r.randint(-32768,32767) for _ in range(4)] for _ in range(200)]
        expected=[predict_q(model,v) for v in vectors]
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)
            save_header(model,p/"weights.h")
            cases=",\n".join("{"+",".join(map(str,v))+"}" for v in vectors)
            answers=",".join(map(str,expected))
            (p/"check.c").write_text('#include "weights.h"\n'
                +'static const int16_t inputs[][4]={'+cases+'};\n'
                +'static const uint16_t expected[]={'+answers+'};\n'
                +'int main(void){uint16_t y; xne_focusnet bad=XNE_MODEL; bad.shift[0]=16;'
                +'if(xne_predict(&bad,inputs[0],&y)!=-1 || xne_predict(0,inputs[0],&y)!=-1)return 2;'
                +'for(unsigned i=0;i<sizeof(expected)/sizeof(expected[0]);i++)'
                +'if(xne_predict(&XNE_MODEL,inputs[i],&y)||y!=expected[i])return 1;return 0;}\n')
            exe=p/("check.exe" if os.name=="nt" else "check")
            subprocess.run([cc,"-std=c99","-O2","-Wall","-Wextra","-Werror",
                            "-I",str(ROOT/"runtime"),str(p/"check.c"),
                            str(ROOT/"runtime/focusnet.c"),"-o",str(exe)],check=True)
            subprocess.run(shlex.split(os.environ.get("XNE_RUNNER",""))+[str(exe)],check=True)

    def test_motion_rounding_and_range(self):
        self.assertEqual(motion_q([200, 16, 16, 1605], 201), 201)
        self.assertEqual(motion_q([200, -16, -16, 1605], 199), 199)
        self.assertEqual(motion_q([200, 30, -30, 1919], 700), 200)
        self.assertEqual(motion_q([200, 31, 33, 1919], 950), 950)
        for x in ([-1,0,0,1], [4097,0,0,1], [0,4097,0,1], [1,0,0,-1]):
            with self.assertRaises(ValueError):
                motion_q(x, 100)

    def test_motion_native(self):
        cc = shutil.which(os.environ.get("CC", "cc"))
        if not cc:
            self.skipTest("no C compiler")
        model = quantize(fixture())
        rng = random.Random(740)
        cases = []
        for displacement in range(-80, 81):
            for horizon in (1605, 1919):
                pos = rng.randint(100, 3996)
                step = rng.randint(-100, 100)
                cases.append([pos, step, displacement-step, horizon])
        cases.extend([[4096,4096,-4096,1919], [0,-4096,0,1605]])
        expected = [motion_q(x, predict_q(model, x)) for x in cases]
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            save_header(model, folder / "weights.h")
            exe = folder / ("motion.exe" if os.name == "nt" else "motion")
            subprocess.run([cc, "-std=c99", "-O2", "-Wall", "-Wextra", "-Werror",
                            "-I", tmp, "-I", str(ROOT / "runtime"),
                            str(ROOT / "tests/motion.c"), str(ROOT / "runtime/focusnet.c"),
                            "-o", str(exe)], check=True)
            result = subprocess.run(shlex.split(os.environ.get("XNE_RUNNER", "")) + [str(exe)],
                                    input="".join(" ".join(map(str, x)) + "\n" for x in cases),
                                    check=True, text=True, capture_output=True)
        self.assertEqual(list(map(int, result.stdout.splitlines())), expected)

    def test_observation_deadlines(self):
        cc = shutil.which(os.environ.get("CC", "cc"))
        if not cc:
            self.skipTest("no C compiler")
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            save_header(quantize(fixture()), folder / "weights.h")
            exe = folder / ("observer.exe" if os.name == "nt" else "observer")
            subprocess.run([cc, "-std=c99", "-O2", "-Wall", "-Wextra", "-Werror",
                            "-I", tmp, "-I", str(ROOT / "runtime"),
                            str(ROOT / "tests/observer.c"), str(ROOT / "runtime/observer.c"),
                            str(ROOT / "runtime/focusnet.c"), "-o", str(exe)], check=True)
            subprocess.run(shlex.split(os.environ.get("XNE_RUNNER", "")) + [str(exe)], check=True)

    def test_virtual_scan_expiry(self):
        import csv
        import json
        from tools.observe_xh1_focus import checked_peak, contrast_peak
        cc = shutil.which(os.environ.get("CC", "cc"))
        if not cc:
            self.skipTest("no C compiler")
        evidence = ROOT / "evidence"
        scans = json.loads((evidence / "xh1-af-observer.json").read_text())
        with (evidence / "xh1-af-observer-timing.csv").open() as f:
            timing = list(csv.DictReader(f))
        self.assertEqual(len(timing), 20)
        cases, expected = [], []
        for periods in (8, 9, 10, 17):
            accepted = [0, 0]
            for row, sample in zip(timing, scans, strict=True):
                frame, read, decision, request = (int(row[k]) for k in
                                                   ("frame", "read", "decision", "request"))
                self.assertEqual((row["run"], request), (sample["run"], sample["tick"]))
                self.assertTrue(frame <= read < decision < request)
                age = periods * 800000
                raw = contrast_peak(sample["points"])
                checked = checked_peak(sample["points"], sample["later"])
                for i, proposal in enumerate((raw, checked)):
                    if proposal is None:
                        continue
                    # Map [0,2048] virtual positions to Q12. No hardware units.
                    q = proposal * 2
                    cases.append(f"{age} {frame} {read} {decision} {request} {q}")
                    eligible = request - frame < age
                    accepted[i] += eligible
                    expected.append(f"1 {q}" if eligible else "0 0")
            self.assertEqual(accepted, {8:[0, 0], 9:[7, 3], 10:[7, 3], 17:[8, 3]}[periods])
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / ("replay.exe" if os.name == "nt" else "replay")
            subprocess.run([cc, "-std=c99", "-O2", "-Wall", "-Wextra", "-Werror",
                            "-I", str(ROOT / "runtime"), str(ROOT / "tests/observer_replay.c"),
                            str(ROOT / "runtime/observer.c"), "-o", str(exe)], check=True)
            result = subprocess.run(shlex.split(os.environ.get("XNE_RUNNER", "")) + [str(exe)],
                                    input="\n".join(cases), text=True, capture_output=True, check=True)
        self.assertEqual(result.stdout.splitlines(), expected)
