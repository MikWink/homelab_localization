import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('update', Path(__file__).resolve().parents[1] / 'deploy/update.py')
update = importlib.util.module_from_spec(spec)
spec.loader.exec_module(update)


class UpdaterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.state_dir = Path(self.tmp.name)
        self.patcher = patch.object(update, 'STATE_DIR', self.state_dir)
        self.patcher.start()
        self.addCleanup(self.patcher.stop)

    def state(self):
        return json.loads((self.state_dir / 'state.json').read_text())

    def test_success_records_image(self):
        with patch.object(update, 'run', side_effect=['', 'sha256:new']), patch.object(update, 'deploy', return_value=True):
            self.assertEqual(update.main(), 0)
        self.assertEqual(self.state(), {'current': 'sha256:new'})

    def test_failed_update_rolls_back_and_is_not_retried(self):
        update.save({'current': 'sha256:old'})
        with patch.object(update, 'run', side_effect=['', 'sha256:new']), patch.object(update, 'deploy', side_effect=[False, True]) as deploy:
            self.assertEqual(update.main(), 1)
            self.assertEqual(deploy.call_args_list[1].args, ('sha256:old',))
        self.assertEqual(self.state(), {'current': 'sha256:old', 'failed': 'sha256:new'})
        with patch.object(update, 'run', side_effect=['', 'sha256:new']), patch.object(update, 'deploy') as deploy:
            self.assertEqual(update.main(), 0)
            deploy.assert_not_called()

    def test_interrupted_update_restores_previous_before_pull(self):
        update.save({'current': 'sha256:old', 'pending': 'sha256:new'})
        with patch.object(update, 'run', side_effect=['', 'sha256:new']), patch.object(update, 'deploy', return_value=True) as deploy:
            self.assertEqual(update.main(), 0)
            deploy.assert_called_once_with('sha256:old')
        self.assertEqual(self.state(), {'current': 'sha256:old', 'failed': 'sha256:new'})

    def test_failed_first_install_removes_container(self):
        with patch.object(update, 'run', side_effect=['', 'sha256:new', '']) as run, patch.object(update, 'deploy', return_value=False):
            self.assertEqual(update.main(), 1)
            self.assertIn('rm', run.call_args.args)
        self.assertEqual(self.state(), {'failed': 'sha256:new'})

    def test_failed_rollback_keeps_pending(self):
        update.save({'current': 'sha256:old', 'pending': 'sha256:new'})
        with patch.object(update, 'deploy', return_value=False), patch.object(update, 'run') as run:
            self.assertEqual(update.main(), 1)
            run.assert_not_called()
        self.assertEqual(self.state()['pending'], 'sha256:new')


if __name__ == '__main__':
    unittest.main()
