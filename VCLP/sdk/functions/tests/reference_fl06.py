#!/usr/bin/env python3
"""Independent engineering oracle. Standard-library only, seed 42.
Binary32 arguments are quantized before constructing references. Integral
areas use exact rational arithmetic; pose uses integrated complex exponentials.
"""
import cmath
from fractions import Fraction
import json
import math
import random
import struct
import subprocess
import sys

EXE, PROFILE = sys.argv[1:]
assert PROFILE in ('f32', 'f64')
SEED = 42
rng = random.Random(SEED)
rows, expected = [], []

def q(x):
    return struct.unpack('=f', struct.pack('=f', x))[0] if PROFILE == 'f32' else float(x)

def add(op, args, oracle, *, wide=False, status=0):
    a = [q(x) for x in args]
    result = oracle(*a)
    if isinstance(result, (float, int, Fraction)):
        result = [result]
    rows.append(' '.join(map(str, [op] + a + [0]*(8-len(a)))))
    expected.append((op, status, [float(x) if wide else q(float(x)) for x in result], wide))

def sign():
    return rng.choice((-1, 1))

def unif(lo, hi):
    return rng.uniform(lo, hi)

for i in range(256):
    vx = sign()*unif(1, 100)
    wv = vx*unif(-.2, 1.8)
    add(0, [vx,wv,.5], lambda v,w,m: (w-v)/v)
    add(1, [vx,unif(-8,8),.5], lambda v,y,m: -math.atan(y/abs(v)))
    add(2, [sign()*unif(1,500),unif(.15,.5)], lambda w,r: w*r)
    add(3, [vx,unif(.15,.5)], lambda v,r: v/r)
    add(4, [vx, vx/unif(.15,.5),1], lambda v,w,m: v/w)
    def rotate(x,y,a,inv):
        c=complex(x,y)*cmath.exp(complex(0,-a if inv else a))
        return c.real,c.imag
    add(5,[vx,unif(-10,10),unif(-4,4),i%2],rotate)
    add(6,[vx,unif(-10,10),unif(-3,3),unif(-2,2),unif(-1,1),unif(-.7,.7)],
        lambda x,y,w,wx,wy,a:rotate(x-w*wy,y+w*wx,a,1))
    def yaw(v,l,a):
        return v*math.sin(a)/(l*math.cos(a))
    add(7,[vx,unif(1,4),unif(-.7,.7)],yaw)
    def pose(x,y,a,v,l,d,t):
        omega=yaw(v,l,d)
        z=complex(x,y)+v*t*cmath.exp(1j*a) if omega==0 else complex(x,y)+v*(cmath.exp(1j*(a+omega*t))-cmath.exp(1j*a))/(1j*omega)
        return z.real,z.imag,a+omega*t
    add(8,[unif(-100,100),unif(-100,100),unif(-3,3),vx,unif(1,4),0 if i%16==0 else unif(-.7,.7),unif(.001,.1)],pose)
    p=sign()*unif(1,150000); em=unif(.5,1); er=unif(.5,1)
    add(9,[sign()*unif(1,500),sign()*unif(1,1000)],lambda t,w:t*w)
    add(10,[p,em,er],lambda p,m,r: p*m if p>=0 else p/r)
    add(11,[p,em,er],lambda p,m,r: p/m if p>=0 else p*r)
    omega=sign()*unif(1,1000); flow=i%2; torque=math.copysign(unif(1,500),omega)*(-1 if flow else 1)
    add(12,[omega,torque,sign()*unif(1,15),em,er,flow],lambda w,t,g,m,r,f:(w/g,t*g*(1/r if f else m)))
    di=sign()*unif(1,200); dv=-di*unif(.001,.5)
    add(13,[dv,di,.5],lambda v,i,m:-v/i)
    add(14,[unif(250,400),unif(-1000,1000),unif(100,3000),unif(.01,1)],lambda t,p,c,d:(t*c+p*d)/c)
    def rc(t,a,p,r,c,dt):
        eq=a+p*r
        return eq+(t-eq)*math.exp(-dt/(r*c))
    add(15,[unif(250,400),unif(250,300),unif(0,1000),unif(.01,.3),unif(100,3000),unif(.01,100)],rc)
    add(16,[unif(250,500),300,400],lambda t,a,b:1-min(1,max(0,(t-a)/(b-a))))
    add(17,[unif(0,2e7),unif(.0002,.004)],lambda p,a:p*a)
    add(18,[unif(0,10000),unif(.2,.8),unif(.05,.2)],lambda f,m,r:f*m*r)
    add(19,[-math.copysign(unif(1,5000),omega),omega],lambda t,w:abs(t*w))
    add(20,[unif(-10,10),-3,3],lambda x,l,h:int(l<=x<=h))
    add(21,[unif(-10,10),unif(-10,10),unif(.01,1),30],lambda a,b,d,m:(abs(a-b)/d,int(abs(a-b)<=d*m)))
    add(22,[unif(-10,10),unif(-10,10),3],lambda a,b,m:(abs(a-b),int(abs(a-b)<=m)))
    unit=i%8; direction=(i//8)%2
    factors=(math.pi/30,1/3.6,math.pi/180,1e5,3600,3600,None,.01)
    def convert(x,u,d):
        f=factors[int(u)]
        return (x-273.15 if d else x+273.15) if f is None else (x/f if d else x*f)
    add(23,[unif(0,500),unit,direction],convert)
    add(24,[unif(500,2000),unif(-20,20),unif(.2,1),unif(1,4)],lambda m,a,h,l:m*h*a/l)
    add(25,[unif(200,1000),unif(-20,20),unif(.2,1),unif(1,2)],lambda m,a,h,l:m*h*a/l)
    add(26,[unif(-5000,5000),unif(-5000,5000),unif(200,5000),unif(200,5000)],lambda x,y,a,b:math.sqrt((x/a)**2+(y/b)**2))
    def limits(v,r,lo,hi,d,c):
        # Feasible endpoints of the monotone terminal-power branches.
        if r:
            d=min(d,(v-lo)/r,v/(2*r)); c=min(c,(hi-v)/r)
        return d,c,d*v-d*d*r,c*v+c*c*r
    add(27,[unif(320,400),0 if i%16==0 else unif(.01,.5),300,450,unif(10,1000),unif(10,1000)],limits)
    add(28,[0 if i%16==0 else omega,unif(1,500),unif(0,100000),flow],lambda w,t,p,f: (0 if f else t) if not w else min(t,p/abs(w)))

# Exact rational integral of linear interpolant, split at its root. The
# reference evaluates antiderivative at interval endpoints, not triangle code.
def split(a,b,dt):
    a,b,dt=map(Fraction,(a,b,dt))
    delta=b-a
    cuts=[Fraction(0),Fraction(1)]
    if delta and 0 < -a/delta < 1:
        cuts.insert(1,-a/delta)
    pos=neg=Fraction(0)
    def primitive(u): return dt*(a*u+delta*u*u/2)
    for l,r in zip(cuts,cuts[1:]):
        z=primitive(r)-primitive(l)
        pos+=max(z,0); neg+=max(-z,0)
    return pos,neg

previous=q(10); pos=neg=Fraction(0)
add(29,[previous],lambda x:(0,0),wide=True)
for i in range(2048):
    x=q(unif(-500,500)); dt=q(unif(.0001,.1))
    p,n=split(previous,x,dt);pos+=p;neg+=n
    add(30,[x,dt],lambda *_:(pos,neg),wide=True);previous=x

capacity=q(360000);soc=q(.5);prev_i=q(25);prev_v=q(400)
qp=qn=ep=en=Fraction(0)
add(31,[0,capacity,soc,prev_i,prev_v],lambda *_:(0,0,0,0,0,soc),wide=True)
for i in range(4096):
    current=q(unif(-350,350)); voltage=q(unif(300,450)); dt=q(unif(.0001,.2))
    p,n=split(prev_i,current,dt); qp+=p;qn+=n
    # Endpoint power multiplication is Binary64 before interpolation.
    p,n=split(prev_i*prev_v,current*voltage,dt);ep+=p;en+=n
    net=qp-qn
    add(31,[1,current,voltage,dt],lambda *_:(qp,qn,ep,en,net,soc-net/capacity),wide=True)
    prev_i,prev_v=current,voltage

# Analytic thermal step response at many absolute time points.
for i in range(1,257):
    add(15,[300,300,200,.5,1000,i*5],rc)

result=subprocess.run([EXE,PROFILE],input='\n'.join(rows)+'\n',text=True,capture_output=True,check=True)
actual=result.stdout.splitlines()
assert len(actual)==len(expected),(len(actual),len(expected),result.stderr)
max_scaled=0.; values=0
for i,(line,(op,status,reference,wide)) in enumerate(zip(actual,expected)):
    fields=line.split(); assert int(fields[0])==status,(i,op,fields)
    data=list(map(float,fields[1:]));assert len(data)==len(reference),(i,op,data,reference)
    for observed,target in zip(data,reference):
        values+=1; error=abs(observed-target)/max(1.,abs(target));max_scaled=max(max_scaled,error)
        tolerance=2e-10 if wide or PROFILE=='f64' else 3e-6
        assert math.isfinite(observed) and error<=tolerance,(i,op,observed,target,error,tolerance)
print(json.dumps({'profile':PROFILE,'rows':len(rows),'scalar_values':values,'seed':SEED,'integral_steps':2048,'battery_steps':4096,'max_scaled_error':max_scaled}))
