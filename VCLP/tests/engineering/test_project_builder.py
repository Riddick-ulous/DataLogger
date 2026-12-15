import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from engineering.sysadmin.project import build, create, smoke


class ProjectBuilder(unittest.TestCase):
    def test_edit_build_and_run_actual_native_source(self):
        with TemporaryDirectory() as folder:
            project = create(folder)
            spec = json.loads(project.read_bytes())
            spec.update(dbc=str(Path('tests/runtime/dbc/bus0.dbc').resolve()),
                        message='Intel', signal='Value', gain=2)
            project.write_text(json.dumps(spec))
            first = build(project)
            self.assertEqual(smoke(first['executable'], '0204000000000000'), 4)
            spec['gain'] = 4
            project.write_text(json.dumps(spec))
            second = build(project)
            self.assertEqual(smoke(second['executable'], '0204000000000000'), 8)
            self.assertNotEqual(first['identity'], second['identity'])
