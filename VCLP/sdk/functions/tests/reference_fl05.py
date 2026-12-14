#!/usr/bin/env python3
"""Independent dense double precision oracles over quantized profile inputs.
Compare every native step, including gain, innovation covariance and NIS.
Monte Carlo consistency uses actual native posterior state/covariance and NIS.
"""
import json
import subprocess
import sys
import numpy as np
import scipy
from scipy.linalg import cho_factor, cho_solve, cholesky
from scipy.spatial.transform import Rotation

exe, profile = sys.argv[1:]
dtype = np.float32 if profile == 'f32' else np.float64
rtol, atol = (4e-5, 3e-6) if profile == 'f32' else (3e-10, 3e-12)
rng = np.random.default_rng(42)
mc_rng = np.random.default_rng(42005)
commands, expected = [], []

def quant(a):
    return np.asarray(a, dtype=dtype).astype(np.float64)

def flatten(*a):
    return np.concatenate([np.asarray(v).ravel() for v in a])

def cmd(op, epoch, prefix, *arrays):
    vals = ' '.join(format(float(v), '.17g') for v in flatten(*arrays)) if arrays else ''
    commands.append(f'{op} {epoch} {prefix} {vals}')

def push(rc, epoch, values, n=0, m=0, truth=None, mc=False):
    expected.append((rc, epoch, np.asarray(values), n, m, truth, mc))

# Matrix and attitude oracles (independent SciPy rotation / SPD solves).
for i in range(128):
    n,k,m = (int(v) for v in rng.integers(1,9,3))
    a,b = quant(rng.normal(size=(n,k))),quant(rng.normal(size=(k,m)))
    cmd('mat',i,f'{n} {k} {m}',a,b);push(0,i,quant(a@b).ravel())
    t=rng.normal(size=(n,n)); p=quant(t@t.T+np.eye(n)*.5); v=quant(rng.normal(size=n))
    cmd('chol',i,str(n),p,v)
    push(0,i,flatten(quant(cholesky(p,lower=True)),quant(np.linalg.solve(p,v))))
    rot=Rotation.random(random_state=rng); q=quant(rot.as_quat(scalar_first=True)); v=quant(rng.normal(size=3)); inv=i%2
    cmd('rot',i,'',q,v,inv);push(0,i,quant(Rotation.from_quat(q,scalar_first=True).apply(v,inverse=bool(inv))))

class Filter:
    def __init__(self,x,p):
        self.x,self.p=quant(x),quant(p);self.n=len(x);self.epoch=0
        cmd('init',0,str(self.n),self.x,self.p);push(0,0,flatten(self.x,self.p),self.n)
    def predict(self,f,q,model=None):
        f,q=quant(f),quant(q);self.epoch+=1
        cmd('pred',self.epoch,str(int(model is not None)),f,q,*([quant(model)] if model is not None else []))
        self.x=quant(f@self.x if model is None else model)
        pn=f@self.p@f.T+q;self.p=quant((pn+pn.T)/2)
        push(0,self.epoch,flatten(self.x,self.p),self.n)
    def missing(self):
        cmd('miss',self.epoch,'');push(2,self.epoch,flatten(self.x,self.p),self.n)
    def correct(self,h,r,z,gate=0,model=None,truth=None,mc=False):
        h,r,z=quant(h),quant(r),quant(z);m=len(z);gate=float(quant(gate))
        cmd('corr',self.epoch,f'{m} {int(model is not None)} {gate:.17g}',h,r,z,*([quant(model)] if model is not None else []))
        v=z-(h@self.x if model is None else quant(model));s=h@self.p@h.T+r;s=(s+s.T)/2
        factor=cho_factor(s,lower=True);k=cho_solve(factor,h@self.p).T
        nis=float(v@cho_solve(factor,v));rc=int(gate>0 and nis>gate)
        if rc==0:
            self.x=quant(self.x+k@v);a=np.eye(self.n)-k@h;pn=a@self.p@a.T+k@r@k.T;self.p=quant((pn+pn.T)/2)
        push(rc,self.epoch,flatten(self.x,self.p,quant(v),quant(s),quant(k),quant(nis)),self.n,m,truth,mc)

# Scalar random walk and multidimensional, variable-rate position/velocity.
for n in (1,2,4,8):
    for case in range(4):
        p0=np.eye(n)*.7+np.ones((n,n))*.04; kf=Filter(rng.normal(size=n),p0)
        for step in range(300):
            dt=float(rng.choice([.0005,.002,.01,.05,.1]))
            f=np.eye(n)
            if n==1:f[0,0]=.99
            else:
                for j in range(0,n,2):f[j,j+1]=dt
            q=np.eye(n)*(.0002+dt*.005)
            kf.predict(f,q)
            if step%5==1:kf.missing();continue
            if step%3==0:
                m=min(4,n);h=rng.normal(size=(m,n))*.2;h[:m,:m]+=np.eye(m)
                r=np.eye(m)*.08+np.ones((m,m))*.02
                z=rng.normal(size=m)*.2+h@kf.x
                if step%19==0:z+=20
                kf.correct(h,r,z,gate=16)
            if step%11==0: # independent sensor at same epoch
                h=np.zeros((1,n));h[0,-1]=1;kf.correct(h,np.array([[.2]]),[.25],gate=0)

# EKF interface: caller supplies model and matching Jacobians, not a built-in model.
kf=Filter([.8],[[.1]])
for i in range(200):
    x=kf.x[0];kf.predict([[.9+.01*np.cos(x)]],[[.002]],model=[.9*x+.01*np.sin(x)+.05])
    x=kf.x[0];kf.correct([[2*x]],[[.08]],[.4+rng.normal()*.02],model=[x*x])

# Analytic constant-velocity white-acceleration model; consistent stochastic truth.
# 96 independent trajectories; temporal samples are correlated, not independent chi-square tests.
for trial in range(96):
    p0=np.array([[.8,.15],[.15,.5]]);kf=Filter([0,0],p0)
    truth=mc_rng.multivariate_normal([0,0],p0)
    for i in range(120):
        dt=float(mc_rng.choice([.01,.02,.05]));f=np.array([[1,dt],[0,1]])
        q=.12*np.array([[dt**3/3,dt**2/2],[dt**2/2,dt]])
        f,q=quant(f),quant(q);truth=f@truth+mc_rng.multivariate_normal([0,0],q);kf.predict(f,q)
        if i%7==1:kf.missing();continue
        if i%3==0:
            h=np.array([[1,0],[0,1]]);r=np.array([[.25,.04],[.04,.12]])
        elif i%3==2:h=np.array([[1.,0.]]);r=np.array([[.25]])
        else:continue
        h,r=quant(h),quant(r);z=h@truth+mc_rng.multivariate_normal(np.zeros(len(h)),r)
        kf.correct(h,r,z,truth=truth.copy(),mc=True)

proc=subprocess.run([exe,'probe',profile],input='\n'.join(commands)+'\n',text=True,capture_output=True,check=True,timeout=240)
rows=proc.stdout.splitlines();assert len(rows)==len(expected),(len(rows),len(expected),proc.stderr)
nis_values=[];nees_values=[];max_abs=0.;gated=missing=0;native_predictions=native_corrections=0;scalar_values=0
for i,(row,ref) in enumerate(zip(rows,expected)):
    rc,epoch,values,n,m,truth,mc=ref;parts=row.split();assert (int(parts[0]),int(parts[1]))==(rc,epoch),(i,row,rc,epoch)
    a=np.asarray(parts[2:],dtype=float);assert a.shape==values.shape,(i,a.shape,values.shape)
    if not np.allclose(a,values,rtol=rtol,atol=atol):
        raise AssertionError((i,commands[i][:80],float(np.max(np.abs(a-values))),a,values))
    max_abs=max(max_abs,float(np.max(np.abs(a-values))));scalar_values+=len(a)
    if n:
        p=a[n:n+n*n].reshape(n,n);assert np.array_equal(p,p.T)
        assert np.min(np.linalg.eigvalsh(p))>=-16*np.finfo(dtype).eps*n*max(1.,np.max(np.diag(p)))
    if rc==1:gated+=1
    if rc==2:missing+=1
    if commands[i].startswith('pred '):native_predictions+=1
    if commands[i].startswith('corr '):native_corrections+=1
    if mc:
        e=truth-a[:n];nis_values.append(float(a[-1])/m);nees_values.append(float(e@np.linalg.solve(p,e))/n)
assert gated>0 and missing>0
# Broad deterministic consistency band, not a formal statistical independence claim.
nis_mean=float(np.mean(nis_values));nees_mean=float(np.mean(nees_values));assert .8<nis_mean<1.2 and .8<nees_mean<1.2,(nis_mean,nees_mean)
print(json.dumps(dict(profile=profile,rows=len(rows),scalar_values=scalar_values,predictions=native_predictions,corrections=native_corrections,gated=gated,missing=missing,matrix_rotation_rows=384,monte_carlo_trajectories=96,monte_carlo_corrections=len(nis_values),nis_per_dof=nis_mean,nees_per_dof=nees_mean,max_abs_error=max_abs,seeds=[42,42005],numpy=np.__version__,scipy=scipy.__version__),sort_keys=True))
