"""Offline tests for saved-batch continuation and CLI library registration."""
import argparse
import contextlib
import io
import json
from pathlib import Path
import shutil
import sys
import tempfile
import types
import unittest
from unittest.mock import Mock, patch
import zipfile

import reader


class ResumeTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enter(tempfile.TemporaryDirectory())).resolve()
        self.root = self.base / 'cache'
        self.project = self.base / 'project'
        self.source = self.base / 'paper.pdf'
        self.source.write_bytes(b'%PDF-1.4\nresume fixture')
        self.sha = reader.digest(self.source)
        self.params = {'model_version': 'vlm', 'enable_formula': True, 'enable_table': True,
                       'language': 'en', 'is_ocr': False}
        self.key = reader.cache_key(self.sha, self.params)
        self.folder = self.root / 'documents' / self.key
        self.manifest = self.folder / 'manifest.json'
        self.archive = self.base / 'fixture.zip'
        with zipfile.ZipFile(self.archive, 'w') as z:
            z.writestr('full.md', '# Fixture')
            z.writestr('fixture_content_list.json', '[]')
            z.write(self.source, 'fixture.pdf')
        self.api = self.enter(patch.object(reader, 'api', side_effect=AssertionError('unexpected API call')))
        self.token = self.enter(patch.object(reader, 'get_token', return_value='fixture-token'))
        self.get = self.enter(patch.object(reader.requests, 'get', side_effect=AssertionError('unexpected GET')))
        self.put = self.enter(patch.object(reader.requests, 'put', side_effect=AssertionError('unexpected PUT')))
        self.download = self.enter(patch.object(reader, 'download', side_effect=self.download_zip))

    def enter(self, manager):
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        return stack.enter_context(manager)

    def saved(self, state='submitted', **changes):
        self.folder.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(self.source, self.folder / 'source.pdf')
        manifest = {'schema': 1, 'cache_id': self.key, 'sha256': self.sha, 'parameters': self.params,
                    'state': state, 'batch_id': 'saved-batch', 'source_kind': 'local',
                    'local_source': str(self.source)}
        reader.save(self.manifest, manifest | changes)

    def args(self, **changes):
        options = {'source': None, 'resume': self.key, 'cache_root': self.root,
                   'wait': 0, 'project': None, 'title': '', 'language': 'en', 'ocr': False}
        return argparse.Namespace(**(options | changes))

    def download_zip(self, url, destination, limit):
        self.assertEqual(url, 'https://storage.example/result.zip')
        return shutil.copyfile(self.archive, destination)

    def remote(self, state, *, key=None):
        self.api.side_effect = None
        self.api.return_value = {'extract_result': [
            {'state': state, 'data_id': self.key if key is None else key,
             'full_zip_url': 'https://storage.example/result.zip'},
        ]}

    def cli(self, *extras):
        argv = ['reader.py', '--cache-root', str(self.root), '--project', str(self.project),
                '--title', 'Fixture', '--wait', '0', *extras]
        with patch.object(sys, 'argv', argv), patch('sys.stdout', new_callable=io.StringIO) as captured:
            reader.main()
        return json.loads(captured.getvalue())

    def assert_no_remote_calls(self):
        self.token.assert_not_called()
        self.api.assert_not_called()
        self.download.assert_not_called()
        self.get.assert_not_called()
        self.put.assert_not_called()

    def test_resume_pending_only_queries_saved_batch(self):
        self.saved(local_source='https://origin.example/old.pdf')
        self.source.unlink()
        self.remote('pending')
        result = reader.ingest(self.args())
        self.assertEqual(result['state'], 'pending')
        self.assertEqual(result['resume'], f'--resume {self.key}')
        self.api.assert_called_once_with('GET', '/extract-results/batch/saved-batch', 'fixture-token')
        self.download.assert_not_called()
        self.get.assert_not_called()
        self.put.assert_not_called()

    def test_resume_downloads_result_without_probing_external_original(self):
        self.saved('upload_unknown')
        self.remote('done')
        verify = reader.same_original

        def cache_only(path, sha):
            self.assertTrue(path.is_relative_to(self.folder), path)
            return verify(path, sha)

        with patch.object(reader, 'same_original', side_effect=cache_only):
            result = reader.ingest(self.args())
        self.assertEqual(result['state'], 'done')
        self.assertEqual(reader.digest(Path(result['original_pdf'])), self.sha)
        self.api.assert_called_once_with('GET', '/extract-results/batch/saved-batch', 'fixture-token')
        self.download.assert_called_once()
        self.get.assert_not_called()
        self.put.assert_not_called()

    def test_resume_of_done_cache_restores_original_from_zip_offline(self):
        self.saved()
        self.remote('done')
        before = reader.ingest(self.args(resume=None, source=str(self.source)))
        self.assertEqual(Path(before['original_pdf']), self.source)
        self.source.unlink()
        for mock in (self.token, self.api, self.download):
            mock.reset_mock()
        after = reader.ingest(self.args())
        self.assertEqual(Path(after['original_pdf']), self.folder / 'restored-original.pdf')
        self.assertEqual(reader.digest(Path(after['original_pdf'])), self.sha)
        self.assert_no_remote_calls()

    def test_redownload_without_matching_manifest_cannot_prepare_or_submit(self):
        options = {'resume': None, 'source': str(self.source), 'redownload_result': True}
        with self.assertRaisesRegex(reader.DiagnosticError, 'No matching saved batch'):
            reader.ingest(self.args(**options))
        self.assertFalse(self.folder.exists())
        self.saved()
        with self.assertRaisesRegex(reader.DiagnosticError, 'No matching saved batch'):
            reader.ingest(self.args(**options, ocr=True))
        self.source.write_bytes(b'%PDF-1.4\ndifferent fixture')
        with self.assertRaisesRegex(reader.DiagnosticError, 'No matching saved batch'):
            reader.ingest(self.args(**options))
        self.assertEqual(list((self.root / 'documents').iterdir()), [self.folder])
        self.assert_no_remote_calls()

    def test_resume_and_redownload_reject_invalid_identity_or_batch_before_network(self):
        for changes in ({'parameters': self.params | {'language': 'ch'}}, {'sha256': '0' * 64},
                        {'cache_id': 'mismatch'}, {'batch_id': '../invalid'}, {'batch_id': None}):
            with self.subTest(changes=changes):
                self.saved('prepared', **changes)
                with self.assertRaises(reader.DiagnosticError):
                    reader.ingest(self.args())
                with self.assertRaises(reader.DiagnosticError):
                    reader.ingest(self.args(resume=None, source=str(self.source), redownload_result=True))
        self.assert_no_remote_calls()

    def test_resume_rejects_missing_invalid_and_failed_cache_without_network(self):
        for key in ('../escape', self.key):
            with self.subTest(key=key), self.assertRaises(reader.DiagnosticError):
                reader.ingest(self.args(resume=key))
        self.assertFalse(self.folder.exists())
        self.saved('failed')
        with self.assertRaisesRegex(reader.DiagnosticError, 'Previous MinerU task failed'):
            reader.ingest(self.args())
        self.assert_no_remote_calls()

    def test_remote_mismatch_preserves_cached_zip(self):
        self.saved()
        result_zip = self.folder / 'result.zip'
        result_zip.write_bytes(b'keep this ZIP')
        self.remote('done', key='a-different-task')
        with self.assertRaisesRegex(reader.DiagnosticError, 'No matching task result'):
            reader.ingest(self.args(redownload_result=True))
        self.assertEqual(result_zip.read_bytes(), b'keep this ZIP')
        self.api.assert_called_once()
        self.download.assert_not_called()
        self.put.assert_not_called()

    def test_resume_redownload_preserves_previous_zip(self):
        self.saved()
        (self.folder / 'result.zip').write_bytes(b'keep this ZIP')
        self.remote('done')
        result = reader.ingest(self.args(redownload_result=True))
        self.assertEqual(result['state'], 'done')
        preserved, = (self.folder / 'artifacts').glob('result-*.zip')
        self.assertEqual(preserved.read_bytes(), b'keep this ZIP')
        self.api.assert_called_once_with('GET', '/extract-results/batch/saved-batch', 'fixture-token')
        self.download.assert_called_once()
        self.put.assert_not_called()

    def test_completed_manifest_rejects_escaping_file_paths(self):
        self.saved()
        self.remote('done')
        reader.ingest(self.args())
        manifest = reader.read(self.manifest)
        outside = self.folder.parent / 'outside.md'
        outside.write_text('outside', encoding='utf-8')
        manifest['files']['../outside.md'] = reader.digest(outside)
        reader.save(self.manifest, manifest)
        for mock in (self.token, self.api, self.download):
            mock.reset_mock()
        with self.assertRaisesRegex(RuntimeError, 'Unsafe cache path'):
            reader.ingest(self.args())
        self.assertEqual(outside.read_text(encoding='utf-8'), 'outside')
        self.assert_no_remote_calls()

    def test_cli_registers_fresh_and_reused_result_after_index_and_locks(self):
        self.saved()
        self.remote('done')

        def register(project, root, key, title):
            self.assertIsNone(reader.diag.CURRENT.get())
            self.assertFalse((root / 'locks' / (key + '.lock')).exists())
            self.assertFalse((project / 'literature' / '.index.lock').exists())
            self.assertEqual(reader.read(self.manifest)['state'], 'done')
            index = reader.read(project / 'literature' / 'index.json')
            self.assertEqual(index['documents'][key]['title'], title)
            return {'cache_id': key}

        library = types.ModuleType('library')
        library.register_pdf = Mock(side_effect=register)
        with patch.dict(sys.modules, {'library': library}):
            for _ in range(2):
                result = self.cli('--resume', self.key)
                self.assertEqual(result['library'], {'cache_id': self.key})
        self.assertEqual(library.register_pdf.call_count, 2)
        library.register_pdf.assert_called_with(self.project.resolve(), self.root.resolve(), self.key, 'Fixture')
        self.api.assert_called_once()
        self.download.assert_called_once()
        self.put.assert_not_called()

    def test_cli_library_error_preserves_completion_and_reference_only_skips_registration(self):
        self.saved()
        self.remote('done')
        library = types.ModuleType('library')
        library.register_pdf = Mock(side_effect=ValueError('private registration details'))
        with patch.dict(sys.modules, {'library': library}):
            failed = self.cli('--resume', self.key)
            reference = self.cli('--resume', self.key, '--reference-only')
        self.assertEqual(failed['state'], 'done')
        self.assertEqual(failed['library_error']['category'], 'LIBRARY_REGISTRATION_FAILED')
        self.assertNotIn('private registration details', json.dumps(failed))
        self.assertEqual(reference['state'], 'done')
        self.assertNotIn('library_error', reference)
        self.assertNotIn('library', reference)
        library.register_pdf.assert_called_once()
        self.assertTrue((self.project / 'literature' / 'index.json').is_file())

    def test_cli_pending_does_not_load_or_register_project_library(self):
        self.saved()
        self.remote('pending')
        with patch.dict(sys.modules, {'library': None}):
            result = self.cli('--resume', self.key)
        self.assertEqual(result['state'], 'pending')
        self.assertNotIn('library', result)
        self.assertNotIn('library_error', result)
        self.assertFalse(self.project.exists())

    def test_subcommand_accepts_resolved_global_paths_and_uses_value_error(self):
        parser = argparse.ArgumentParser()
        parser.set_defaults(project=self.project, cache_root=self.root)
        reader.add_commands(parser.add_subparsers())
        args = parser.parse_args(['resume', self.key, '--wait', '0'])
        with self.assertRaisesRegex(ValueError, 'No saved batch'):
            args.handler(args)
        self.assert_no_remote_calls()
        self.saved()
        self.remote('pending')
        self.assertEqual(args.handler(args)['state'], 'pending')
        self.api.assert_called_once_with('GET', '/extract-results/batch/saved-batch', 'fixture-token')
        self.download.assert_not_called()
        self.put.assert_not_called()


if __name__ == '__main__':
    unittest.main()
