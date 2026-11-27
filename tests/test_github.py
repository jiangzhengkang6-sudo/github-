import io
import stat
import unittest
import urllib.error
import zipfile
from unittest.mock import patch

from repo_ready.github import MAX_EXPANDED, MAX_FILE, ScanError, fetch, parse_repository, read_archive


def archive(entries):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, 'w', zipfile.ZIP_DEFLATED) as output:
        for path, content in entries.items():
            output.writestr(path, content)
    return stream.getvalue()


class GitHubTests(unittest.TestCase):
    def test_valid_urls(self):
        for url in ('https://github.com/owner/repo', 'https://github.com/owner/repo.git/', ' https://github.com/owner/repo '):
            self.assertEqual(parse_repository(url), ('owner', 'repo'))

    def test_reject_ssrf_and_ambiguous_paths(self):
        bad = ['http://github.com/a/b', 'https://github.com.evil.com/a/b', 'https://github.com@127.0.0.1/a/b',
               'https://github.com:443/a/b', 'https://127.0.0.1/a/b', 'file:///etc/passwd', 'https://github.com/a/b/tree/main',
               'https://github.com/a/b?x=1', 'https://github.com/a/b#fragment', 'https://github.com/a/%2e%2e',
               'https://github.com/a/..', 'https://github.com/a/b/extra', 'https://github.com/a/b\\c', None, {}, '']
        for url in bad:
            with self.subTest(url=url), self.assertRaises(ScanError):
                parse_repository(url)

    def test_read_text_archive_without_extracting(self):
        files, coverage = read_archive(archive({'repo-sha/README.md': '# hello', 'repo-sha/main.py': 'print(1)'}))
        self.assertEqual(files['README.md'], '# hello')
        self.assertTrue(coverage['complete'])
        self.assertEqual(coverage['scannedFiles'], 2)

    def test_bom_utf8(self):
        files, _ = read_archive(archive({'repo-sha/app.py': b'\xef\xbb\xbfprint(1)'}))
        self.assertEqual(files['app.py'], 'print(1)')

    def test_traversal_rejected(self):
        for path in ('repo/../evil.py', '/root/evil.py', 'repo/C:/evil.py', 'repo/..\\evil.py'):
            with self.subTest(path=path), self.assertRaises(ScanError):
                read_archive(archive({path: 'evil'}))

    def test_multiple_roots_rejected(self):
        with self.assertRaises(ScanError):
            read_archive(archive({'a/a.py': 'a', 'b/b.py': 'b'}))

    def test_generated_directories_excluded(self):
        files, coverage = read_archive(archive({'repo/node_modules/lib/index.js': 'x', 'repo/src/a.py': 'a'}))
        self.assertEqual(list(files), ['src/a.py'])
        self.assertEqual(coverage['excludedFiles'], 1)

    def test_binary_resources_out_of_text_scope(self):
        _, coverage = read_archive(archive({'repo/logo.png': b'\x89PNG\0\0'}))
        self.assertTrue(coverage['complete'])
        self.assertEqual(len(coverage['skipped']), 1)

    def test_non_utf8_is_incomplete(self):
        _, coverage = read_archive(archive({'repo/code.py': b'\xff\xfe'}))
        self.assertFalse(coverage['complete'])

    def test_single_file_limit_visible(self):
        files, coverage = read_archive(archive({'repo/big.py': 'a' * (MAX_FILE + 1)}))
        self.assertFalse(files)
        self.assertFalse(coverage['complete'])

    def test_expanded_limit_rejects_bomb(self):
        data = archive({'repo/big.py': b'0' * (MAX_EXPANDED + 1)})
        with self.assertRaises(ScanError) as context:
            read_archive(data)
        self.assertEqual(context.exception.code, 'too_large')

    def test_symlinks_not_followed(self):
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, 'w') as output:
            entry = zipfile.ZipInfo('repo/link.py')
            entry.create_system = 3
            entry.external_attr = (stat.S_IFLNK | 0o777) << 16
            output.writestr(entry, '/etc/passwd')
        files, coverage = read_archive(stream.getvalue())
        self.assertFalse(files)
        self.assertFalse(coverage['complete'])

    def test_invalid_zip(self):
        with self.assertRaises(ScanError):
            read_archive(b'not a zip')

    def test_upstream_host_guard(self):
        with self.assertRaises(ScanError):
            fetch('https://localhost/private', 10)

    def test_upstream_rate_limit_message(self):
        error = urllib.error.HTTPError('https://api.github.com', 429, 'limited', {'Retry-After': '17'}, None)
        with patch('urllib.request.OpenerDirector.open', side_effect=error):
            with self.assertRaises(ScanError) as context:
                fetch('https://api.github.com/repos/a/b', 100)
        self.assertEqual(context.exception.retry_after, 17)
        self.assertEqual(context.exception.status, 429)

    def test_not_found_does_not_leak_response(self):
        error = urllib.error.HTTPError('https://api.github.com', 404, 'sensitive response', {}, None)
        with patch('urllib.request.OpenerDirector.open', side_effect=error):
            with self.assertRaises(ScanError) as context:
                fetch('https://api.github.com/repos/a/b', 100)
        self.assertNotIn('sensitive', str(context.exception))

    def test_auth_header_not_sent_to_archive_host(self):
        class Response(io.BytesIO):
            headers = {}
        with patch('urllib.request.OpenerDirector.open', return_value=Response(b'zip')) as mocked:
            fetch('https://codeload.github.com/a/b/zip/sha', 100, token='private-token')
            self.assertIsNone(mocked.call_args.args[0].get_header('Authorization'))

    def test_download_limit_even_without_content_length(self):
        class Response(io.BytesIO):
            headers = {}
        with patch('urllib.request.OpenerDirector.open', return_value=Response(b'abcde')):
            with self.assertRaises(ScanError):
                fetch('https://api.github.com/test', 4)
