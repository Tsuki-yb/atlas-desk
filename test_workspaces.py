"""Portable edition regression checks. All paths are disposable fixtures."""
from pathlib import Path
import json
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from catalog import Catalog
import mcp_integration
import workspaces


class FirstRunTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.root = self.base / '工作区'
        self.data = self.base / 'index'
        self.root.mkdir()
        self.data.mkdir()

    def test_discovery_is_ranked_and_non_mutating(self):
        second = self.base / 'another'
        (second / 'work').mkdir(parents=True)
        (second / 'project').mkdir()
        (self.root / 'work/atlas-registry').mkdir(parents=True)
        (self.data / 'docs').mkdir()
        (self.data / 'tools').mkdir()
        before = set(self.base.rglob('*'))
        found = workspaces.discover([self.data, second, self.root, self.root, self.base / 'offline'])
        self.assertEqual([item['path'] for item in found], [str(self.root), str(second)])
        self.assertTrue(found[0]['registry'])
        self.assertEqual(before, set(self.base.rglob('*')))

    def test_new_workspace_and_existing_tree(self):
        self.assertTrue(workspaces.describe(self.root)['empty'])
        workspaces.open_root(self.root, False)
        self.assertFalse(any(self.root.iterdir()))
        workspaces.open_root(self.root, True)
        self.assertEqual({p.name for p in self.root.iterdir()}, {'work', 'projects', 'deliverables'})
        with self.assertRaises(ValueError):
            workspaces.open_root(self.root, True)
        for path in (Path.cwd().anchor, Path.home(), '', '..', str(self.base / 'absent')):
            with self.assertRaises(ValueError):
                workspaces.open_root(path, False)

    def test_restore_and_missing_volume(self):
        settings = self.data / 'settings.json'
        for value in (None, '{', '{}', '{"root":null}', '{"root":"relative"}',
                      json.dumps({'root':str(self.base / 'disconnected')})):
            if value:
                settings.write_text(value, encoding='utf-8')
            self.assertIsNone(workspaces.restore(self.data))
        settings.write_text(json.dumps(workspaces.location(self.root)), encoding='utf-8')
        self.assertEqual(workspaces.restore(self.data), self.root)

    def test_bundle_exclusion_and_local_mcp(self):
        app = self.root / 'tools/移动软件/AtlasDesk'
        internal = app / '_internal'
        internal.mkdir(parents=True)
        (internal / 'portable.flag').touch()
        helper = internal / 'AtlasDeskMCP.exe'
        (app.parent / 'notes.md').touch()
        with patch.object(sys, 'frozen', True, create=True), patch.object(sys, '_MEIPASS', str(internal), create=True):
            self.assertEqual(workspaces.storage(), app / 'Data')
            with self.assertRaises(ValueError):
                workspaces.describe(app)
            cat = Catalog(self.root, workspaces.storage(), 'zh')
            notes = {'skipped':0}
            self.assertEqual([p.name for p,_ in cat.walk(app.parent,notes)], ['notes.md'])
            self.assertIsNone(mcp_integration.config(cat))
            helper.touch()
            spec = mcp_integration.config(cat, write=True)
            self.assertEqual(spec['command'], helper.as_posix())
            self.assertEqual(spec['args'][:2], ['--workspace', self.root.as_posix()])
            self.assertIn((app/'Data').as_posix(), spec['args'])
            self.assertNotIn('-B', spec['args'])
            config = workspaces.location(self.root)
            config['root'] = str(self.base / 'old' / self.root.name)
            (self.data/'settings.json').write_text(json.dumps(config), encoding='utf-8')
            self.assertEqual(workspaces.restore(self.data), self.root)


if __name__ == '__main__':
    unittest.main()
