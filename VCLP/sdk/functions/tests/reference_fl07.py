#!/usr/bin/env python3
"""Independent affine-table and discrete sensor-fault oracle. stdlib only."""
import math
import random
import struct
import subprocess
import sys
import json
from fractions import Fraction

def main():
    exe, profile = sys.argv[1:]
    rng = random.Random(42)
    q = (lambda x: struct.unpack('f', struct.pack('f', x))[0]) if profile == 'f32' else float
    requests, expected = [], []
    # The table is sampled from f(x,y)=3*x+2*y+6; verify against the affine
    # function directly, without reproducing search or interpolation logic.
    for _ in range(4096):
        x,y=q(rng.uniform(-10,10)),q(rng.uniform(-10,10))
        px,py=rng.randrange(3),rng.randrange(3)
        requests.append(f'L {x:.17g} {y:.17g} {px} {py}')
        outside_x=not -2<=x<=5; outside_y=not -4<=y<=2
        if (px==0 and outside_x) or (py==0 and outside_y):
            expected.append(('L',-3,0.0))
        else:
            if px==1: x=max(-2,min(5,x))
            if py==1: y=max(-4,min(2,y))
            val=float(3*Fraction(x)+2*Fraction(y)+6)
            expected.append(('L',0,val))
    # Each new observation uses the step's source timestamp. Missing samples
    # are not received; sequence advances once per actual received sample.
    # Oracle tracks real sample availability, a consecutive recovery streak,
    # and last accepted source observation; no implementation structs used.
    primary_seq=secondary_seq=0
    primary_recovery=0
    require_recovery=False
    active=None
    held=None
    time=0
    transitions=0
    prior_kind=0
    counts=[0]*5
    for k in range(16000):
        time+=rng.randint(1,5)
        pr,qr=rng.random()>.13,rng.random()>.16
        pq,qq=rng.choice([1,1,1,1,1,0,3,5,9,33,65,129]),rng.choice([1,1,1,1,0,3,5,9,33,65,129])
        # Include long total outages, primary-only failures and stable recovery.
        phase=k%250
        if phase<20: pr=qr=False
        elif phase<50: pr=False;qr=True;qq=1
        elif phase<70: pr=qr=True;pq=qq=1
        if pr: primary_seq+=1
        if qr: secondary_seq+=1
        pv,qv=q(rng.randrange(-1000,1001)/8),q(rng.randrange(-1000,1001)/8)
        if k%79==0: pv=float('nan')
        if k%97==0: qv=float('inf')
        requests.append(f'F {time} {primary_seq} {secondary_seq} {pq} {qq} {int(pr)} {int(qr)} {pv:.17g} {qv:.17g}')
        pg=pr and pq==1 and math.isfinite(pv)
        sg=qr and qq==1 and math.isfinite(qv)
        if pg: primary_recovery=min(2,primary_recovery+1)
        else:
            primary_recovery=0
            if active==1: require_recovery=True
        if pg and (not require_recovery or primary_recovery>=2):
            active=1; require_recovery=False
            held=(pv,time,1)
            row=('F',1,1,pv,time,1,primary_recovery)
        elif sg:
            active=2; require_recovery=True
            held=(qv,time,65)
            row=('F',2,1,qv,time,65,primary_recovery)
        elif held is not None and time-held[1]<=20:
            val,source_time,quality=held
            row=('F',3,1,val,source_time,quality|64|(2 if time-source_time>10 else 0),primary_recovery)
        else:
            row=('F',4,1,-99.0,0,65,primary_recovery)
        counts[row[1]]+=1
        transitions+=row[1]!=prior_kind
        prior_kind=row[1]
        expected.append(row)
    p=subprocess.run([exe,'probe_'+profile],input='\n'.join(requests)+'\n',text=True,capture_output=True,check=True)
    lines=p.stdout.splitlines()
    if len(lines)!=len(expected): raise AssertionError((len(lines),len(expected),p.stderr))
    max_error=0.0
    for i,(line,want) in enumerate(zip(lines,expected)):
        fields=line.split()
        if want[0]=='L':
            got=(fields[0],int(fields[1]),float(fields[2]));err=abs(got[2]-want[2])
            assert got[:2]==want[:2],(i,got,want)
            if got[1]==0:
                assert err<=(5e-6 if profile=='f32' else 1e-14)*max(1,abs(want[2])),(i,got,want)
                max_error=max(max_error,err)
        else:
            got=(fields[0],int(fields[1]),int(fields[2]),float(fields[3]),int(fields[4]),int(fields[5]),int(fields[6]))
            assert got==want,(i,got,want)
    assert all(counts[i]>0 for i in range(1,5))
    print(json.dumps({'profile':profile,'seed':42,'lookup_rows':4096,'fault_rows':16000,'transitions':transitions,'selection_counts':counts,'max_lookup_abs_error':max_error}))
if __name__=='__main__':main()
