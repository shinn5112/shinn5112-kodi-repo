import functools
import hashlib
import http.server
import os
from pathlib import Path
import shutil
import ssl
import stat
import subprocess
import sys
import tempfile
import threading
import unittest
import xml.etree.ElementTree as ET
import zipfile


ROOT = Path(__file__).resolve().parents[1]


class Handler(http.server.SimpleHTTPRequestHandler):
    def do_GET(self):
        if self.path == '/insecure.zip':
            self.send_response(302)
            self.send_header('Location', 'http://localhost/insecure.zip')
            self.end_headers()
        elif self.path == '/redirect.zip':
            self.send_response(302)
            self.send_header('Location', '/addon.zip')
            self.end_headers()
        else:
            super().do_GET()

    def log_message(self, format, *args):
        pass


@unittest.skipUnless(shutil.which('openssl'), 'openssl is required for HTTPS tests')
class ZipSourcesTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.output = self.root / 'output'
        self.output.mkdir()
        cert, key = self.root / 'cert.pem', self.root / 'key.pem'
        subprocess.run(
            ['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes',
             '-keyout', str(key), '-out', str(cert), '-days', '1',
             '-subj', '/CN=localhost', '-addext', 'subjectAltName=DNS:localhost'],
            check=True, capture_output=True)
        server = http.server.ThreadingHTTPServer(
            ('127.0.0.1', 0), functools.partial(Handler, directory=str(self.root)))
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(cert, key)
        server.socket = context.wrap_socket(server.socket, server_side=True)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        def stop_server():
            server.shutdown()
            thread.join()
            server.server_close()
        self.addCleanup(stop_server)
        self.base = 'https://localhost:{}'.format(server.server_port)
        self.env = os.environ.copy()
        self.env['SSL_CERT_FILE'] = str(cert)

    def make_zip(self, name, addon_id, extension, root=None):
        path = self.root / name
        root = addon_id if root is None else root
        with zipfile.ZipFile(path, 'w') as archive:
            archive.writestr(root + '/addon.xml',
                             '<addon id="{}" version="1.0.0">'
                             '<extension point="{}"/>'
                             '<extension point="xbmc.addon.metadata"><assets>'
                             '<icon>resources/icon.png</icon></assets></extension>'
                             '</addon>'.format(addon_id, extension))
            archive.writestr(root + '/resources/icon.png', b'icon')
        return path

    def run_builder(self, *args):
        return subprocess.run(
            [sys.executable, str(ROOT / 'scripts/create_repository.py'),
             '--datadir', str(self.output), *map(str, args)],
            text=True, capture_output=True, env=self.env)

    def test_https_zip_addon_and_repository_with_assets(self):
        first = self.make_zip('addon.zip', 'plugin.video.example', 'xbmc.python.pluginsource')
        second = self.make_zip('repository.zip', 'repository.example', 'xbmc.addon.repository')
        result = self.run_builder(self.base + '/redirect.zip',
                                  '--repository-source', self.base + '/repository.zip')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual([a.get('id') for a in ET.parse(self.output / 'addons.xml').getroot()],
                         ['plugin.video.example', 'repository.example'])
        for addon_id, original in [('plugin.video.example', first), ('repository.example', second)]:
            folder = self.output / addon_id
            archive = folder / (addon_id + '-1.0.0.zip')
            self.assertEqual(archive.read_bytes(), original.read_bytes())
            self.assertEqual((folder / 'resources/icon.png').read_bytes(), b'icon')
            self.assertEqual(Path(str(archive) + '.md5').read_text().split()[0],
                             hashlib.md5(original.read_bytes()).hexdigest())
        result = self.run_builder(self.base + '/addon.zip?download=1')
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_invalid_downloads_fail_without_catalog_change(self):
        catalog = self.output / 'addons.xml'
        catalog.write_text('unchanged', encoding='utf-8')
        self.make_zip('wrong.zip', 'repository.example', 'xbmc.addon.repository', 'wrong')
        self.make_zip('plugin.zip', 'plugin.video.example', 'xbmc.python.pluginsource')
        self.make_zip('traversal.zip', 'repository.example', 'xbmc.addon.repository')
        with zipfile.ZipFile(self.root / 'traversal.zip', 'a') as archive:
            archive.writestr('repository.example/../escape', 'invalid')
        self.make_zip('link.zip', 'repository.example', 'xbmc.addon.repository')
        link = zipfile.ZipInfo('repository.example/link')
        link.create_system = 3
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        with zipfile.ZipFile(self.root / 'link.zip', 'a') as archive:
            archive.writestr(link, 'target')
        (self.root / 'invalid.zip').write_bytes(b'not a zip')
        for url in (self.base + '/insecure.zip', self.base + '/missing.zip',
                    self.base + '/wrong.zip', self.base + '/invalid.zip',
                    self.base + '/traversal.zip', self.base + '/link.zip',
                    'http://localhost/example.zip'):
            with self.subTest(url=url):
                result = self.run_builder(url)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(catalog.read_text(), 'unchanged')
        result = self.run_builder('--repository-source', self.base + '/plugin.zip')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Repository source is not a Kodi repository add-on', result.stderr)
        self.assertEqual(catalog.read_text(), 'unchanged')

    def test_manual_selective_zip_build_preserves_other_entries(self):
        self.make_zip('first.zip', 'repository.first', 'xbmc.addon.repository')
        self.make_zip('second.zip', 'repository.second', 'xbmc.addon.repository')
        first = self.base + '/first.zip'
        second = self.base + '/second.zip'
        result = self.run_builder('--repository-source', first, '--repository-source', second)
        self.assertEqual(result.returncode, 0, result.stderr)
        untouched = self.output / 'repository.second/repository.second-1.0.0.zip'
        before = untouched.read_bytes()
        self.make_zip('first.zip', 'repository.first', 'xbmc.addon.repository')
        env = dict(self.env, GITHUB_EVENT_NAME='workflow_dispatch',
                   SELECTED_REPOSITORIES=first, REPOSITORY_SOURCES=first + '\n' + second,
                   ADDON_SOURCES='https://github.com/owner/not-fetched.git')
        result = subprocess.run([sys.executable, str(ROOT / 'scripts/build_repository.py')],
                                cwd=self.output, env=env, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(ET.parse(self.output / 'addons.xml').getroot()), 2)
        self.assertEqual(untouched.read_bytes(), before)


if __name__ == '__main__':
    unittest.main()
