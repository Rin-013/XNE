"""A replay-only guest fallback. Test all decisions without a camera or firmware."""
import csv
import json
import os
from pathlib import Path
import select
import shlex
import shutil
import signal
import subprocess
import tempfile
import time
import unittest

from tools.observe_xh1_focus import checked_peak
from tools.xh1_preview_worker import PreviewWorker
from tools.xh1_travel import PROFILES, plan

ROOT = Path(__file__).resolve().parents[1]
FRAME = 800000
NONE, GUEST, PROPOSAL = range(3)


def replay_events(fault, *, worker=None, stage=False, offset=0):
    """Use a fresh owner for each archived run. Never pass target truth to C."""
    data = ROOT / "evidence"
    scans = json.loads((data / "xh1-af-observer.json").read_text())
    with (data / "xh1-af-observer-timing.csv").open() as source:
        timing = list(csv.DictReader(source))
    previous = None
    events, cases = [], []
    for token, (scan, row) in enumerate(zip(scans, timing, strict=True), offset+1):
        run = scan["run"]
        capture, read, decision, request = (int(row[k]) for k in ("frame", "read", "decision", "request"))
        if (run, request) != (row["run"], scan["tick"]) or not capture <= read < decision < request:
            raise ValueError("Unpaired scan and timing row")
        if run != previous:
            # Deliberately permissive simulated age to exercise positive cases.
            age = (8 if fault == "expired" else 9)*FRAME
            events.append(("I", age, 3072, FRAME, 512))
            previous = run
        if worker is not None:
            sent = worker.submit(token, scan["points"], scan["later"])
            if stage:
                # Set up a ready-before-decision control outside simulated time.
                if not sent or not select.select([worker.channel], [], [], 5)[0]:
                    raise RuntimeError("Missing control reply")
            value = worker.sample(token)
            fit = None if value is None else value//2
        else:
            fit = checked_peak(scan["points"], scan["later"])
        confidence = 3071 if fault == "uncertain" else 4096
        if worker is None and fit is None:
            confidence = 0
        estimate = 0 if fit is None else 2*fit
        if fault != "lost":
            events.append(("O", read, token, capture, confidence))
        if fault not in ("lost", "stalled", "late") and (worker is None or fit is not None):
            finish = request if fault == "tie" else decision
            events.append(("F", finish, token, int(fault == "failed"), estimate))
        if fault == "abort":
            events.append(("A", 0, 0, 0, 0))
        events.append(("R", request + int(fault == "overload"), token, request, 2*scan["guest"]))
        if fault == "late":
            events.append(("F", request+1, token, 0, estimate))
        cases.append((scan, fit))
    return events, cases


class SelectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cc = shutil.which(os.environ.get("CC", "cc"))
        if not cc:
            raise unittest.SkipTest("no C compiler")
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        exe = Path(tmp.name) / ("selection.exe" if os.name == "nt" else "selection")
        subprocess.run([cc, "-std=c99", "-O2", "-Wall", "-Wextra", "-Werror",
                        "-I", str(ROOT/"runtime"), str(ROOT/"tests/selection.c"),
                        str(ROOT/"runtime/selection.c"), str(ROOT/"runtime/observer.c"),
                        "-o", str(exe)], check=True)
        cls.command = shlex.split(os.environ.get("XNE_RUNNER", "")) + [str(exe)]

    def replay(self, events):
        result = subprocess.run(self.command, check=True, text=True, capture_output=True,
                                input="".join(" ".join(map(str, e))+"\n" for e in events), timeout=15)
        return [tuple(map(int, line.split())) for line in result.stdout.splitlines()]

    def test_archived_guest_fallback(self):
        for fault in ("normal", "lost", "uncertain", "stalled", "expired", "failed", "tie", "late", "overload", "abort"):
            with self.subTest(fault=fault):
                events, cases = replay_events(fault)
                choices = self.replay(events)
                self.assertEqual(len(choices), 20)
                selected = []
                for (scan, fit), (source, value) in zip(cases, choices, strict=True):
                    guest = scan["guest"]
                    if fault == "normal" and fit is not None and abs(fit-guest) <= 256:
                        self.assertEqual((source, value), (PROPOSAL, 2*fit))
                        selected.append(scan["run"])
                    else:
                        self.assertEqual((source, value), (GUEST, 2*guest))
                        self.assertEqual(plan(value/2, value/2, PROFILES["pause"], 0),
                                         plan(guest, guest, PROFILES["pause"], 0))
                self.assertEqual(selected, ["move_1", "occluded_1"] if fault == "normal" else [])

    def test_unseen_reversal_can_defeat_a_fresh_proposal(self):
        events, cases = replay_events("normal")
        picks = self.replay(events)
        # Same readings and request. A retreat during the blind interval changes
        # only the independent scorer, never the input available to the owner.
        i, = [i for i, (row, fit) in enumerate(cases) if row["run"] == "move_1" and fit]
        row, _ = cases[i]
        self.assertEqual(picks[i], (PROPOSAL, 2868))
        guest, selected = row["guest"], picks[i][1]//2
        self.assertLess(abs(selected-row["target"]), abs(guest-row["target"]))
        self.assertGreater(abs(selected-1024), abs(guest-1024))

    @unittest.skipUnless(os.name == "posix", "POSIX worker isolation")
    def test_stopped_process_does_not_block_guest_and_old_answer_expires(self):
        worker = PreviewWorker()
        self.addCleanup(worker.close)
        control, scans = replay_events("normal")
        ready, observed = replay_events("normal", worker=worker, stage=True)
        self.assertEqual(observed, scans)
        expected = self.replay(control)
        self.assertEqual(self.replay(ready), expected)
        baseline = [(GUEST, 2*scan["guest"]) for scan, _ in scans]
        self.assertNotEqual(expected, baseline)

        child = worker.process
        child.send_signal(signal.SIGSTOP)
        try:
            end = time.monotonic()+5
            while time.monotonic() < end:
                pid, status = os.waitpid(child.pid, os.WUNTRACED | os.WNOHANG)
                if pid and os.WIFSTOPPED(status):
                    break
                time.sleep(.001)
            else:
                self.fail("Worker did not stop")
            # Queue a genuinely useful estimate, then miss the whole replay.
            scan = scans[3][0]
            self.assertTrue(worker.submit(21, scan["points"], scan["later"]))
            self.assertIsNone(worker.sample(21))
            stalled, _ = replay_events("normal", worker=worker, offset=21)
            self.assertEqual(self.replay(stalled), baseline)
            self.assertEqual(worker.pending, 21)
        finally:
            child.send_signal(signal.SIGCONT)
        self.assertTrue(select.select([worker.channel], [], [], 5)[0])
        self.assertIsNone(worker.sample(21))  # the reply arrived after closure
        self.assertFalse(worker.submit(21, scan["points"], scan["later"]))
        recovered, _ = replay_events("normal", worker=worker, stage=True, offset=41)
        self.assertEqual(self.replay(recovered), expected)
        aborted, _ = replay_events("abort", worker=worker, stage=True, offset=61)
        self.assertEqual(self.replay(aborted), baseline)
        child.terminate()
        child.wait(timeout=5)
        exited, _ = replay_events("normal", worker=worker, offset=81)
        self.assertEqual(self.replay(exited), baseline)

    @unittest.skipUnless(os.name == "posix", "POSIX worker isolation")
    def test_worker_accepts_only_one_sample_and_preserves_newer_work(self):
        worker = PreviewWorker()
        self.addCleanup(worker.close)
        _, cases = replay_events("normal")
        scan, fit = cases[3]
        self.assertIsNotNone(fit)
        self.assertFalse(worker.submit(0, [], []))
        self.assertFalse(worker.submit(1, scan["points"]*100, []))
        self.assertTrue(worker.submit(2, scan["points"], scan["later"]))
        self.assertTrue(select.select([worker.channel], [], [], 5)[0])
        self.assertIsNone(worker.sample(1))
        self.assertEqual(worker.sample(2), 2*fit)
        self.assertIsNone(worker.sample(2))

    def test_failure_recovery_and_abort(self):
        self.assertEqual(self.replay([
            ("I", 10, 1, 1, 4096),
            ("O", 1, 1, 1, 1), ("F", 2, 1, 1, 80), ("R", 3, 1, 3, 50),
            ("O", 4, 2, 4, 1), ("F", 5, 2, 0, 80),
            ("R", 6, 2, 7, 51), ("R", 7, 2, 7, 52),  # early call then deadline
            ("O", 8, 3, 8, 1), ("F", 9, 3, 0, 81), ("R", 18, 3, 18, 53),
            ("O", 19, 4, 19, 1), ("F", 20, 4, 0, 82), ("R", 21, 4, 21, 54),
            ("O", 22, 5, 22, 1), ("F", 23, 5, 0, 83), ("A", 0, 0, 0, 0),
            ("R", 24, 5, 24, 55),
            ("O", 25, 6, 25, 1), ("F", 26, 6, 0, 84), ("R", 27, 6, 27, 56),
        ]), [(GUEST, 50), (NONE, 0), (PROPOSAL, 80), (GUEST, 53),
             (PROPOSAL, 82), (GUEST, 55), (GUEST, 56)])

    def test_no_reuse_across_requests(self):
        self.assertEqual(self.replay([
            ("I", 100, 1, 1, 4096),
            ("O", 1, 1, 1, 4096), ("R", 2, 1, 2, 10),  # worker stalled
            ("F", 3, 1, 0, 42), ("R", 4, 1, 4, 11),  # late answer, same request
            ("R", 5, 2, 5, 12),  # no new frame, old result still fresh
            ("O", 6, 4, 6, 4096), ("F", 7, 4, 0, 0),
            ("R", 8, 3, 8, 13), ("R", 9, 4, 9, 14),  # early future result stays usable
            ("R", 10, 4, 10, 15), ("R", 11, 3, 11, 16),
            ("O", 12, 5, 12, 4096), ("O", 13, 6, 13, 0),
            ("F", 14, 5, 0, 99), ("R", 15, 5, 15, 17), ("R", 16, 6, 16, 18),
            ("O", 17, 7, 17, 4096), ("F", 18, 7, 0, 4096), ("R", 19, 7, 19, 19),
        ]), [(GUEST, 10), (NONE, 0), (GUEST, 12), (GUEST, 13), (PROPOSAL, 0),
             (NONE, 0), (NONE, 0), (GUEST, 17), (GUEST, 18), (PROPOSAL, 4096)])

    def test_limits_and_clock_reversal(self):
        events = [("I", 10, 1, 5, 10)]
        for token, (tick, guest, fit) in enumerate([
                (2, 15, 26), (4, 20, 10), (8, 10, 20), (9, 10, 20),
                (14, 4097, 4096), (16, 0, 4097), (18, 0, 0),
                (20, 0, 1), (19, 1, 0), (30, 1, 0)], 1):
            events.extend([("O", tick-1, token, tick-1, 1), ("F", tick-1, token, 0, fit),
                           ("R", tick, token, tick, guest)])
        self.assertEqual(self.replay(events), [
            (GUEST, 15), (PROPOSAL, 10), (GUEST, 10), (PROPOSAL, 20),
            (NONE, 0), (GUEST, 0), (GUEST, 0), (PROPOSAL, 1), (GUEST, 1), (GUEST, 1)])
        for interval, delta in [(0, 1), (1, 0), (1, 4097)]:
            self.assertEqual(self.replay([("I", 10, 1, interval, delta),
                ("O", 0, 1, 0, 1), ("F", 1, 1, 0, 10), ("R", 2, 1, 2, 11)]), [(GUEST, 11)])
