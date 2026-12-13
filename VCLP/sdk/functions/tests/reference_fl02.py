#!/usr/bin/env python3
"""Independent batch oracle: exact rational moments, fsum/hypot windows."""
from fractions import Fraction
from decimal import Decimal, localcontext
import math
import random
import struct
import subprocess
import sys

SEED = 42

def quant(x, profile):
    return struct.unpack('!f', struct.pack('!f', x))[0] if profile == 'f32' else float(x)

def probe(exe, args, data):
    p = subprocess.run([exe, *args], input=''.join(f'{x:.17g}\n' for x in data), text=True, capture_output=True, check=True)
    rows = [list(map(float, s.split(','))) for s in p.stdout.splitlines()]
    assert len(rows) == len(data), (args, len(rows), len(data))
    return rows

def close(got, expected, abs_tol, context):
    if not math.isfinite(got) or abs(got-expected) > abs_tol:
        raise AssertionError((context, got, expected, abs_tol))

def sqrt_fraction(q):
    with localcontext() as ctx:
        ctx.prec=80
        return float((Decimal(q.numerator)/Decimal(q.denominator)).sqrt())

def running(exe, profile, data):
    rows = probe(exe, ['running', profile], data)
    # Exact rational sums of quantized binary inputs; independent of Welford.
    acc = Fraction(0); sq = Fraction(0); lo = math.inf; hi = -math.inf
    for i, (x, row) in enumerate(zip(data, rows), 1):
        q = Fraction(x); acc += q; sq += q*q; lo = min(lo,x); hi = max(hi,x)
        mean = acc/i; m2 = sq-acc*acc/i
        variance = float(m2/i); sample = float(m2/(i-1)) if i>1 else 0.0
        expected = [float(mean), variance, sqrt_fraction(m2/i), sample, sqrt_fraction(m2/(i-1)) if i>1 else 0.0, sqrt_fraction(sq/i)]
        assert row[0] == i and row[7:9] == [lo,hi] and row[9] == (i>1), (profile, i, row)
        magnitude = max(abs(lo),abs(hi))
        for j,(got,want) in enumerate(zip(row[1:7],expected)):
            # Mean tolerates rounding at a large DC offset. Variance uses its
            # own scale, never offset magnitude (would hide cancellation).
            scale = magnitude if j == 0 else abs(want)
            tol = max(4*math.ulp(want), 3e-15*scale) if j==0 else max(4*math.ulp(want), 3e-12*abs(want))
            close(got,want,tol,('running',profile,i,j))
    return len(rows)

def windows(exe, profile, data, cap, bound):
    rows = probe(exe,['window',profile,str(cap),str(bound)],data)
    for i,row in enumerate(rows):
        w = data[max(0,i-cap+1):i+1]; n = len(w)
        mean = math.fsum(x/n for x in w)
        scale = max(map(abs,w))
        rms = scale*math.sqrt(math.fsum((x/scale)**2 for x in w)/n) if scale else 0.0
        assert row[0] == n and row[3:] == [min(w),max(w)], (profile,cap,i,row)
        # Absolute bound tied to the CURRENT window, not configured max_abs.
        close(row[1],mean,max(8*math.ulp(mean),3e-12*scale),('moving_mean',profile,cap,i))
        close(row[2],rms,max(8*math.ulp(rms),3e-12*rms),('moving_rms',profile,cap,i))
    return len(rows)

def main():
    exe=sys.argv[1]; profile=sys.argv[2]; rng=random.Random(SEED)
    q=lambda x:quant(x,profile)
    offset=1e7 if profile=='f32' else 1e15
    step=1 if profile=='f32' else .125
    normal=[q(rng.uniform(-1024,1024)) for _ in range(731)]
    dc=[q(offset+step*rng.randint(-8,8)) for _ in range(731)]
    alternating=[q((-1)**i*(1+i%9/16)) for i in range(257)]
    constant=[q(13.25)]*129
    series=[normal,dc,alternating,constant]
    if profile=='f64':
        series += [[(-1)**i*8e153 for i in range(129)], [(-1)**i*1e-200 for i in range(129)]]
    count=sum(running(exe,profile,x) for x in series)
    total=0
    for cap in (1,3,17,257):
        total+=windows(exe,profile,normal,cap,2048)
        total+=windows(exe,profile,dc,cap,offset*2)
    tiny=1e-35 if profile=='f32' else 1e-145
    # Different exponent bins, repeated dominant-value expiration before wrap.
    impulse=[q(1 if i%29==0 else (-1)**i*tiny*(1+i%5)) for i in range(431)]
    for cap in (3,17,31): total+=windows(exe,profile,impulse,cap,1)
    if profile=='f64':
        low=[math.ldexp(1.0,-511) if i%263==0 else 0.0 for i in range(601)]
        total+=windows(exe,profile,low,257,1)
    print(f'{profile}: {count} exact batch running rows, {total} independent window rows; seed {SEED}')

if __name__=='__main__': main()
