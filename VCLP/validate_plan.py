import json, pathlib, graphlib
root=pathlib.Path(__file__).parent/'architecture'
w=[json.loads(p.read_text(encoding='utf-8')) for p in (root/'work_packages').glob('*.json')]
ids={x['id'] for x in w}
assert len(w)==len(ids)==63
assert all(set(x['dependencies']) <= ids for x in w)
assert len(list(graphlib.TopologicalSorter({x['id']:x['dependencies'] for x in w}).static_order()))==63
assert sum(x['initial_tranche'] for x in w)==14
assert len(json.loads((root/'pocs.json').read_text(encoding='utf-8')))==18
assert len(json.loads((root/'milestones.json').read_text(encoding='utf-8')))==8
assert len(json.loads((root/'ir_decisions.json').read_text(encoding='utf-8')))==13
assert len({t['id'] for x in w for t in x['acceptance_tests']})==sum(len(x['acceptance_tests']) for x in w)
print('PASS: planning structure and dependency DAG only; no implementation tests executed.')

a=json.loads((root/'ar49_56_decisions.json').read_text(encoding='utf-8'))
assert {x['id'] for x in a}=={f'AR{i}' for i in range(49,57)}
assert all(x['status']=='confirmed' and x['selected']=='B' and set(x['work_packages'])<=ids for x in a)
rr=json.loads((root/'ga002_regressions.json').read_text(encoding='utf-8'))
assert {t['id'] for t in rr}=={f'REG-{i:02}' for i in range(1,25)}
byid={x['id']:x for x in w}
assert all(any(t['id']==r['id'] and t['status']=='not_run' for t in byid[r['work_package']]['acceptance_tests']) for r in rr)
assert all(json.loads(p.read_text(encoding='utf-8'))==byid[p.stem]['acceptance_tests'] for p in (root/'test_specs').glob('*.json'))
print('PASS: GA-002 decision references and 24 regression specifications; no tests executed.')

# Text package and complete AR navigation index.
index=json.loads((root/'ar_decision_index.json').read_text(encoding='utf-8'))
assert {x['id'] for x in index}=={f'AR{i:02d}' for i in range(1,57)}
assert len(index)==56 and all(x['status']=='confirmed' for x in index)
for entry in index:
    path, anchor=entry['reference'].split('#',1)
    assert f'id="{anchor}"' in (root/path).read_text(encoding='utf-8')
tr=json.loads((root/'tranche_01.json').read_text(encoding='utf-8'))
assert set(tr['start_order']+tr['hardware_parallel'])=={x['id'] for x in w if x['initial_tranche']}
print('PASS: 56 AR index entries and 14 initial-tranche references; document anchors valid.')
