from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from ci.run_support import source_identity


class SourceIdentityTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.top = Path(folder.name)
        self.root = self.top / 'VCLP'
        self.root.mkdir()
        self.path = self.root / 'sample.py'
        self.path.write_text('pass\n')
        (self.top / 'outside').write_text('tracked\n')
        self.git('init', '-q')
        self.git('add', '.')
        self.git('-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid', 'commit', '-qm', 'fixture')

    def git(self, *args):
        return subprocess.check_output(['git', *args], cwd=self.top, stderr=subprocess.STDOUT)

    def test_clean_and_expected_commit(self):
        result = source_identity(self.root)
        self.assertEqual(result['mode'], 'git')
        self.assertEqual(result['commit'], self.git('rev-parse', 'HEAD').decode().strip())
        self.assertIn('declared_commit_mismatch', source_identity(self.root, '0'*40)['reasons'])

    def test_dirty_outside_scope(self):
        (self.top / 'outside').write_text('changed')
        self.assertIn('working_tree_changes', source_identity(self.root)['reasons'])

    def test_assume_unchanged(self):
        self.git('update-index', '--assume-unchanged', 'VCLP/sample.py')
        self.path.write_text('changed')
        self.assertIn('nonordinary_index_flags', source_identity(self.root)['reasons'])

    def test_skip_worktree_and_missing(self):
        self.git('update-index', '--skip-worktree', 'VCLP/sample.py')
        self.path.unlink()
        reasons = source_identity(self.root)['reasons']
        self.assertIn('nonordinary_index_flags', reasons)
        self.assertIn('missing_tracked_path', reasons)

    def test_sparse_and_partial(self):
        self.git('config', 'core.sparseCheckout', 'true')
        self.git('config', 'remote.origin.promisor', 'true')
        reasons = source_identity(self.root)['reasons']
        self.assertIn('sparse_checkout', reasons)
        self.assertIn('partial_clone', reasons)

    def test_wrong_root_and_materialization(self):
        self.assertEqual(source_identity(self.top)['mode'], 'git_unqualified')
        with TemporaryDirectory() as folder:
            self.assertEqual(source_identity(Path(folder))['mode'], 'materialized_files')
