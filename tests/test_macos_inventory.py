from pathlib import Path
import plistlib
import subprocess
import sys
import tempfile
import unittest

from xne.macos_inventory import inventory
from xne.usb_inventory import compare, load


class MacInventoryTests(unittest.TestCase):
    def test_private_fields_and_children_excluded(self):
        device = dict(idVendor=10, idProduct=255, serial="private")
        hub = dict(idVendor=1, idProduct=3, IORegistryEntryChildren=[device])
        with tempfile.TemporaryDirectory() as folder:
            def capture(stage, roots):
                return subprocess.run(
                    [sys.executable, "-m", "xne.macos_inventory", stage, folder],
                    input=plistlib.dumps(roots), capture_output=True,
                )

            capture("before", [hub, device]).check_returncode()
            capture("after", [hub, device, device]).check_returncode()
            self.assertNotEqual(capture("after", [hub]).returncode, 0)
            before = load(Path(folder, "before.json"), "before")
            after = load(Path(folder, "after.json"), "after")
            self.assertEqual(before[("000A", "00FF", "")], 1)
            self.assertEqual(compare(before, after)["added"], [
                dict(vid="000A", pid="00FF", interface=None, count=1)
            ])
            self.assertNotIn("private", Path(folder, "after.json").read_text())

    def test_reject_incomplete_or_invalid_snapshots(self):
        for roots in ([], [{}], [dict(idVendor=True, idProduct=0)],
                      [dict(idVendor=0, idProduct=65536)]):
            with self.assertRaises(ValueError):
                inventory(roots, "before")
