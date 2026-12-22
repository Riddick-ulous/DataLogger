"""One reviewed SN00 RT-A RAM trial; no project activation or persistent writes.

This isolated operator-supervised bench profile uses the existing manifest,
component staging, admission and LocalDeployment RAM coordinator. It does
not supply application Catalog, datasets, resource budgets or generation.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sys
from uuid import UUID, uuid5

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from services.deployment.bench_owner import open_ram_owner
from services.deployment.manifest import admit_deployment
from services.deployment.physical_ram import SCOPE
from vclp_rk3506_link import Link, validate_firmware
from vclp_rk3506_transport import Receipt, sync_directory

COMPONENT = '11116480c8d620dc2efda2c1652a9fa6cfa17274586feb100cfc7b9eabf823e0'
FIT = '90c3b8f2c9803fe649776403c9df647da47d20540766dfac03baeedb2abc5fe8'
SEED = 'bc1b676091f1227c5eafc3f945230e85bd8e29d49f92fbd5a82938ecf2ec8af8'
PROFILE = 'SN00-RT-A-011C04-RAM-BENCH'
ACTOR = 'local-bench-operator'
NAMESPACE = UUID('d92e2cc0-402c-4bd0-9e48-c921d9ba84de')
PINS = {'vclp_r02b.py':'f0e976cc8d7b7dbf0ac153ae34f9e02ab21b6409ef30aa30dc036ec5696ea266',
        'vclp_011a_r02a_stage_fix.py':'efb8b8bf3672c9b8553f6fbf688b935c469db6084904c65062965e8cb5974b2f',
        'vclp_build011a_r02a.py':'e157b308d337b2ab2f44319cfddfd52025417f434fd304db165420ae498012c5',
        'vclp_build011a_boot_audit.py':'292d4a84c5246d53b2cb3841016f75f355739f302ec8f8c1f3e779290e5b9246'}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def encode(data):
    return (json.dumps(data, sort_keys=True, separators=(',', ':'))+'\n').encode()


def validate_candidate(base, image):
    artifact, raw = validate_firmware(base, image, COMPONENT)
    require(artifact['fit_sha256'] == FIT and artifact['bytes'] == 209174
            and artifact['canonical_bytes'] == 208206 and artifact['core_bytes'] == [132880,37072,37088]
            and artifact['boot_abi'] == artifact['layout'] == 1,
            'Artifact differs from independently reviewed candidate')
    return artifact, raw


class BenchPolicy:
    """Explicit local allowlist for one RAM diagnostic component, not release admission."""
    def __init__(self, base, image, *, activate=False):
        self.base = base
        self.artifact, raw = validate_candidate(base, image)
        self.blobs = {COMPONENT: raw}
        references = {}
        for field in ('catalog', 'dataset', 'logging', 'resources'):
            record = encode({'scope':SCOPE,'profile':PROFILE,'kind':field,
                             'status':'NOT_APPLIED','project_activation':False,
                             'physical_timing':'UNKNOWN'})
            digest = sha(record)
            self.blobs[digest] = record
            references[field] = digest
        self.catalog = references['catalog']
        # 0.0 identifies NO application ABI in this internal diagnostic manifest.
        # Actual boot ABI/layout is separately validated from the FIT (1/1).
        body = {'project_id':str(uuid5(NAMESPACE, PROFILE)),
                'variant_id':str(uuid5(NAMESPACE, COMPONENT)),
                'catalog_hash':'sha256:'+self.catalog,'hardware_profile':PROFILE,
                'abi':{'major':0,'minor':0},
                'components':{'RT_A':{'firmware':'sha256:'+COMPONENT,'apps':[]}},
                **{k:'sha256:'+references[k] for k in ('dataset','logging','resources')}}
        self.identity = sha(encode(body))
        self.raw = encode(body | {'deployment_id':'sha256:'+self.identity})
        self.activation_allowed = activate is True

    @property
    def sizes(self):
        return {key:len(value) for key,value in self.blobs.items()}

    def authorize(self, actor, action, resource):
        return (actor == ACTOR and resource == self.identity and
                (action in {'validate','verify'} or (action == 'activate' and self.activation_allowed)))

    def admit(self, actor, raw, staging):
        def bench_resources(manifest, paths):
            # Admission is exact reviewed-image + explicit no-project scope.
            # Never claim CPU, memory, timing or application budget qualification.
            if manifest.components != (('RT_A',COMPONENT,()),) or set(paths) != set(self.blobs):
                return False
            return all(paths[k].read_bytes() == v for k,v in self.blobs.items())
        return admit_deployment(raw,actor=actor,authorize=self.authorize,hardware=PROFILE,
                                catalog=self.catalog,abi=(0,0),staging=staging,
                                verify_bundle=lambda data,manifest:data == self.raw and manifest.identity == self.identity,
                                admit_resources=bench_resources,extra_references=(self.catalog,))

    def stage(self, staging):
        for digest, raw in self.blobs.items():
            # Existing staging verifies retransmitted bytes; never overwrite a verified object.
            staging.upload_chunk(digest,0,raw)
            staging.verify_component(digest)


def guarded_link(link, cid, epoch):
    """Fence the coordinator's actual prepare read, not only an earlier probe."""
    original = link.describe
    expected = {'transaction':'0'*32,'boot_epoch':epoch}
    def describe():
        info = original()
        require(info['target']=='RT-A' and info['cid_sha256']==cid and info['healthy']
                and info['boot']==expected and info['status']['source']==0
                and info['status']['fit_sha256']==SEED,
                'Baseline differs from approved persistent RT-A boot; stop')
        return info
    link.describe = describe
    return link


def persist(path, data):
    Receipt(path).save(data)


def initial_can(link, owner):
    state = owner.status()
    require(state['state']=='RAM_VERIFIED','RAM verification required before CAN op5')
    prepared = state['ram']
    data = owner.runtime.bind(prepared, owner._receipt(prepared))
    require(data['state']=='VERIFIED_RAM_RUNNING','Verified transport receipt required')
    info = link.probe()
    require(info['boot']==data['verified_boot'] and info['status']['source']==1
            and info['status']['fit_sha256']==FIT and info['cid_sha256']==prepared['cid_sha256'],
            'Current target no longer matches verified receipt')
    result = link.can_read(0,1,info['boot'],expected_fit=FIT)
    return {'status':info,'can':result,'live_mask_pass':result['diagnostics']['live_mask']==3,
            'project_activation':False}


def run(args):
    require(re.fullmatch('[a-f0-9]{64}',args.expected_cid) is not None,'Expected enrolled CID SHA256 required')
    for name,pin in PINS.items():
        require(sha((args.tools/name).read_bytes())==pin,'Pinned legacy helper differs: '+name)
    link = Link('RT-A',args.registry,args.tools)
    require(link.client.cid.hex()==args.expected_cid,'Local enrollment differs from operator-approved RT-A')
    policy = BenchPolicy(link.base,args.image,activate=args.mode=='activate' and args.confirm)
    journal = args.state_dir/'owner.json'
    # Reconciliation must never create a new state directory or journal.
    if args.mode != 'activate':
        require(journal.is_file(),'Existing RAM coordinator journal required')
    else:
        require(args.confirm and args.expected_epoch is not None and 1<=args.expected_epoch<=0xffffffff,
                'Explicit isolated bench confirmation and approved old boot epoch required')
    with open_ram_owner(args.registry,journal,link,policy.sizes,authorize=policy.authorize,admit=policy.admit) as owner:
        state = owner.status()
        if args.mode == 'activate':
            require(state['state']=='IDLE','Trial already started; only reconcile, never repeat activation')
            policy.stage(owner.runtime.staging)
            owner.validate(ACTOR,policy.raw)
            if (args.state_dir/'manifest.json').exists():
                require((args.state_dir/'manifest.json').read_bytes()==policy.raw,'Archived bench manifest differs')
            else:
                with (args.state_dir/'manifest.json').open('xb') as f:
                    f.write(policy.raw)
                    f.flush()
                    os.fsync(f.fileno())
                sync_directory(args.state_dir)
            # Restore ordinary read-only Link after the activation attempt.
            original = link.describe
            guarded_link(link,args.expected_cid,args.expected_epoch)
            try:
                before = link.probe()
                persist(args.state_dir/'preflight.json',before)
                print('PRECHECK PASS; one controlled RAM activation. Waiting for TFTP/target readback.',file=sys.stderr,flush=True)
                state = owner.activate_ram(ACTOR,policy.raw,confirmed=True)
            finally:
                link.describe = original
        elif args.mode == 'reconcile':
            require((args.state_dir/'manifest.json').read_bytes()==policy.raw,'Archived manifest differs')
            state = owner.reconcile_ram(ACTOR,policy.raw)
        else:
            return initial_can(link,owner)
        if state['state'] != 'RAM_VERIFIED':
            return {'state':state['state'],'coordinator':state,'project_activation':False}
        return {'state':'RAM_VERIFIED','coordinator':state,'project_activation':False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode',choices=('activate','reconcile','can-check'))
    for name in ('tools','registry','image','state-dir'):
        parser.add_argument('--'+name,required=True,type=Path)
    parser.add_argument('--expected-cid',required=True)
    parser.add_argument('--expected-epoch',type=int)
    parser.add_argument('--confirm',action='store_true')
    args = parser.parse_args()
    try:
        result = run(args)
        print(json.dumps(result,indent=2),flush=True)
        if result.get('state')=='IN_DOUBT' or result.get('live_mask_pass') is False:
            return 2
        return 0
    except (OSError,ValueError,RuntimeError,KeyError,TypeError) as error:
        print('STOP: '+str(error),file=sys.stderr,flush=True)
        print('Preserve the fixed journal directory; never retry activation automatically.',file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
