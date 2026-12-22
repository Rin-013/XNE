"""Host reference for the C Q12/int8 FocusNet runtime. No device access."""
import math
from pathlib import Path

Q = 4096
DIMS = ((4,16),(16,16),(16,1))
LUT = (1, 2, 4, 6, 10, 17, 27, 45, 74, 120, 194, 311, 488, 747, 1102, 1546, 2048, 2550, 2994, 3349, 3608, 3785, 3902, 3976, 4022, 4051, 4069, 4079, 4086, 4090, 4092, 4094, 4095)

def round_away(x):
    if not math.isfinite(x):
        raise ValueError("non-finite parameter or input")
    return math.floor(x+.5) if x>=0 else -math.floor(-x+.5)

def sat16(x):
    return max(-32768,min(32767,x))

def qinput(features):
    if len(features)!=4:
        raise ValueError("expected four features")
    return [sat16(round_away(x*Q)) for x in features]

def quantize(layers):
    if len(layers)!=3:
        raise ValueError("expected three layers")
    result=[]
    for (weights,bias),(ni,no) in zip(layers,DIMS):
        if len(weights)!=no or len(bias)!=no or any(len(row)!=ni for row in weights):
            raise ValueError("unexpected shape")
        flat=[float(v) for row in weights for v in row]
        if not all(math.isfinite(v) for v in flat):
            raise ValueError("non-finite weight")
        largest=max(map(abs,flat))
        if largest>127:
            raise ValueError("weight outside supported range")
        shift=15
        while shift and largest*(1<<shift)>127:
            shift-=1
        w=[round_away(v*(1<<shift)) for v in flat]
        b=[round_away(float(v)*Q) for v in bias]
        if any(not -2147483648<=v<=2147483647 for v in b):
            raise ValueError("bias outside supported range")
        result.append(dict(w=w,b=b,shift=shift))
    return result

def dense(x, layer, no, relu):
    ni=len(x)
    s=layer["shift"]
    result=[]
    for i in range(no):
        a=(layer["b"][i]<<s)+sum(x[j]*layer["w"][i*ni+j] for j in range(ni))
        v=((abs(a)+(1<<(s-1)))>>s) if s else abs(a)
        if a<0: v=-v
        result.append(sat16(max(0,v) if relu else v))
    return result

def predict_q(model,x):
    a=dense(x,model[0],16,True)
    b=dense(a,model[1],16,True)
    z=dense(b,model[2],1,False)[0]
    i,f=divmod(z+32768,2048)
    return (LUT[i]*(2048-f)+LUT[i+1]*f+1024)//2048

def predict(model,features):
    return predict_q(model,qinput(features))/Q

def motion_q(x, raw):
    """Scale a Q12 forecast's offset with the absolute two-period change."""
    position, current, previous, horizon = x
    if (not 0 <= position <= Q or not 0 <= raw <= Q or not 0 <= horizon <= 32767
            or abs(current) > Q or abs(previous) > Q):
        raise ValueError("invalid motion input")
    weight = min(64, abs(current + previous))
    return position + round_away((raw - position) * weight / 64)

def float_predict(layers,features):
    x=list(features)
    for i,(weights,bias) in enumerate(layers):
        x=[sum(a*b for a,b in zip(row,x))+v for row,v in zip(weights,bias)]
        if i<2: x=[max(0,v) for v in x]
    z=max(-60,min(60,x[0]))
    return 1/(1+math.exp(-z))

def header(model):
    def arr(values):
        return "{"+", ".join(map(str,values))+"}"
    lines=["/* Generated locally. Do not commit unlicensed weights. */",
           '#include "focusnet.h"',
           "static const xne_focusnet XNE_MODEL = {"]
    for i,l in enumerate(model): lines.append(f"    .w{i} = {arr(l['w'])},")
    for i,l in enumerate(model): lines.append(f"    .b{i} = {arr(l['b'])},")
    lines.append("    .shift = "+arr([l["shift"] for l in model]))
    return "\n".join(lines+["};",""])

def save_header(model,path):
    p=Path(path)
    p.parent.mkdir(parents=True,exist_ok=True)
    p.write_text(header(model),encoding="utf-8")
