from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from engineering.sysadmin.project import build, create, smoke
from services.deployment.manifest import DeploymentManifest


class ProjectBuilder(unittest.TestCase):
    def test_edit_build_and_run_actual_native_source(self):
        with TemporaryDirectory() as folder:
            project = create(folder)
            spec = json.loads(project.read_bytes())
            spec.update(dbc=str(Path('tests/runtime/dbc/bus0.dbc').resolve()),
                        message='Intel', signal='Value', gain=2)
            project.write_text(json.dumps(spec))
            first = build(project)
            raw = Path(first['manifest']).read_bytes()
            manifest = DeploymentManifest.parse(raw)
            _, firmware, (descriptor,) = manifest.components[0]
            artifacts = Path(first['manifest']).parent
            config = (artifacts / descriptor).read_bytes()
            self.assertEqual(sha256(config).hexdigest(), descriptor)
            self.assertEqual(config, (artifacts / 'project-config.json').read_bytes())
            descriptor_data = json.loads(config)
            self.assertEqual(descriptor_data['firmware'], 'sha256:' + firmware)
            self.assertEqual(descriptor_data['bindings']['catalog_sha256'], manifest.catalog)
            self.assertEqual(descriptor_data['rx_route']['identifier'], 801)
            self.assertIs(descriptor_data['can_tx'], False)
            self.assertEqual(smoke(first['executable'], '0204000000000000'), 4)
            spec['gain'] = 4
            project.write_text(json.dumps(spec))
            second = build(project)
            self.assertEqual(smoke(second['executable'], '0204000000000000'), 8)
            self.assertNotEqual(first['identity'], second['identity'])
