import hashlib
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from xne.emulator_probe import UPSTREAM_REVISION, inspect_catalog, probe


class EmulatorProbeTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.write("catalog/bodies/xh1/body.json", {"id": "xh1", "soc_id": "xpp"})

    def write(self, path, value):
        path = self.root / path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value))

    def identity(self):
        return {"id": "xh1-215", "body_id": "xh1", "version": "2.15"}

    def test_pinned_catalog_gap_is_before_startup(self):
        result = inspect_catalog(self.root)
        self.assertEqual(result["gaps"][0], "firmware_identity")
        self.assertIn("application_startup", result["gaps"])
        self.assertFalse(result["execution_verified"])

    def test_optional_run_is_not_a_gap_or_boot_proof(self):
        self.write("configurations/emulator/xh1-215/run.json", {})
        result = inspect_catalog(self.root)
        self.assertTrue(result["records"]["run_configuration"])
        self.assertNotIn("run_configuration", result["gaps"])
        self.assertFalse(result["execution_verified"])

    def test_rejects_sibling_identity(self):
        self.write("catalog/firmware/xh1/2.15/firmware.json", {"id": "xt2-441"})
        with self.assertRaisesRegex(ValueError, "does not identify X-H1"):
            inspect_catalog(self.root)

    def test_firmware_extent_does_not_require_physical_ram_claim(self):
        record = self.identity()
        record["dram_address_space"] = {"limit_bytes": 4096, "basis": "synthetic fixture"}
        self.write("catalog/firmware/xh1/2.15/firmware.json", record)
        self.assertNotIn("declared_memory_extent", inspect_catalog(self.root)["gaps"])

    def test_empty_identity_and_null_hardware_are_rejected(self):
        self.write("catalog/firmware/xh1/2.15/firmware.json", {})
        with self.assertRaisesRegex(ValueError, "does not identify X-H1"):
            inspect_catalog(self.root)
        self.write("catalog/firmware/xh1/2.15/firmware.json", self.identity())
        self.write("catalog/bodies/xh1/body.json", {
            "id": "xh1", "soc_id": "xpp", "hardware": None,
        })
        with self.assertRaisesRegex(ValueError, "hardware record must be an object"):
            inspect_catalog(self.root)

    def test_rejects_mismatched_local_update(self):
        record = self.identity()
        record["update"] = {"size": 3, "sha256": "0" * 64}
        self.write("catalog/firmware/xh1/2.15/firmware.json", record)
        update = self.root / "synthetic.bin"
        update.write_bytes(b"abc")
        with self.assertRaisesRegex(ValueError, "does not match the catalog"):
            inspect_catalog(self.root, update)
        record["update"]["sha256"] = hashlib.sha256(b"abc").hexdigest()
        self.write("catalog/firmware/xh1/2.15/firmware.json", record)
        self.assertEqual(inspect_catalog(self.root, update)["local_update"], record["update"])

    @patch("xne.emulator_probe.subprocess.run")
    def test_requires_pinned_revision(self, run):
        run.return_value = subprocess.CompletedProcess([], 0, "0" * 40 + "\n", "")
        with self.assertRaisesRegex(ValueError, "is not the pinned"):
            probe(self.root)

    @patch("xne.emulator_probe.subprocess.run")
    def test_marks_modified_checkout(self, run):
        run.side_effect = [
            subprocess.CompletedProcess([], 0, UPSTREAM_REVISION + "\n", ""),
            subprocess.CompletedProcess([], 0, " M catalog/bodies/xh1/body.json\n", ""),
        ]
        result = probe(self.root)
        self.assertFalse(result["upstream"]["working_tree_clean"])


if __name__ == "__main__":
    unittest.main()
