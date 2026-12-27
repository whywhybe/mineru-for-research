"""End-to-end catalog tests. Synthetic materials only, no network or permanent caches."""
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import library as l


class Catalog(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.p = self.base / 'project'
        self.lib = self.p / 'literature'
        self.lib.mkdir(parents=True)
        self.cache = self.base / 'cache'
        self.parser = l.parser()
        self.pdf = b'%PDF-1.4\nlocal test fixture'
        self.params = dict(model_version='vlm', enable_formula=True, enable_table=True,
                           language='en', is_ocr=False)
        self.key = l.sha(self.pdf) + '-' + l.sha(json.dumps(self.params, sort_keys=True).encode())[:16]
        self.d = self.cache / 'documents' / self.key
        self.d.mkdir(parents=True)
        self.index = self.lib / 'index.json'
        self.record = dict(cache_id=self.key, title='Research test', other=True)
        self.write_index()
        self.md = 'Result\n![figure](images/fig.png)\n## Corollary\n'.encode()
        self.blocks = [dict(text='Result', page_idx=0), dict(text='Corollary', page_idx=2,
                                                              img_path='images/table.png')]
        self.doc = {'source.pdf': self.pdf, 'mineru_raw/full.md': self.md,
                    'mineru_raw/p_content_list.json': l.canonical(self.blocks),
                    'mineru_raw/images/fig.png': b'fig', 'mineru_raw/images/table.png': b'tab',
                    'mineru_raw/images/equation.png': b'eq', 'mineru_raw/layout.json': b'{}'}
        self.m = dict(schema=1, cache_id=self.key, sha256=l.sha(self.pdf), state='done',
                      parameters=self.params, batch_id='batch', markdown=['mineru_raw/full.md'],
                      structured_json=['mineru_raw/p_content_list.json'])
        self.store()

    def write_index(self):
        self.index.write_bytes(l.canonical(dict(schema=1, documents={self.key: self.record})))

    def store(self):
        self.m['files'] = {}
        for name, data in self.doc.items():
            (self.d / name).parent.mkdir(parents=True, exist_ok=True)
            (self.d / name).write_bytes(data)
            self.m['files'][name.replace('/', '\\')] = l.sha(data)
        self.manifest()

    def manifest(self):
        (self.d / 'manifest.json').write_bytes(l.canonical(self.m))

    def runlib(self, *cmd, project=None):
        a = self.parser.parse_args(['--project', str(project or self.p),
                                    '--cache-root', str(self.cache), *cmd])
        return a.handler(a)

    def test_plan_notes_and_readonly(self):
        (self.lib / 'notes').mkdir()
        (self.lib / 'notes/a.md').write_text(self.key + ' ' + self.key[:40])
        before = {p: p.stat().st_mtime_ns for p in self.base.rglob('*')}
        self.assertEqual(self.runlib('plan')['items'][0]['notes'], ['notes/a.md'])
        self.assertTrue(self.runlib('lookup', 'research')['matches'][0]['markdown'])
        self.assertEqual(before, {p: p.stat().st_mtime_ns for p in self.base.rglob('*')})

    def test_reader_real_registration(self):
        import reader
        with patch.object(reader, 'api', side_effect=AssertionError()), \
                patch.object(reader, 'get_token', side_effect=AssertionError()), \
                patch.object(sys, 'argv', ['reader.py', '--resume', self.key,
                                           '--project', str(self.p), '--cache-root', str(self.cache)]):
            with contextlib.redirect_stdout(io.StringIO()) as stream:
                reader.main()
        res = json.loads(stream.getvalue())
        self.assertEqual(res['state'], 'done')
        self.assertIn(res['library']['entry'], l.load_db(self.lib)['entries'])

    def test_copy_offline_and_incremental(self):
        readme = self.lib / 'README.md'
        readme.write_bytes(b'manual')
        report = self.runlib('import', '--pdf-start', '14', '--print-start', '1')
        self.assertEqual(report['catalog'], 'CATALOG.md')
        self.assertEqual(readme.read_bytes(), b'manual')
        row = report['items'][0]
        self.assertEqual(row['files'], 4)
        eid = row['entry']
        snapshot = (self.lib / 'library.json').read_bytes()
        self.assertEqual(self.runlib('import', '--pdf-start', '14', '--print-start', '1')['items'][0]['action'], 'reuse')
        self.assertEqual((self.lib / 'library.json').read_bytes(), snapshot)
        self.cache.rename(self.base / 'offline')
        r = self.runlib('read', eid, '--page', '3')['items'][0]
        self.assertEqual((r['mapped_pdf_page'], r['mapped_print_page']), (16, 3))
        self.assertIn('not verified', r['page_mapping'])
        self.assertEqual(self.runlib('read', eid, '--block', '0')['items'][0]['text'], 'Result')
        self.assertTrue(l.read_json(self.index)['documents'][self.key]['other'])
        self.assertTrue(self.runlib('search', 'Corollary')['results'])

    def test_in_place_and_portable(self):
        self.record['local_directory'] = 'textbook/book'
        self.write_index()
        (self.p/'textbook').mkdir()
        self.d.rename(self.p/'textbook/book')
        row = self.runlib('import')['items'][0]
        self.assertEqual(row['action'], 'link')
        e = l.load_db(self.lib)['entries'][row['entry']]
        self.assertFalse((self.lib/e['dir']/'full.md').exists())
        self.assertEqual(self.runlib('read', row['entry'], '--lines', '1')['items'][0]['text'], 'Result')
        out = self.base / 'portable'
        self.runlib('export', str(out), '--portable')
        self.assertEqual(self.runlib('verify', project=out)['files'], 4)
        self.assertNotIn('textbook/book', (out/'literature/library.json').read_text('utf-8'))

    def test_bad_identity_cache_and_traversal(self):
        orig = dict(self.m)
        for bad in [dict(files={}), dict(parameters={}), dict(cache_id='other'), dict(state='submitted'),
                    dict(files={'../x': '1'*64}), dict(files={'D:/escaped': '0'*64}),
                    dict(files={'a/b': '1'*64, 'a\\b': '1'*64})]:
            self.m = {**orig, **bad}
            self.manifest()
            self.assertTrue(self.runlib('plan')['gaps'])
        self.m = orig
        self.manifest()
        (self.d/'mineru_raw/full.md').write_bytes(b'bad')
        self.assertTrue(self.runlib('plan')['gaps'])
        for path in ['../x', '/root', 'c:/x', 'nul', 'a/../b', 'a:b', '\\\\server\\foo']:
            with self.assertRaises(ValueError):
                l.safe(self.lib, path)

    def test_no_broken_reading_copy(self):
        self.doc.pop('mineru_raw/images/table.png')
        self.store()
        self.assertTrue(self.runlib('import')['gaps'])
        self.assertFalse(l.load_db(self.lib)['entries'])

    def test_interrupted_catalog_and_reuse(self):
        with patch.object(l, 'atomic', side_effect=OSError('full disk')):
            with self.assertRaises(OSError):
                self.runlib('import')
        self.assertFalse(l.load_db(self.lib)['entries'])
        self.assertEqual(len(self.runlib('import')['items']), 1)
        self.assertEqual(len(list(self.lib.rglob('source.json'))), 1)

    def test_reference_and_archive_from_zip(self):
        self.doc.pop('source.pdf')
        archive = self.d/'result.zip'
        with zipfile.ZipFile(archive, 'w') as z:
            z.writestr('raw/original.pdf', self.pdf)
        self.doc['result.zip'] = archive.read_bytes()
        self.m['original'] = {'zip_member': 'raw/original.pdf'}
        self.store()
        ref = self.runlib('import', '--mode', 'reference')['items'][0]
        self.assertEqual(ref['files'], 0)
        row = self.runlib('import', '--mode', 'archive')['items'][0]
        e = l.load_db(self.lib)['entries'][row['entry']]
        self.assertEqual(l.checked(self.lib,e,e['original']).read_bytes(), self.pdf)
        self.assertIn('images/equation.png', e['files'])
        evidence = self.runlib('record', row['entry'], '--question', 'Definition', '--finding', 'Found',
                               '--block', '1', '--verify-original', '--original-page', '3')
        self.assertTrue(evidence['record']['original']['verified'])

    def test_revisions_and_evidence(self):
        row = self.runlib('import', '--work', 'paper')['items'][0]
        self.runlib('alias', 'paper', 'local alias')
        self.runlib('collection', 'set', 'example', 'paper')
        self.runlib('record', row['entry'], '--question', 'Scope', '--pending', 'proof',
                    '--collection', 'example', '--line', '1')
        self.doc['mineru_raw/full.md'] += b'New content\n'
        self.store()
        row2 = self.runlib('import', '--work', 'paper')['items'][0]
        self.assertNotEqual(row['entry'], row2['entry'])
        self.assertEqual(len(self.runlib('lookup', 'local alias')['matches']), 2)
        history = self.runlib('history', '--work', 'paper', '--pending')
        self.assertEqual(history['results'][0]['warnings'][0]['type'], 'newer-revision')
        self.assertTrue(history['resume'])

    def test_native_zotero_and_fts(self):
        src = self.base / 'data.csv'
        src.write_text('id,value\n1,"alpha\nbeta"\n', encoding='utf-8')
        r = self.runlib('add', str(src), '--work', 'demo', '--role', 'supplement')
        z = self.base / 'zotero.json'
        z.write_bytes(l.canonical([{'id':'MYKEY123','title':'Example','DOI':'10.1234/test'}]))
        self.runlib('zotero', str(z), '--key', 'MYKEY123', '--work', 'demo')
        self.assertIn('MYKEY123', l.load_db(self.lib)['works']['demo']['zotero'])
        body = self.runlib('read',r['entry'],'--block','1')['items'][0]
        self.assertTrue(self.runlib('read', r['entry'], '--locator', body['locator'])['items'])
        self.runlib('reindex')
        self.assertTrue(self.runlib('search', 'alpha')['results'])
        self.assertFalse(self.runlib('reindex')['issues'])

    def test_checked_code_and_evidence_roundtrip(self):
        src = self.base / 'run.py'
        src.write_bytes(b'def run():\n    return 12\n')
        item = self.runlib('add', str(src), '--work', 'pilot', '--role', 'code',
                           '--commit', 'abcde12', '--code-path', 'src/run.py')
        eid = item['entry']
        self.runlib('collection', 'set', 'cohort', 'pilot')
        self.runlib('record', eid, '--question', 'pilot', '--finding', '12', '--pending', 'replicate',
                    '--collection', 'cohort', '--verify-original', '--original-location', 'line 2',
                    '--block', '1')
        out = self.base / 'portable'
        self.runlib('export', str(out), '--portable', '--originals', '--with-evidence')
        self.assertFalse(self.runlib('verify', project=out)['missing'])
        self.assertEqual(self.runlib('history', '--work', 'pilot', project=out),
                         self.runlib('history', '--work', 'pilot'))
        copy = l.load_db(out/'literature')['entries'][eid]
        self.assertEqual(copy['code']['commit'], 'abcde12')
        self.assertFalse(copy['code']['commit_verified'])
        self.assertEqual(copy['original'], 'original.bin')
        self.assertEqual(copy['original_format'], 'py')
        self.assertEqual(self.runlib('read', eid, '--locator', 'line 2', project=out)['items'][0]['text'],
                         '    return 12')

    def test_stable_work_after_title_edit_and_new_version(self):
        item = self.runlib('import', '--work', 'model', '--version', 'preprint')['items'][0]
        self.runlib('describe', 'model', '--title', 'Updated', '--citation-key', 'Study2026',
                    '--doi', '10.1234/demo')
        self.assertEqual(self.runlib('lookup', 'Study2026')['matches'][0]['entry'], item['entry'])
        self.assertEqual(self.runlib('lookup', '10.1234/demo')['matches'][0]['title'], 'Updated')
        self.runlib('import', '--work', 'model', '--version', 'published')
        self.assertEqual(len(self.runlib('lookup', 'Updated')['matches']), 2)
        with self.assertRaises(ValueError):
            self.runlib('read', 'model')

    def test_missing_project_copy_reports_gap_and_legacy_match(self):
        eid = self.runlib('import')['items'][0]['entry']
        entry = l.load_db(self.lib)['entries'][eid]
        l.checked(self.lib,entry,'full.md').unlink()
        candidates = self.runlib('lookup', self.key)['matches']
        self.assertIn('gap', candidates[0])
        self.assertEqual(Path(candidates[1]['markdown']), self.d/'mineru_raw/full.md')

    def test_lightweight_entry(self):
        root = Path(__file__).resolve().parents[1]
        self.assertLessEqual((root/'SKILL.md').stat().st_size, 5120)
        self.assertLess(sum(p.stat().st_size for p in root.rglob('*')
                            if p.is_file() and '__pycache__' not in p.parts and p.name != 'config.json'), 1024**2)
