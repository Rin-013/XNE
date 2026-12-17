import os,random,shlex,shutil,subprocess,tempfile,unittest
from pathlib import Path
from xne.fixed import *

ROOT=Path(__file__).resolve().parents[1]

def fixture():
    r=random.Random(123)
    return [([[r.uniform(-.7,.7) for _ in range(ni)] for _ in range(no)],
             [r.uniform(-.2,.2) for _ in range(no)]) for ni,no in DIMS]

class FixedTests(unittest.TestCase):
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
