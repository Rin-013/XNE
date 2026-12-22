"""Optional native Mac integration check on hash-verified public X-H1 samples."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(sys.platform == "darwin" and os.environ.get("XNE_PUBLIC_RAF"),
                     "requires macOS Core Image, Swift and the public RAF pair")
class DevelopTests(unittest.TestCase):
    def check_highlights(self, tool, src, mapped, icc):
        import numpy as np
        from PIL import Image
        from xne.raw_burst import denoise, develop, _pixels, preview, snapshot

        output = tool.parent/(src.stem+"-highlights.tif")
        darker = tool.parent/(src.stem+"-darker.tif")
        develop(src, output, highlights=True, original=snapshot([src]))
        subprocess.run([tool, src, darker, "-2"], check=True)
        rolled, profile = _pixels(output)
        reference, _ = _pixels(darker)
        self.assertEqual(profile, icc)
        self.assertEqual(rolled.shape, mapped.shape)
        for highlights, saved in ((False, mapped), (True, rolled)):
            image, mask, count, total = preview(src, highlights=highlights, original=snapshot([src]))
            self.assertEqual((image.mode, image.size), ("RGB", (1500, 1000)))
            self.assertEqual(total, 24000000)
            full = saved[:, :, :3].max(axis=2) == 65535
            self.assertEqual(count, np.count_nonzero(full))
            np.testing.assert_array_equal(np.asarray(mask) > 0,
                                          full.reshape(1000, 4, 1500, 4).any(axis=(1, 3)))
        with Image.open(output) as im:
            self.assertFalse(set(im.tag_v2) & {270, 271, 272, 305, 306, 315, 700, 34665, 34853, 37500})

        # Sample the same locations in each render. Simply darkening white
        # patches can lower the clipped count without restoring any gradation.
        base, result, low = (im[::4, ::4, :3].max(axis=2) for im in (mapped, rolled, reference))
        clipped = base == 65535
        self.assertGreater(clipped.sum(), 10000)
        self.assertGreater(len(np.unique(result[clipped])), 256)
        self.assertGreater(np.corrcoef(result[clipped], low[clipped])[0, 1], .95)
        self.assertLess(np.count_nonzero(result == 65535), .01*clipped.sum())
        mid = base <= 48000
        delta = np.abs(result[mid].astype(np.int32) - base[mid])
        self.assertLess(np.percentile(delta, 99), 256)
        self.assertNotEqual(subprocess.run([tool, src, output, "0", "--highlights"],
                                           capture_output=True).returncode, 0)

        # Zero-motion control. A repeated input must not shift or soften
        # any detail. It cannot test denoising of independent exposures.
        duplicate = tool.parent/src.name
        shutil.copyfile(src, duplicate)
        merged = tool.parent/(src.stem+"-pair.tif")
        self.assertGreater(denoise([src, duplicate], merged, highlights=True), .95)
        pair, profile = _pixels(merged)
        self.assertEqual(profile, icc)
        self.assertTrue(np.array_equal(pair, rolled))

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
            for args in ((fake, dest), (fake, dest, "nan"), (fake, dest, "6"),
                         (fake, dest, "--highlights")):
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
                self.check_highlights(tool, src, mapped, icc)
                self.assertEqual(hashlib.sha256(src.read_bytes()).hexdigest(), sample["sha256"])
