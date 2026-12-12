"""Local DBC route review for the existing project/deployment workflow.

The separation of DBC Manager, Channel Browser and grouped artefacts follows
MCU_Sim SoftwareV2/sysadmin/core/{dbc_can_workspace,project_artifacts}.py at
0d14dcfc6c853a9d39591bab8c0caa80c7177ff2. The VCLP compiler owns RX validation.
"""

from dataclasses import asdict
from hashlib import sha256
from pathlib import Path

from core.can.dbc_rx import compile_route
from core.catalog.catalog import canonical_bytes, dbc_source_key


MAX_DBC_BYTES = 1024 * 1024


def preview_route(path, bus, message, signal, role):
    if type(bus) is not int or not 0 <= bus < 4:
        raise ValueError('Select CAN bus 0–3')
    if role not in ('RX', 'TX'):
        raise ValueError('Select RX or TX direction')
    path = Path(path)
    with path.open('rb') as stream:
        raw = stream.read(MAX_DBC_BYTES + 1)
    if len(raw) > MAX_DBC_BYTES:
        raise ValueError('DBC exceeds the import budget')
    if role == 'TX':
        raise ValueError('TX direction requires a VCLP TX design and admission profile. No route was built.')
    identifier, selector, field = compile_route(raw.decode('utf-8-sig'), message, signal)
    mux = int(field.role[1:]) if field.role else None
    definition = {'bus': bus, 'message': message, 'signal': signal, 'role': role, 'identifier': identifier,
                  'source_key': dbc_source_key(str(bus), False, identifier, message, signal, mux),
                  'source_sha256': sha256(raw).hexdigest(), 'field': asdict(field),
                  'selector': asdict(selector) if selector else None}
    return definition | {'draft_sha256': sha256(canonical_bytes(definition)).hexdigest(),
                         'status': 'Validated RX draft. Deployment manifest and admission required.'}
