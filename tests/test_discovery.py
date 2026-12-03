import hashlib
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from collections import Counter
from xne.usb_inventory import compare,load
from xne.firmware_inventory import inspect,entropy
from xne.trace_summary import summarize,FIELDS

class DiscoveryTests(unittest.TestCase):
    def test_inventory(self):
        key=("04CB","1234","")
        with TemporaryDirectory() as d:
            p=Path(d)/"before.json"
            p.write_text(json.dumps({"schema":"xne.usb.inventory.v1","stage":"before",
                "devices":[{"vid":"04cb","pid":"1234","interface":None,"count":1}]}))
            self.assertEqual(load(p,"before"),Counter({key:1}))
            with self.assertRaises(ValueError):
                load(p,"after")
            r=compare(load(p,"before"),Counter({key:2,("04CB","1234","01"):1}))
            self.assertEqual(sum(v["count"] for v in r["added"]),2)
            self.assertEqual(r["removed"],[])
    def test_firmware(self):
        payload=bytes(256)+bytes(range(256))+bytes([255])*15
        with TemporaryDirectory() as d:
            p=Path(d)/"synthetic.bin"
            p.write_bytes(payload)
            r=inspect(p,256)
            self.assertEqual(r["sha256"],hashlib.sha256(payload).hexdigest())
            self.assertEqual(r["size"],527)
            self.assertTrue(r["chunks"][0]["all_zero"])
            self.assertEqual(r["chunks"][1]["entropy_bits_per_byte"],8.0)
            self.assertTrue(r["chunks"][2]["all_ff"])
            self.assertEqual(entropy(b""),0)
            with self.assertRaises(ValueError):
                inspect(p,0)
    def test_trace(self):
        text=",".join(FIELDS)+"\n100.1,64,1,3,0x81,3\n100.4,128,1,3,0x81,3\n101,999,1,4,0x81,3\n"
        r=summarize(io.StringIO(text),1,3)
        self.assertAlmostEqual(r["duration_s"],.3)
        self.assertEqual(r["endpoints"][0]["frames"],2)
        self.assertEqual(r["endpoints"][0]["captured_frame_bytes"],192)
        self.assertIsNone(summarize(io.StringIO(text),2,3)["duration_s"])
    def test_trace_rejects_payload_column(self):
        with self.assertRaises(ValueError):
            summarize(io.StringIO(",".join(FIELDS)+",usb.capdata\n"),1,3)
