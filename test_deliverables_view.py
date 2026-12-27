import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import deliverables_view as results


class FakeCatalog:
    def __init__(self, root):
        self.root = root
        self.state = {}
        self.stats = {}
        self.rows = {}
        self.shelf = []

    def source(self, key):
        return self.root / key

    def row(self, key):
        return self.rows[key]

    def save(self):
        pass

    def view(self):
        return {'results': results.view(self, list(self.rows.values()), self.shelf)}

    def add(self, path, content):
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding='utf-8')
        row = self.rows.setdefault('work/project', dict(
            project='项目', projectId='project', source='ai', artifacts=[]))
        self.stats['work/project'] = {}
        row['artifacts'].append(dict(path=path, title=target.name, canOpen=True, isFile=True))


class ResultsTest(unittest.TestCase):
    def test_grouping_and_review(self):
        with tempfile.TemporaryDirectory() as folder:
            catalog = FakeCatalog(Path(folder))
            catalog.add('deliverables/a/report.pdf', 'report')
            catalog.add('deliverables/b/copy.pdf', 'report')
            catalog.add('deliverables/b/other.pdf', 'unrelated')
            catalog.add('work/project/cache.tmp', 'temporary')
            catalog.shelf = [dict(project='旧名称', projectId='project', base='S', modified=1,
                                  artifacts=[dict(key='@shelf/report', path='40_项目归档/a/report.pdf',
                                                  display='archives/a/report.pdf',
                                                  title='report.pdf', isFile=True, canOpen=True)])]
            view = catalog.view()['results']
            self.assertEqual(len(view['all']), 2)
            self.assertEqual(view['pending'], [])
            group = next(item for item in view['all'] if item['versionCount'] == 3)
            self.assertEqual(group['project'], '项目')
            self.assertFalse(group['primary']['archived'])
            key = group['key']

            catalog.add('deliverables/c/report.pdf', 'new revision')
            pending = catalog.view()['results']['pending']
            self.assertEqual([item['key'] for item in pending], [key])
            with patch.object(results, 'load_shelf', return_value=catalog.shelf):
                def review(action, **extra):
                    return results.review(catalog, dict(key=key, action=action, **extra))['results']

                self.assertEqual(review('later')['pending'], [])
                self.assertEqual(review('restore')['pending'][0]['key'], key)
                self.assertEqual(review('accept')['pending'], [])
                final = review('primary', versionKey='@shelf/report')
                self.assertEqual(next(item for item in final['all'] if item['key'] == key)['primaryKey'],
                                 '@shelf/report')
                with self.assertRaises(ValueError):
                    review('primary', versionKey='invalid')
            (catalog.root / 'deliverables/c/report.pdf').write_text('changed', encoding='utf-8')
            self.assertEqual(catalog.view()['results']['pending'][0]['key'], key)


if __name__ == '__main__':
    unittest.main()
