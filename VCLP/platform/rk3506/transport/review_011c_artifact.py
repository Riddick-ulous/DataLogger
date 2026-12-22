"""Offline independent review of an RK3506 BUILD-011C SDK archive.

No extraction, target communication, deployment or flash.
"""
import argparse
from contextlib import redirect_stdout
import hashlib
import json
from pathlib import Path
import re
import sys
import zipfile

from vclp_rk3506_link import load, validate_firmware

MEMBERS = ('amp.img', 'core0.bin', 'core1.bin', 'core2.bin',
           'uboot.img', 'vclp-native.its')
SOURCE_PIN = '7c3863ce5f85a81093a87f72f476c9c57b76f0e28f2e8baf6f09e6ea3eecbbe9'


def sha(data):
    return hashlib.sha256(data).hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def review(archive, image, tools, fragment, expected):
    require(re.fullmatch('[0-9a-f]{64}', expected) is not None, 'Expected SHA256 required')
    require(0 < image.stat().st_size <= 4*1024*1024, 'Image outside size bound')
    require(0 < fragment.stat().st_size <= 64*1024, 'Fragment outside size bound')
    raw_fragment = fragment.read_bytes()
    require(sha(raw_fragment) == SOURCE_PIN, 'CAN fragment pin mismatch')
    _, base = load(tools)
    artifact, raw = validate_firmware(base, image, expected)
    with redirect_stdout(sys.stderr):
        cores = base.source_payloads(raw)
    require(b'[VCLP-CAN-RX]' in cores[0] and b'mode=silent' in cores[0],
            'Passive CAN markers missing')
    with zipfile.ZipFile(archive) as review_zip:
        names = review_zip.infolist()
        require(len(names) <= 128 and len({n.filename for n in names}) == len(names)
                and sum(n.file_size for n in names) <= 32*1024*1024,
                'Archive entries ambiguous or outside bounds')
        require(review_zip.testzip() is None, 'ZIP CRC mismatch')
        entries = {}
        for line in review_zip.read('candidate/SHA256SUMS').decode('ascii').splitlines():
            match = re.fullmatch(r'([0-9a-f]{64})  (\S+)', line)
            require(match is not None, 'Invalid candidate hash entry')
            digest, name = match.groups()
            require(name in MEMBERS and name not in entries, 'Unexpected or duplicate candidate member')
            entries[name] = digest
        require(set(entries) == set(MEMBERS), 'Candidate hash manifest incomplete')
        for name, digest in entries.items():
            require(sha(review_zip.read('candidate/'+name)) == digest,
                    'Candidate member hash mismatch: '+name)
        require(review_zip.read('candidate/amp.img') == raw, 'Review archive image differs')
        for i, core in enumerate(cores):
            require(review_zip.read(f'candidate/core{i}.bin') == core,
                    'Embedded FIT core differs from review archive')
        generated = review_zip.read('main.can.c')
        require(generated.count(raw_fragment) == 1, 'Generated CAN fragment differs')
        warnings = []
        for i in range(3):
            log = review_zip.read(f'core{i}/build.log').decode('utf-8', errors='replace')
            require('scons: done building targets.' in log, 'Core build completion missing')
            warnings.append([line.strip() for line in log.splitlines() if 'warning:' in line])
        require('PASS (compile/FIT only; NO FLASH)' in review_zip.read('result.txt').decode(),
                'SDK build result missing')
    return artifact | {'scope':'OFFLINE_SDK_ARTIFACT_REVIEW', 'archive_crc_verified':True,
                       'candidate_member_hashes':entries, 'embedded_cores_match':True,
                       'generated_main_sha256':sha(generated), 'can_fragment_pin':SOURCE_PIN,
                       'warnings':warnings, 'target_verified':False,
                       'activation_authorized':False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('archive','image','tools','fragment'):
        parser.add_argument('--'+name, required=True, type=Path)
    parser.add_argument('--sha256', required=True)
    args = parser.parse_args()
    print(json.dumps(review(args.archive,args.image,args.tools,args.fragment,args.sha256),indent=2))


if __name__ == '__main__':
    main()
