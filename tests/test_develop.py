"""Optional native Mac integration check on hash-verified public X-H1 samples."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(sys.platform == "darwin" and os.environ.get("XNE_PUBLIC_RAF"),
                     "requires macOS Core Image, Swift and the public RAF pair")
class DevelopTests(unittest.TestCase):
    def test_precision_profile_privacy_and_no_overwrite(self):
        import numpy as np
        from PIL import Image, ImageCms
        from io import BytesIO
        from xne.raw_burst import _pixels

        with TemporaryDirectory() as tmp:
            tool = Path(tmp)/"develop"
            subprocess.run(["swiftc", "-module-cache-path", str(Path(tmp)/"cache"),
                            "-O", str(ROOT/"tools/develop.swift"), "-o", str(tool)], check=True)
            samples = json.loads((ROOT/"evidence/hardware.json").read_text())["public_raf_previews"]["samples"]
            dest = Path(tmp)/"developed.tif"
            fake = Path(tmp)/"bad.RAF"
            fake.write_bytes(b"invalid header")
            for args in ((fake, dest), (fake, dest, "nan"), (fake, dest, "6")):
                self.assertNotEqual(subprocess.run([tool, *args], capture_output=True).returncode, 0)
                self.assertFalse(dest.exists())
            for sample in samples:
                name = sample["source"].split("getfile.php/")[1].split("/")[0]
                src = Path(os.environ["XNE_PUBLIC_RAF"])/(name+".RAF")
                self.assertEqual(hashlib.sha256(src.read_bytes()).hexdigest(), sample["sha256"])
                output = Path(tmp)/(name+".tif")
                subprocess.run([tool, src, output], check=True)
                mapped, icc = _pixels(output)
                with Image.open(output) as im, output.open("rb") as stream:
                    self.assertEqual(icc, im.info["icc_profile"])
                    self.assertEqual(im.size, (6000, 4000))
                    tags = im.tag_v2
                    self.assertEqual(tags[258], (16,)*4)
                    self.assertEqual((tags[259], tags[262], tags[284]), (1, 2, 1))
                    self.assertFalse(set(tags) & {270, 271, 272, 305, 306, 315, 700, 34665, 34853, 37500})
                    profile = ImageCms.ImageCmsProfile(BytesIO(im.info["icc_profile"]))
                    self.assertIn("Display P3", ImageCms.getProfileName(profile))
                    # Pillow's RGB view can quantize to 8 bits. Inspect 16-bit strips directly.
                    dtype = ">u2" if stream.read(2) == b"MM" else "<u2"
                    levels = [set() for _ in range(3)]
                    for offset, length in zip(tags[273][::50], tags[279][::50], strict=True):
                        stream.seek(offset)
                        pixels = np.frombuffer(stream.read(length), dtype=dtype).reshape(-1, 4)
                        start = (offset-8)//8
                        np.testing.assert_array_equal(mapped.reshape(-1, 4)[start:start+len(pixels)], pixels)
                        self.assertTrue(np.all(pixels[:, 3] == 65535))
                        for values, channel in zip(levels, pixels.T[:3], strict=True):
                            values.update(channel.tolist())
                    self.assertGreater(min(map(len, levels)), 256)
                before = output.stat().st_mtime_ns
                self.assertNotEqual(subprocess.run([tool, src, output], capture_output=True).returncode, 0)
                self.assertEqual(output.stat().st_mtime_ns, before)
                self.assertEqual(hashlib.sha256(src.read_bytes()).hexdigest(), sample["sha256"])
