"""Offline file fingerprinting. No decoding, device access or firmware modification."""
import argparse
from collections import Counter
import hashlib
import json
import math
from pathlib import Path

def entropy(block):
    if not block:
        return 0.0
    return -sum((v/len(block))*math.log2(v/len(block)) for v in Counter(block).values())

def inspect(path, window=65536):
    if not 256 <= window <= 1048576:
        raise ValueError("window must be between 256 and 1048576 bytes")
    digest=hashlib.sha256()
    chunks=[]
    offset=0
    with Path(path).open("rb") as stream:
        while block := stream.read(window):
            digest.update(block)
            chunks.append({"offset":offset,"length":len(block),
                           "entropy_bits_per_byte":round(entropy(block),5),
                           "all_zero":not any(block),
                           "all_ff":block.count(255)==len(block)})
            offset += len(block)
    return {"schema":"xne.firmware.inventory.v1","size":offset,
            "sha256":digest.hexdigest(),"window":window,"chunks":chunks,
            "caution":"Entropy is descriptive, not evidence of encryption, compression, ISA or memory addresses."}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("file")
    p.add_argument("--window",type=int,default=65536)
    a=p.parse_args()
    print(json.dumps(inspect(a.file,a.window),indent=2))
if __name__=="__main__":
    main()
