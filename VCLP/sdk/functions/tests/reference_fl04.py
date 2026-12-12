#!/usr/bin/env python3
"""Independent discrete equations and closed-loop plants; stdlib only."""
import math
import random
import subprocess
import sys
from dataclasses import dataclass, replace, astuple

@dataclass(frozen=True)
class Config:
    kp: float = 1.4
    ki: float = 2.0
    kd: float = .12
    dt: float = .01
    tau: float = .05
    beta: float = .8
    gamma: float = 0.
    kaw: float = 4.
    lo: float = -1.2
    hi: float = 2.3
    ilo: float = -3.
    ihi: float = 3.
    method: int = 2
    aw: int = 2


def clip(v, lo, hi):
    return min(hi, max(lo, v))


class Oracle:
    """Real-valued reference, deliberately no native rounding/compensation."""
    def __init__(self, c, r=0., y=0., i=0., rate=0.):
        self.c, self.r, self.y, self.i, self.rate = c, r, y, i, rate
        self.seq, self.manual, self.pending = 0, False, False
        self.raw = self.limited = 0.

    def reconfigure(self, c, policy):
        if not c.ki:
            self.i = 0.
        elif policy:
            self.i = clip(self.i, c.ilo, c.ihi)
        elif not c.ilo <= self.i <= c.ihi:
            raise ValueError('bad preserve test')
        if not c.kd or not self.c.kd:
            self.rate = 0.
        self.c, self.pending = c, bool(policy and self.seq)

    def step(self, r, y, ff, manual, mode, actual):
        c = self.c
        p = c.kp*(c.beta*r-y)
        if c.kd:
            alpha = -math.expm1(-c.dt/c.tau) if c.tau else 1.
            derivative = (c.gamma*(r-self.r)-(y-self.y))/c.dt
            self.rate = self.rate + alpha*(derivative-self.rate)
        d = c.kd*self.rate
        prev = self.limited if actual is None else actual
        transition = not mode and self.seq and (self.manual or self.pending)
        tracking = bool(mode or transition)
        target = 0.
        if tracking:
            target = clip(manual if mode else prev, c.lo, c.hi)
            self.i = clip(target-(p+d+ff), c.ilo, c.ihi) if c.ki else 0.
        elif c.ki:
            e0, e1 = self.r-self.y, r-y
            integrate = (e0,e1,(e0+e1)/2)[c.method]
            inc = c.dt*c.ki*integrate
            if c.aw == 2 and self.seq:
                inc += c.dt*c.kaw*(prev-self.raw)
            candidate = clip(self.i+inc, c.ilo, c.ihi)
            model = p+candidate+d+ff
            blocked = c.aw == 1 and actual is not None and ((inc>0 and actual<self.limited) or (inc<0 and actual>self.limited))
            if not blocked:
                if c.aw == 1 and ((inc>0 and model>c.hi) or (inc<0 and model<c.lo)):
                    before = p+self.i+d+ff
                    if inc>0 and before<c.hi:
                        self.i = clip(c.hi-(p+d+ff),self.i,candidate)
                    elif inc<0 and before>c.lo:
                        self.i = clip(c.lo-(p+d+ff),candidate,self.i)
                else:
                    self.i = candidate
        model = p+self.i+d+ff
        self.raw = manual if mode else model
        self.limited = clip(self.raw,c.lo,c.hi)
        result = [p,self.i,d,ff,model,self.raw,self.limited,target,self.rate]
        self.r,self.y,self.manual,self.pending = r,y,bool(mode),False
        self.seq += 1
        return result,tracking


class Native:
    def __init__(self, exe, profile):
        self.proc = subprocess.Popen([exe,'probe-'+profile],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True,bufsize=1)
        self.seq = 0

    def call(self,*args):
        self.proc.stdin.write(' '.join(map(str,args))+'\n'); self.proc.stdin.flush()
        line=self.proc.stdout.readline()
        if not line:
            raise RuntimeError('probe exited')
        fields=line.split()
        if fields[0]!='0':
            raise RuntimeError(f'{args}: {line}')
        return fields[1:]

    def configure(self,c): self.call('c',*astuple(c))
    def init(self,c,r=0.,y=0.,i=0.,rate=0.):
        self.configure(c); self.call('i',r,y,i,rate); self.seq=0
    def reconfigure(self,c,policy): self.configure(c); self.call('r',policy)
    def reset(self,r,y,i,rate): self.call('z',r,y,i,rate); self.seq=0
    def step(self,r,y,ff,manual,mode,actual):
        fields=self.call('s',r,y,ff,manual,0 if actual is None else actual,max(0,self.seq-1),mode,int(actual is not None))
        assert len(fields)==12 and int(fields[9])==self.seq
        self.seq+=1
        return list(map(float,fields[:9])),bool(int(fields[10])),bool(int(fields[11]))
    def close(self):
        self.proc.stdin.close(); self.proc.stdout.close()
        if self.proc.wait()!=0: raise RuntimeError('probe exit nonzero')


def compare(actual,expected,tol,context):
    for k,(a,b) in enumerate(zip(actual,expected)):
        if not math.isclose(a,b,abs_tol=tol,rel_tol=tol):
            raise AssertionError((context,k,a,b,tol))


def main():
    exe,profile=sys.argv[1:]
    tol=3e-4 if profile=='f32' else 2e-10
    rng=random.Random(42); native=Native(exe,profile); rows=0; cases=0; closed=0; maxerr=0.
    try:
        # Open loop: exact same measured samples; all integration and AW methods,
        # disabled I/D, setpoint weights, noise, feedforward and manual transfers.
        for dt in (.002,.01,.05):
            for method in range(3):
                for aw in range(3):
                    for kp,ki,kd in ((1.4,0.,0.),(1.4,2.,0.),(1.4,0.,.12),(1.4,2.,.12)):
                        c=Config(kp=kp,ki=ki,kd=kd,dt=dt,method=method,aw=aw,gamma=.25 if method==0 else 0.)
                        native.init(c); ref=Oracle(c); actual=None
                        for k in range(240):
                            if k==90:
                                c=replace(c,kp=c.kp*.7,ki=c.ki*1.1,kd=c.kd*.5)
                                native.reconfigure(c,1); ref.reconfigure(c,1)
                            if k==160:
                                c=replace(c,lo=-.8,hi=1.6)
                                native.reconfigure(c,0); ref.reconfigure(c,0)
                            if k==210:
                                native.reset(.3,.1,0.,0.); ref=Oracle(c,.3,.1); actual=None
                            r=3.1 if k<70 else -2.7 if k<140 else .3
                            y=.45*math.sin(k*.061)+rng.uniform(-.002,.002)
                            ff=.13*math.cos(k*.03); manual=.77; mode=int(110<=k<130)
                            a,tr,matched=native.step(r,y,ff,manual,mode,actual)
                            b,tr_ref=ref.step(r,y,ff,manual,mode,actual)
                            compare(a,b,tol,(dt,method,aw,kp,ki,kd,k)); assert tr==tr_ref
                            if matched: assert tr and a[4]==a[7]
                            maxerr=max(maxerr,max(abs(x-z) for x,z in zip(a,b)))
                            actual=clip(b[6],-.65,1.05) if k%4!=0 and (b[6]<-.6501 or b[6]>1.0501) else None
                            rows+=1
                        cases+=1
        # Closed loop: independent plants driven by actual native vs oracle output.
        # PT1 and repeated-pole continuous PT2, exact ZOH with held input.
        for stages in (1,2):
            for dt in (.005,.02):
                for aw in (0,1,2):
                    c=Config(kp=1.7,ki=2.,kd=.08,dt=dt,tau=.04,beta=1.,lo=-1.5,hi=2.,aw=aw)
                    native.init(c); ref=Oracle(c); x=[0.]*stages; z=x.copy(); u=v=None
                    h=dt/.2; pole=math.exp(-h); alpha=-math.expm1(-h)
                    def plant(state,command,disturbance):
                        drive=command+disturbance
                        old_first=state[0]
                        state[0]=pole*old_first+alpha*drive
                        if len(state)==2:
                            state[1]=pole*state[1]+alpha*drive+h*pole*(old_first-drive)
                    for k in range(1000):
                        time=k*dt; r=2.8 if time<1. else -.9 if time<2. else .4
                        disturbance=.25 if time>=3. else 0.
                        noise=.003*math.sin(k*.83)
                        a,tr,_=native.step(r,x[-1]+noise,0.,0.,0,u)
                        b,tr_ref=ref.step(r,z[-1]+noise,0.,0.,0,v)
                        # Compare controller trajectories as well as both plant outputs.
                        compare(a,b,tol*4,(stages,dt,aw,k)); assert tr==tr_ref
                        u=clip(a[6],-.8,1.2); v=clip(b[6],-.8,1.2)
                        plant(x,u,disturbance); plant(z,v,disturbance)
                        compare(x,z,tol*4,('plant',stages,dt,aw,k))
                        maxerr=max(maxerr,max(abs(a0-b0) for a0,b0 in zip(a,b)))
                        rows+=1; closed+=1
                    cases+=1
    finally: native.close()
    print(f'{profile}: {cases} independent cases, {rows} controller rows, {closed} closed-loop rows; max_abs_error={maxerr:.9g}; seed 42')

if __name__=='__main__': main()
