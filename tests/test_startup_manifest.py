import copy
import hashlib
import unittest

from xne.startup_manifest import validate


class StartupManifestTests(unittest.TestCase):
    def setUp(self):
        self.update = bytes(range(32))
        self.manifest = {
            "schema": "xne.startup.evidence.v1", "body": "xh1", "firmware": "2.15",
            "source": "Synthetic test fixture, no camera facts",
            "update_sha256": hashlib.sha256(self.update).hexdigest(),
            "address_space": {"limit": 4096, "source": "Synthetic mapping"},
            "images": [self.image(0, 16, 0), self.image(16, 16, 32, "inverted_raw")],
            "entry": {"pc": 0, "instruction_set": "arm", "source": "Synthetic entry"},
            "handoff": {"image_index": 1, "source": "Synthetic handoff", "basis": "Fixture declaration only"},
        }

    def image(self, offset, size, address, encoding="stored_raw"):
        block = self.update[offset:offset + size]
        if encoding == "inverted_raw":
            block = bytes(byte ^ 255 for byte in block)
        return {"offset": offset, "size": size, "address": address,
                "encoding": encoding, "sha256": hashlib.sha256(block).hexdigest(),
                "source": "Synthetic fixture extent"}

    def refused(self, change, text):
        manifest = copy.deepcopy(self.manifest)
        change(manifest)
        with self.assertRaisesRegex(ValueError, text):
            validate(self.update, manifest)

    def test_explicit_raw_and_inverted_extents(self):
        receipt = validate(self.update, self.manifest)
        self.assertEqual(receipt["status"], "explicit_raw_extents_validated")
        self.assertFalse(receipt["executable_configuration"])
        self.assertEqual(receipt["update"]["size"], 32)
        self.assertTrue(receipt["remaining_prerequisites"])

    def test_identity_and_byte_mismatch(self):
        self.refused(lambda m: m.update(body="xt2"), "explicitly select")
        self.refused(lambda m: m.update(update_sha256="0" * 64), "update SHA-256")
        self.refused(lambda m: m["images"][0].update(sha256="0" * 64), "extent bytes")

    def test_missing_sources_and_handoff(self):
        self.refused(lambda m: m.pop("handoff"), "handoff requires")
        self.refused(lambda m: m["images"][0].pop("source"), "nonempty source")
        self.refused(lambda m: m["handoff"].update(basis=""), "loader-semantics basis")

    def test_overlap_and_extent_bounds(self):
        self.refused(lambda m: m["images"][1].update(address=8), "overlaps")
        self.refused(lambda m: m["images"][1].update(offset=32), "past update")
        self.refused(lambda m: m["images"][1].update(address=4096), "address extent")
        self.refused(lambda m: m["images"][0].update(size=True), "integer")

    def test_entry_alignment_and_image_membership(self):
        self.refused(lambda m: m["entry"].update(pc=16), "within a checked image")
        self.refused(lambda m: m["entry"].update(pc=2), "aligned")
        self.manifest["entry"].update(pc=2, instruction_set="thumb")
        validate(self.update, self.manifest)

    def test_unvalidated_decoder_refused(self):
        self.refused(lambda m: m["images"][0].update(encoding="method4"), "validated decoder")


if __name__ == "__main__":
    unittest.main()
