#!/usr/bin/env python3
"""Standalone FL01 + FL02 + FL03 + FL04 + FL05 + FL06 + FL07 build, regression, benchmark and evidence runner."""
import argparse
import hashlib
import json
import os
import platform
import re
from pathlib import Path
import shutil
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]


def sha(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''): h.update(chunk)
    return h.hexdigest()


def blob_sha1(path):
    data=path.read_bytes()
    return hashlib.sha1(f'blob {len(data)}\0'.encode('ascii')+data).hexdigest()


def write(path, obj):
    path.write_text(json.dumps(obj,indent=2,sort_keys=True,allow_nan=False)+'\n',encoding='utf-8')


def git_info():
    def run(*a):
        return subprocess.check_output(['git','-C',str(ROOT),*a],text=True,stderr=subprocess.DEVNULL).strip()
    try:
        return {'root':run('rev-parse','--show-toplevel'),'commit':run('rev-parse','HEAD'),
                'branch':run('branch','--show-current'),'working_tree_dirty':bool(run('status','--porcelain','--untracked-files=all'))}
    except (OSError,subprocess.CalledProcessError):
        return {'root':None,'commit':None,'branch':None,'working_tree_dirty':None}


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--out',required=True,type=Path)
    ap.add_argument('--generator',default=None)
    ap.add_argument('--config',choices=['Release','Debug','RelWithDebInfo'],default='Release')
    ap.add_argument('--sanitizers',action='store_true')
    ap.add_argument('--no-benchmark',action='store_true')
    args=ap.parse_args()
    out=args.out.resolve(); git=git_info()
    forbidden=Path(git['root']).resolve() if git['root'] else ROOT
    if out==forbidden or forbidden in out.parents:
        ap.error('evidence/build directory must be outside source repository')
    out.mkdir(parents=True,exist_ok=False)
    build=out/'build'
    report={'schema_version':1,'work_package':'WP1.12','increment':'FL07','library_version':'0.7.0','target':'host',
            'backend':platform.platform(),'hw_revision':None,'catalog_hash':None,'deployment_hash':None,
            'seed':42,'load_profile':'standalone FL01 + FL02 + FL03 + FL04 + FL05 + FL06 + FL07','git':git,'python':sys.version,'config':args.config,
            'sanitizers':args.sanitizers,'commands':[],'tests':[], 'artifacts':{},'status':'FAIL',
            'acceptance':{'AC-1.12-01':'PARTIAL_NOT_CLOSED','REG-16':'NOT_RUN','G4_physical':'NOT_RUN'},
            'source_sha256':{}}
    sources=[p for p in sorted(ROOT.rglob('*')) if p.is_file() and not any(x in ('evidence','__pycache__') for x in p.relative_to(ROOT).parts)]
    report['source_sha256']={p.relative_to(ROOT).as_posix():sha(p) for p in sources}
    report['source_git_blob_sha1']={p.relative_to(ROOT).as_posix():blob_sha1(p) for p in sources}
    resources={'schema_version':1,'work_package':'WP1.12','increment':'FL07','library_version':'0.7.0','target':'host',
               'design':json.loads((ROOT/'resources.json').read_text(encoding='utf-8')),
               'fl02_design':json.loads((ROOT/'resources-fl02.json').read_text(encoding='utf-8')),
               'fl03_design':json.loads((ROOT/'resources-fl03.json').read_text(encoding='utf-8')),
               'fl04_design':json.loads((ROOT/'resources-fl04.json').read_text(encoding='utf-8')),
               'fl05_design':json.loads((ROOT/'resources-fl05.json').read_text(encoding='utf-8')),
               'fl06_design':json.loads((ROOT/'resources-fl06.json').read_text(encoding='utf-8')),
               'fl07_design':json.loads((ROOT/'resources-fl07.json').read_text(encoding='utf-8')),
               'fl07_host_measurements':None,'fl06_host_measurements':None,'fl05_host_measurements':None,'fl04_host_measurements':None,'host_measurements':None,'fl02_host_measurements':None,'fl03_host_measurements':None,'host_compiler_stack_usage':[], 'host_library_archive_bytes':None,'host_object_sections':None,
               'host_symbol_audit':{'status':'NOT_RUN'},'target_wcet_ns':None,'target_stack_bytes':None,'target_code_bytes':None,
               'physical_wcet_verified':False}
    start=time.monotonic()
    def command(name, argv, check=True):
        path=out/(name+'.log'); begin=time.monotonic(); rc=None
        try:
            with path.open('wb') as f:
                p=subprocess.run([str(x) for x in argv],cwd=ROOT,stdout=f,stderr=subprocess.STDOUT,timeout=600,check=False)
                rc=p.returncode
        except (OSError,subprocess.TimeoutExpired) as e:
            with path.open('ab') as f:f.write(('\n'+str(e)+'\n').encode())
        report['commands'].append({'name':name,'argv':[str(x) for x in argv],'returncode':rc,
                                   'seconds':time.monotonic()-begin,'log':path.name})
        if check and rc!=0: raise RuntimeError(f'{name} failed: {path}')
        return rc,path
    try:
        configure=['cmake','-S',ROOT,'-B',build,'-DVCLP_FN_BUILD_TESTS=ON',f'-DCMAKE_BUILD_TYPE={args.config}',
                   f'-DPython3_EXECUTABLE={sys.executable}',f'-DVCLP_FN_SANITIZERS={"ON" if args.sanitizers else "OFF"}']
        if args.generator: configure+=['-G',args.generator]
        command('configure',configure)
        report['toolchain']=json.loads((build/'toolchain.json').read_text(encoding='utf-8'))
        resources['toolchain']=report['toolchain']
        command('build',['cmake','--build',build,'--config',args.config,'--parallel','2'])
        paths=[Path(s) for s in (build/f'artifacts-{args.config}.txt').read_text(encoding='utf-8').splitlines()]
        lib,bench,*_=paths
        for path in paths:report['artifacts'][path.name]={'bytes':path.stat().st_size,'sha256':sha(path)}
        resources['host_library_archive_bytes']=lib.stat().st_size
        for p in sorted(build.rglob('*.su')):
            resources['host_compiler_stack_usage'].append({'path':p.relative_to(build).as_posix(),'content':p.read_text(encoding='utf-8',errors='replace')})
        size_tool=shutil.which('size')
        if size_tool and report['toolchain']['system']=='Linux':
            rc,p=command('sections',[size_tool,'-A',lib],check=False)
            if rc==0:
                sections=[]; object_name=None
                for line in p.read_text(encoding='utf-8',errors='replace').splitlines():
                    columns=line.split()
                    if ' (ex ' in line: object_name=line.split(' (ex ',1)[0].strip()
                    if len(columns)==3 and columns[0].startswith('.') and columns[1].isdigit():
                        sections.append({'object':object_name,'section':columns[0],'bytes':int(columns[1])})
                resources['host_object_sections']=sections
                resources['host_object_section_totals']={name:sum(s['bytes'] for s in sections if s['section']==name) for name in sorted({s['section'] for s in sections})}
        nm=shutil.which('nm')
        if nm and not args.sanitizers and report['toolchain']['system']=='Linux':
            rc,p=command('symbols',[nm,'-a',lib],check=False)
            if rc==0:
                lines=p.read_text(encoding='utf-8',errors='replace').splitlines()
                undefined=[s.split()[-1] for s in lines if len(s.split())>=2 and s.split()[-2]=='U']
                mutable=[s for s in lines if len(s.split())>=3 and s.split()[-2] in ('B','b','D','d','C','c','G','g','S','s') and not s.split()[-1].startswith('.')]
                defined={s.split()[-1] for s in lines if len(s.split())>=3 and s.split()[-2]=='T'}
                unexpected=[s for s in undefined if s not in defined and s not in ('fmod','fmodf','fabs','fabsf','sqrt','sqrtf','ilogb','scalbn','memcpy','memset','memmove','exp','expm1','sin','cos','sincos','tan','atan2','hypot')]
                resources['host_symbol_audit']={'status':'PASS' if not mutable and not unexpected else 'FAIL',
                                                'undefined_symbols':undefined,'unexpected_imports':unexpected,'mutable_symbols':mutable}
                if mutable or unexpected:raise RuntimeError('unexpected host library symbols')
            else:resources['host_symbol_audit']={'status':'SKIP','reason':'nm failed'}
        else:resources['host_symbol_audit']={'status':'SKIP','reason':'requires non-sanitized Linux build and nm'}
        rc,_=command('ctest',['ctest','--test-dir',build,'-C',args.config,'--output-on-failure','--output-junit',out/'ctest.xml'],check=False)
        oracle={}; oracle3={}; oracle4={}; oracle5={}; oracle6={}; oracle7={}
        if (out/'ctest.xml').is_file():
            for t in ET.parse(out/'ctest.xml').iter('testcase'):
                status='FAIL' if t.find('failure') is not None or t.find('error') is not None else ('SKIP' if t.find('skipped') is not None else 'PASS')
                report['tests'].append({'id':t.attrib['name'],'status':status,'seconds':float(t.attrib.get('time','0'))})
                if t.attrib['name'] in ('FL02.reference.f32','FL02.reference.f64'):
                    profile=t.attrib['name'].rsplit('.',1)[1]
                    m=re.search(r'(f32|f64): (\d+) exact batch running rows, (\d+) independent window rows; seed 42',t.findtext('system-out',''))
                    if m and m[1]==profile: oracle[profile]={'running':int(m[2]),'window':int(m[3])}
                if t.attrib['name'] in ('FL03.reference.f32','FL03.reference.f64'):
                    profile=t.attrib['name'].rsplit('.',1)[1]
                    m=re.search(r'(f32|f64): (\d+) independent cases, (\d+) output rows, (\d+) frequency points; NumPy ([^;]+); SciPy ([^;]+); seed 42',t.findtext('system-out',''))
                    if m and m[1]==profile: oracle3[profile]={'cases':int(m[2]),'output_rows':int(m[3]),'frequency_points':int(m[4]),'numpy':m[5],'scipy':m[6]}
                if t.attrib['name'] in ('FL04.reference.f32','FL04.reference.f64'):
                    profile=t.attrib['name'].rsplit('.',1)[1]
                    m=re.search(r'(f32|f64): (\d+) independent cases, (\d+) controller rows, (\d+) closed-loop rows; max_abs_error=([0-9.eE+-]+); seed 42',t.findtext('system-out',''))
                    if m and m[1]==profile: oracle4[profile]={'cases':int(m[2]),'controller_rows':int(m[3]),'closed_loop_rows':int(m[4]),'max_abs_error':float(m[5])}
                if t.attrib['name'] in ('FL05.reference.f32','FL05.reference.f64'):
                    profile=t.attrib['name'].rsplit('.',1)[1]
                    result=json.loads(t.findtext('system-out','').strip())
                    if result['profile']==profile: oracle5[profile]=result
                if t.attrib['name'] in ('FL06.reference.f32','FL06.reference.f64'):
                    profile=t.attrib['name'].rsplit('.',1)[1]
                    result=json.loads(t.findtext('system-out','').strip())
                    if result['profile']==profile: oracle6[profile]=result
                if t.attrib['name'] in ('FL07.reference.f32','FL07.reference.f64'):
                    profile=t.attrib['name'].rsplit('.',1)[1]
                    result=json.loads(t.findtext('system-out','').strip())
                    if result['profile']==profile: oracle7[profile]=result
        expected={'FL01.unit.'+x for x in ('math','errors','hysteresis','extremes')} | {'FL01.reference.'+x for x in ('f32','f64','reproducibility')} | {'FL01.standalone.cpp'}
        expected |= {'FL02.unit.'+x for x in ('running','windows','events','limits')} | {'FL02.reference.f32','FL02.reference.f64','FL02.standalone.cpp'}
        expected |= {'FL03.unit.'+x for x in ('scalar','iir','fir','long')} | {'FL03.reference.f32','FL03.reference.f64','FL03.standalone.cpp'}
        expected |= {'FL04.unit.'+x for x in ('modes','limits','errors','long')} | {'FL04.reference.f32','FL04.reference.f64','FL04.standalone.cpp'}
        expected |= {'FL05.unit.'+x for x in ('matrix','errors','quat','long')} | {'FL05.reference.f32','FL05.reference.f64','FL05.standalone.cpp'}
        expected |= {'FL06.unit.'+x for x in ('vehicle','power','thermal','errors','long')} | {'FL06.reference.f32','FL06.reference.f64','FL06.standalone.cpp'}
        expected |= {'FL07.unit.'+x for x in ('lookup','quality','fallback','monitor','vote','errors')} | {'FL07.reference.f32','FL07.reference.f64','FL07.standalone.cpp'}
        if rc!=0 or len(report['tests'])!=len(expected) or {t['id'] for t in report['tests']}!=expected or any(t['status']!='PASS' for t in report['tests']):
            raise RuntimeError('CTest failed or incomplete; see ctest.log')
        report['golden_vectors']={'f32':1280,'f64':1280,'status':'PASS','seed':42}
        if oracle!={'f32':{'running':1848,'window':7141},'f64':{'running':2106,'window':7742}}:raise RuntimeError('FL02 reference row counts missing or incomplete')
        report['fl02_oracle_rows']={**oracle,'status':'PASS','seed':42}
        if set(oracle3)!={'f32','f64'} or any((r['cases'],r['output_rows'],r['frequency_points'])!=(252,969624,213327) for r in oracle3.values()):raise RuntimeError('FL03 reference counts missing or incomplete')
        report['fl03_oracle_rows']={**oracle3,'status':'PASS','seed':42}
        if set(oracle4)!={'f32','f64'} or any((r['cases'],r['controller_rows'],r['closed_loop_rows'])!=(120,37920,12000) for r in oracle4.values()):raise RuntimeError('FL04 reference counts missing or incomplete')
        report['fl04_oracle_rows']={**oracle4,'status':'PASS','seed':42}
        if set(oracle5)!={'f32','f64'} or any((r['rows'],r['scalar_values'],r['predictions'],r['corrections'],r['gated'],r['missing'],r['monte_carlo_trajectories'],r['monte_carlo_corrections'],r['seeds'])!=(28065,401708,16520,8456,80,2592,96,6624,[42,42005]) or not (.8<r['nis_per_dof']<1.2 and .8<r['nees_per_dof']<1.2) for r in oracle5.values()):raise RuntimeError('FL05 reference counts/consistency missing or incomplete')
        report['fl05_oracle_rows']={**oracle5,'status':'PASS'}
        if set(oracle6)!={'f32','f64'} or any((r['rows'],r['scalar_values'],r['seed'],r['integral_steps'],r['battery_steps'])!=(13826,38920,42,2048,4096) for r in oracle6.values()):raise RuntimeError('FL06 reference counts missing or incomplete')
        report['fl06_oracle_rows']={**oracle6,'status':'PASS'}
        if set(oracle7)!={'f32','f64'} or any((r['lookup_rows'],r['fault_rows'],r['seed'],r['transitions'],r['selection_counts'])!=(4096,16000,42,6069,[0,2648,4966,6896,1490]) for r in oracle7.values()):raise RuntimeError('FL07 reference counts missing or incomplete')
        report['fl07_oracle_rows']={**oracle7,'status':'PASS'}
        if args.no_benchmark:
            resources['benchmark_status']='SKIP'
        else:
            _,p=command('benchmark',[bench]); data=json.loads(p.read_text(encoding='utf-8'))
            if len(data['measurements'])!=26:raise RuntimeError('incomplete benchmark')
            resources['host_measurements']=data
            _,p=command('benchmark_fl02',[paths[5]]); fl02=json.loads(p.read_text(encoding='utf-8'))
            if len(fl02['measurements'])!=40:raise RuntimeError('incomplete FL02 benchmark')
            resources['fl02_host_measurements']=fl02
            _,p=command('benchmark_fl03',[paths[9]]); fl03=json.loads(p.read_text(encoding='utf-8'))
            if len(fl03['measurements'])!=88:raise RuntimeError('incomplete FL03 benchmark')
            resources['fl03_host_measurements']=fl03
            _,p=command('benchmark_fl04',[paths[12]]); fl04=json.loads(p.read_text(encoding='utf-8'))
            expected_operations={op+'_'+profile for profile in ('f32','f64') for op in ('prepare','init','reconfigure','step_pid','step_manual','step_p')}
            if len(fl04['measurements'])!=12 or {m['operation'] for m in fl04['measurements']}!=expected_operations:raise RuntimeError('incomplete FL04 benchmark')
            resources['fl04_host_measurements']=fl04
            _,p=command('benchmark_fl05',[paths[15]]); fl05=json.loads(p.read_text(encoding='utf-8'))
            expected5={(op,profile,n,m) for op in ('init','predict','correct') for profile in ('f32','f64') for n,m in ((1,1),(2,1),(2,2),(4,2),(4,4),(8,1),(8,4))}
            if len(fl05['measurements'])!=42 or {(v['operation'],v['profile'],v['n'],v['m']) for v in fl05['measurements']}!=expected5:raise RuntimeError('incomplete FL05 benchmark')
            resources['fl05_host_measurements']=fl05
            _,p=command('benchmark_fl06',[paths[18]]); fl06=json.loads(p.read_text(encoding='utf-8'))
            expected6={(op,profile) for profile in ('f32','f64') for op in ('slip_ratio','bicycle_step','mech_power','integral_init','integral_step','battery_init','battery_step','thermal_rc','battery_limits')}
            if len(fl06['measurements'])!=18 or {(v['operation'],v['profile']) for v in fl06['measurements']}!=expected6:raise RuntimeError('incomplete FL06 benchmark')
            resources['fl06_host_measurements']=fl06
            _,p=command('benchmark_fl07',[paths[21]]); fl07=json.loads(p.read_text(encoding='utf-8'))
            expected7={(op,profile) for profile in ('f32','f64') for op in ('lookup64x64','lookup2','fallback_init','fallback_step','monitor_step','vote5','sizes')}
            if len(fl07['measurements'])!=14 or {(v['operation'],v['profile']) for v in fl07['measurements']}!=expected7:raise RuntimeError('incomplete FL07 benchmark')
            resources['fl07_host_measurements']=fl07; resources['benchmark_status']='PASS'
        report['status']='PASS'
    except Exception as e:
        report['error']=str(e); print(str(e),file=sys.stderr)
    finally:
        report['duration_seconds']=time.monotonic()-start
        report['test_counts']={s:sum(t['status']==s for t in report['tests']) for s in ('PASS','FAIL','SKIP')}
        report['test_counts_by_increment']={inc:{s:sum(t['status']==s and t['id'].startswith(inc+'.') for t in report['tests']) for s in ('PASS','FAIL','SKIP')} for inc in ('FL01','FL02','FL03','FL04','FL05','FL06','FL07')}
        write(out/'resource-report.json',resources)
        report['evidence_sha256']={p.name:sha(p) for p in out.iterdir() if p.is_file() and p.name!='report.json'}
        write(out/'report.json',report)
    print(f"FL01 + FL02 + FL03 + FL04 + FL05 + FL06 + FL07 {report['status']}: {out/'report.json'}")
    return 0 if report['status']=='PASS' else 1

if __name__=='__main__': raise SystemExit(main())
