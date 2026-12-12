#!/usr/bin/env python3
"""Independent analytical and SciPy filter response oracles (host only)."""
import sys
import subprocess
import numpy as np
import scipy
from scipy import signal


def main():
    exe, profile = sys.argv[1:]
    dtype = np.float32 if profile == 'f32' else np.float64
    eps = np.finfo(dtype).eps
    rng = np.random.default_rng(42)
    rows = 0
    response_points = 0
    cases = 0

    def compare(actual, expected, label, rtol, atol):
        np.testing.assert_allclose(actual, expected, rtol=rtol, atol=atol, err_msg=label)

    def run(mode, params, x):
        nonlocal rows, cases
        x = np.asarray(x, dtype=dtype).astype(np.float64)
        n = len(x)
        values = ' '.join(format(v, '.17g') for v in x.reshape(-1))
        result = subprocess.run([exe, 'probe', profile], input=f'{mode} {n} {params}\n{values}\n',
                                capture_output=True, text=True, check=True, timeout=30)
        lines = result.stdout.splitlines()
        count = int(lines[0])
        sos = np.array([[*r[:3], 1., *r[3:]] for r in (list(map(float, s.split())) for s in lines[1:1+count])])
        y = np.array(list(map(float, lines[1+count:])))
        assert len(y) == n and np.all(np.isfinite(y)), mode
        rows += n
        cases += 1
        return sos, y

    def scalar(mode, a, dt, kind, x, expected):
        _, y = run(mode, f'{a:.17g} {dt:.17g} {kind}', x)
        compare(y, expected, mode, 120*eps, 120*eps*max(1., np.max(np.abs(expected))))

    for fs in (100., 2000., 20000.):
        dt = float(dtype(1/fs)); tau = float(dtype(0.02))
        x = np.r_[np.ones(1000), np.zeros(200), rng.normal(0, .3, 1000)].astype(dtype).astype(float)
        a = float(dtype(-np.expm1(-dt/tau))); p = float(dtype(np.exp(-dt/tau)))
        scalar('pt1', tau, dt, 0, x, signal.lfilter([a], [1, -(1-a)], x))
        scalar('hp', tau, dt, 0, x, signal.lfilter([p,-p], [1,-p], x))
        scalar('smooth', .25, dt, 0, x, signal.lfilter([.25], [1,-.75], x))
        g = float(dtype(tau*(-np.expm1(-dt/tau))))
        scalar('leaky', tau, dt, 0, x, signal.lfilter([g], [1,-(1-a)], x))
        for method in range(3):
            prev = np.r_[0., x[:-1]]
            samples = (prev, x, (prev+x)/2)[method]
            scalar('integrator', 0., dt, method, x, np.cumsum(samples*dt))
        inv = float(dtype(1/dt)); derivative = np.diff(np.r_[0., x])*inv
        scalar('diff', 1., dt, 0, x, derivative)
        scalar('diff', .125, dt, 0, x, signal.lfilter([.125],[1,-.875],derivative))
        y = 0.; expected=[]
        for v in x:
            y = np.clip(v, y-3*dt, y+2*dt); expected.append(y)
        scalar('rate', 2., dt, 3, x, np.array(expected))
        paired = np.column_stack((x, x[::-1]))
        scalar('complement', .25, dt, 0, paired, .75*x+.25*x[::-1])
        # Analytic exact step and impulse responses for the one-pole filter.
        for inp, ref in [(np.ones(4096), 1-(1-a)**np.arange(1,4097)),
                         (np.r_[1., np.zeros(4095)], a*(1-a)**np.arange(4096))]:
            scalar('pt1', tau, dt, 0, inp, ref)

    def iir(mode, kind, fs, fc, q, order, design):
        nonlocal response_points
        fs, fc, q = map(lambda z:float(dtype(z)), (fs,fc,q))
        params = f'{kind} {fs:.17g} {fc:.17g} {q:.17g} {order}'
        impulse = np.r_[1.,np.zeros(4095)]
        sos, h = run(mode, params, impulse)
        for row in sos:
            assert np.max(np.abs(np.roots(row[3:])))<1, (mode,row)
        ref = signal.sosfilt(sos, impulse)
        # Same coefficients, independent binary64 SciPy kernel. Errors grow
        # near unit poles; use explicit response tolerance, not bit equality.
        tol = 0.0015 if profile=='f32' else 2e-10
        compare(h, ref, (mode, kind, fc, 'impulse'), tol, tol*max(0.01,np.max(np.abs(ref))))
        step = np.ones(4096)
        _, y = run(mode, params, step)
        compare(y, signal.sosfilt(sos, step), (mode, kind, fc, 'step'), tol, tol)
        noise = rng.normal(0,.3,4096)
        _, y = run(mode, params, noise)
        compare(y, signal.sosfilt(sos, noise.astype(dtype).astype(float)), (mode,kind,fc,'noise'), tol, tol)
        # Compare actual coefficients against independent analog bilinear or
        # SciPy Butterworth design, not just against the same coefficients.
        freq = np.unique(np.r_[np.linspace(0,fs/2,1025),fc,fc*.999,fc*1.001])
        _, actual = signal.sosfreqz(sos, worN=freq,fs=fs)
        expected = design(fs,fc,q,order,freq)
        design_tol = .004 if profile=='f32' else 2e-9
        compare(actual, expected, (mode,kind,fc,'complex frequency response'), design_tol, design_tol)
        compare(np.abs(actual),np.abs(expected),'magnitude',design_tol,design_tol)
        mask=np.abs(expected)>.1
        compare(np.angle(actual[mask]/expected[mask]), np.zeros(mask.sum()), 'phase radians',0,design_tol*5)
        # Empirical native impulse spectrum: comparison at DFT grid.
        w=np.fft.rfftfreq(len(h),1/fs)
        _, freqref=signal.sosfreqz(sos,worN=w,fs=fs)
        compare(np.fft.rfft(h),freqref,'native impulse FFT',tol*4,tol*4)
        response_points+=len(freq)+len(w)
        if kind!=1: compare(actual[0],1,'DC gain',0,design_tol)
        if kind!=0: compare(actual[-1],1,'Nyquist gain',0,design_tol)

    def analog(kind, pt2=False):
        def design(fs,fc,q,order,freq):
            w=2*fs*np.tan(np.pi*fc/fs)
            if pt2: q=1/(2*q)
            b=([w*w] if kind==0 else ([1,0,0] if kind==1 else [1,0,w*w]))
            bz,az=signal.bilinear(b,[1,w/q,w*w],fs=fs)
            return signal.freqz(bz,az,worN=freq,fs=fs)[1]
        return design

    for fs in (200.,2000.,20000.):
        for frac in (.025,.15,.49):
            for kind in (0,1,2):
                iir('sos',kind,fs,fs*frac,.8,2,analog(kind))
        iir('pt2',0,fs,fs*.1,.6,2,analog(0,True))
    for order in (1,2,3,5,8,16):
        for kind in (0,1):
            for frac in (.05,.2,.49):
                def butter(fs,fc,q,order,freq):
                    sos=signal.butter(order,fc,btype='lowpass' if kind==0 else 'highpass',fs=fs,output='sos')
                    return signal.sosfreqz(sos,worN=freq,fs=fs)[1]
                iir('butter',kind,2000,2000*frac,1,order,butter)

    for n in (1,3,32,127,1024):
        taps=(np.ones(1) if n==1 else signal.firwin(n,.3,window='hamming')).astype(dtype).astype(float)
        params=f'{n} '+ ' '.join(format(v,'.17g') for v in taps)
        for x in (np.r_[1.,np.zeros(4095)],np.ones(4096),rng.normal(0,.3,4096)):
            _, y=run('fir',params,x)
            ref=signal.lfilter(taps,[1],x.astype(dtype).astype(float))
            compare(y,ref,'FIR lfilter',100*eps,100*eps)
            if x[0]==1 and x[1]==0:
                w=np.fft.rfftfreq(len(x),1.)
                f=signal.freqz(taps,[1],worN=w,fs=1.)[1]
                compare(np.fft.rfft(y),f,'FIR frequency response',200*eps,200*eps)
                response_points+=len(w)
            if np.all(x==1): compare(y[-1],sum(taps),'FIR DC gain',100*eps,100*eps)
    print(f'{profile}: {cases} independent cases, {rows} output rows, {response_points} frequency points; NumPy {np.__version__}; SciPy {scipy.__version__}; seed 42')


if __name__=='__main__': main()
