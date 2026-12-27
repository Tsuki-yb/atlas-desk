import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import clients
import session_tracking as tracking


class FakeCatalog:
    def __init__(self, root):
        self.root = root
        self.state = {}
        self.ai = {}
        self.stats = {'projects/p': {}, 'work/p': {}}
        self.preferences = {'autoRegister': False}
        self.language = 'zh'
        self.saved = 0
        for key in self.stats:
            (root / key).mkdir(parents=True)

    def row(self, key):
        return dict(path=key, project='P', projectId='stable-p')

    def ignored(self, key):
        return False

    def source(self, key):
        return self.root / key

    def save(self):
        self.saved += 1


class SessionsTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.catalog = FakeCatalog(Path(self.temp.name).resolve())
        self.env = {'CLAUDE_CONFIG_DIR': str(self.catalog.root / 'fake-client')}
        for target, kwargs in [
            ('clients.executable', {'return_value': Path('fake.exe')}),
            ('clients.client_environment', {'side_effect': lambda: dict(self.env)}),
            ('tracking.help_text', {}),
        ]:
            if target == 'tracking.help_text':
                target = 'session_tracking.help_text'
                kwargs = {'side_effect': lambda binary, env, *args:
                          'Usage: codex resume [SESSION_ID] picker' if args
                          else '--session-id <uuid> --resume [value]'}
            mock = patch(target, **kwargs)
            mock.start()
            self.addCleanup(mock.stop)
        console = patch.object(clients.subprocess, 'CREATE_NEW_CONSOLE', 0, create=True)
        console.start()
        self.addCleanup(console.stop)

    def test_claude_exact_after_persistence(self):
        with patch('clients.subprocess.Popen') as popen:
            clients.launch(self.catalog, {'client': 'claude', 'path': 'projects/p'})
            record = next(iter(self.catalog.state[tracking.STATE].values()))
            candidate = record['candidateId']
            cwd = self.catalog.root / 'projects/p'
            file = tracking.claude_directory(cwd, self.env) / (candidate + '.jsonl')
            file.parent.mkdir(parents=True)
            file.write_text('synthetic fixture', encoding='utf-8')
            with patch.dict(os.environ, self.env):
                self.assertEqual(clients.view(self.catalog)['projects']['P']['sessionId'], candidate)
            with patch('session_tracking.continuation', return_value='safe brief'):
                clients.launch(self.catalog, {'client': 'codex', 'path': 'work/p', 'resume': True})
            args = popen.call_args.args[0]
            self.assertEqual(args[1:3], ['--resume', candidate])
            self.assertEqual(popen.call_args.kwargs['cwd'], cwd)

    def test_codex_picker_and_unregistered_root(self):
        with patch('clients.subprocess.Popen') as popen:
            clients.launch(self.catalog, {'client': 'codex', 'path': '.', 'scope': 'workspace'})
            self.assertEqual(clients.view(self.catalog)['locations']['.']['resumeMode'], 'picker')
            clients.launch(self.catalog, {'path': '.', 'scope': 'workspace', 'resume': True})
            self.assertEqual(popen.call_args.args[0], ['fake.exe', 'resume'])

    def test_failed_launch_does_not_record(self):
        with patch('clients.subprocess.Popen', side_effect=OSError):
            with self.assertRaises(OSError):
                clients.launch(self.catalog, {'client': 'codex', 'path': 'projects/p'})
        self.assertNotIn(tracking.STATE, self.catalog.state)

    def test_missing_and_invalid_resume(self):
        for payload in ({'resume': True}, {'resume': 'false'}):
            with self.assertRaises(ValueError):
                clients.command(self.catalog, {'client': 'codex', 'path': 'projects/p', **payload})

    def test_privacy(self):
        with patch('session_tracking.build_progress', return_value={'P': {
                'latest': 'PRIVATE', 'nextStep': 'PRIVATE2', 'stage': '进行中', 'updated': 1}}):
            env = {}
            brief = tracking.continuation(self.catalog, self.catalog.row('projects/p'), env)
            self.assertNotIn('PRIVATE', brief)
            self.assertIn('PRIVATE', env['ATLAS_CONTINUATION_BRIEF'])


if __name__ == '__main__':
    unittest.main()
