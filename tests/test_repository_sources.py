import hashlib
import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zipfile


SCRIPT = Path(__file__).resolve().parents[1] / 'scripts' / 'create_repository.py'
BUILD_SCRIPT = SCRIPT.with_name('build_repository.py')


class RepositorySourcesTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.output = self.root / 'output'
        self.output.mkdir()

    def make_source(self, addon_id, extension):
        source = self.root / addon_id
        source.mkdir()
        (source / 'addon.xml').write_text(
            '<addon id="{}" version="1.0.0" name="Test" provider-name="Test">'
            '<extension point="{}"/></addon>'.format(addon_id, extension),
            encoding='utf-8')
        return source

    def run_builder(self, *args):
        return subprocess.run(
            [sys.executable, str(SCRIPT), '--datadir', str(self.output), *map(str, args)],
            text=True, capture_output=True)

    def test_publishes_multiple_repositories_alongside_regular_addon(self):
        addon = self.make_source('plugin.video.example', 'xbmc.python.pluginsource')
        first = self.make_source('repository.first', 'xbmc.addon.repository')
        second = self.make_source('repository.second', 'xbmc.addon.repository')
        result = self.run_builder(
            '--no-parallel', addon, '--repository-source', first,
            '--repository-source', second)
        self.assertEqual(result.returncode, 0, result.stderr)

        catalog = self.output / 'addons.xml'
        self.assertEqual(
            [element.get('id') for element in ET.parse(catalog).getroot()],
            ['plugin.video.example', 'repository.first', 'repository.second'])
        for addon_id in ('plugin.video.example', 'repository.first', 'repository.second'):
            archive = self.output / addon_id / '{}-1.0.0.zip'.format(addon_id)
            with zipfile.ZipFile(archive) as zipped:
                self.assertIn('{}/addon.xml'.format(addon_id), zipped.namelist())
            expected = hashlib.md5(archive.read_bytes()).hexdigest()
            self.assertEqual(Path(str(archive) + '.md5').read_text().split()[0], expected)
        self.assertEqual(
            (self.output / 'addons.xml.md5').read_text().split()[0],
            hashlib.md5(catalog.read_bytes()).hexdigest())

    def test_rejects_non_repository_source_without_replacing_catalog(self):
        addon = self.make_source('plugin.video.example', 'xbmc.python.pluginsource')
        catalog = self.output / 'addons.xml'
        catalog.write_text('existing catalog', encoding='utf-8')
        result = self.run_builder('--repository-source', addon)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Repository source is not a Kodi repository add-on', result.stderr)
        self.assertEqual(catalog.read_text(encoding='utf-8'), 'existing catalog')

    def test_original_addon_arguments_still_work(self):
        addon = self.make_source('plugin.video.example', 'xbmc.python.pluginsource')
        result = self.run_builder(addon)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(ET.parse(self.output / 'addons.xml').getroot()[0].get('id'),
                         'plugin.video.example')

    def test_update_preserves_unselected_addons_and_adds_new_sources(self):
        first = self.make_source('plugin.video.first', 'xbmc.python.pluginsource')
        second = self.make_source('repository.second', 'xbmc.addon.repository')
        result = self.run_builder('--no-parallel', first, '--repository-source', second)
        self.assertEqual(result.returncode, 0, result.stderr)
        second_files = {path.relative_to(self.output): path.read_bytes()
                        for path in (self.output / second.name).rglob('*') if path.is_file()}
        (first / 'addon.xml').write_text(
            '<addon id="plugin.video.first" version="2.0.0" name="Updated" '
            'provider-name="Test"><extension point="xbmc.python.pluginsource"/></addon>',
            encoding='utf-8')
        third = self.make_source('repository.third', 'xbmc.addon.repository')
        result = self.run_builder('--no-parallel', '--update', first,
                                  '--repository-source', third)
        self.assertEqual(result.returncode, 0, result.stderr)
        catalog = self.output / 'addons.xml'
        addons = ET.parse(catalog).getroot()
        self.assertEqual([(a.get('id'), a.get('version')) for a in addons],
                         [('plugin.video.first', '2.0.0'),
                          ('repository.second', '1.0.0'),
                          ('repository.third', '1.0.0')])
        for path, contents in second_files.items():
            self.assertEqual((self.output / path).read_bytes(), contents)
        self.assertEqual((self.output / 'addons.xml.md5').read_text().split()[0],
                         hashlib.md5(catalog.read_bytes()).hexdigest())

    def test_update_requires_existing_valid_catalog(self):
        addon = self.make_source('plugin.video.example', 'xbmc.python.pluginsource')
        result = self.run_builder('--update', addon)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((self.output / addon.name).exists())
        (self.output / 'addons.xml').write_text('<invalid/>', encoding='utf-8')
        result = self.run_builder('--update', addon)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Invalid repository catalog', result.stderr)
        self.assertFalse((self.output / addon.name).exists())

    def test_update_rejects_duplicate_catalog_entries(self):
        addon = self.make_source('plugin.video.example', 'xbmc.python.pluginsource')
        (self.output / 'addons.xml').write_text(
            '<addons><addon id="duplicate"/><addon id="duplicate"/></addons>',
            encoding='utf-8')
        result = self.run_builder('--update', addon)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('duplicate add-ons', result.stderr)

    @unittest.skipUnless(importlib.util.find_spec('git') and shutil.which('git'),
                         'GitPython and git are required')
    def test_repository_git_source_with_branch_and_path(self):
        source = self.make_source('repository.example', 'xbmc.addon.repository')
        subprocess.run(['git', 'init', '-q', '-b', 'main', str(self.root)],
                       check=True, capture_output=True)
        subprocess.run(['git', '-C', str(self.root), 'add', source.name],
                       check=True, capture_output=True)
        subprocess.run(['git', '-C', str(self.root), '-c', 'user.name=Test',
                        '-c', 'user.email=test@example.invalid',
                        'commit', '-qm', 'Add repository'],
                       check=True, capture_output=True)
        location = '{}#main:{}'.format(self.root.as_uri(), source.name)
        result = self.run_builder('--repository-source', location)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(ET.parse(self.output / 'addons.xml').getroot()[0].get('id'),
                         'repository.example')
        archive = self.output / source.name / 'repository.example-1.0.0.zip'
        with zipfile.ZipFile(archive) as zipped:
            self.assertIn('repository.example/addon.xml', zipped.namelist())

    @unittest.skipUnless(importlib.util.find_spec('git') and shutil.which('git'),
                         'GitPython and git are required')
    def test_dispatch_builds_only_matching_git_source(self):
        first = self.make_source('plugin.video.first', 'xbmc.python.pluginsource')
        second = self.make_source('repository.second', 'xbmc.addon.repository')
        initial = self.run_builder('--no-parallel', first, '--repository-source', second)
        self.assertEqual(initial.returncode, 0, initial.stderr)
        second_archive = self.output / second.name / 'repository.second-1.0.0.zip'
        original_archive = second_archive.read_bytes()
        (first / 'addon.xml').write_text(
            '<addon id="plugin.video.first" version="2.0.0" name="Updated" '
            'provider-name="Test"><extension point="xbmc.python.pluginsource"/></addon>',
            encoding='utf-8')
        subprocess.run(['git', 'init', '-q', '-b', 'main', str(first)],
                       check=True, capture_output=True)
        subprocess.run(['git', '-C', str(first), 'add', 'addon.xml'],
                       check=True, capture_output=True)
        subprocess.run(['git', '-C', str(first), '-c', 'user.name=Test',
                        '-c', 'user.email=test@example.invalid',
                        'commit', '-qm', 'Release'], check=True, capture_output=True)
        env = os.environ.copy()
        env.update({
            'GITHUB_EVENT_NAME': 'repository_dispatch',
            'SOURCE_REPO': 'owner/first',
            'ADDON_SOURCES': 'https://github.com/owner/first.git#main',
            'REPOSITORY_SOURCES': 'https://github.com/owner/unreachable.git#main',
            'GIT_CONFIG_COUNT': '1',
            'GIT_CONFIG_KEY_0': 'url.{}.insteadOf'.format(first.as_uri()),
            'GIT_CONFIG_VALUE_0': 'https://github.com/owner/first.git',
        })
        result = subprocess.run([sys.executable, str(BUILD_SCRIPT)], cwd=self.output,
                                env=env, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        catalog = ET.parse(self.output / 'addons.xml').getroot()
        self.assertEqual([(a.get('id'), a.get('version')) for a in catalog],
                         [('plugin.video.first', '2.0.0'), ('repository.second', '1.0.0')])
        self.assertEqual(second_archive.read_bytes(), original_archive)


if __name__ == '__main__':
    unittest.main()
