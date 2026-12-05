import importlib.util
import os
from pathlib import Path
import sys
import unittest
from unittest import mock


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
spec = importlib.util.spec_from_file_location(
    'build_repository', Path(__file__).resolve().parents[1] / 'scripts' / 'build_repository.py')
build_repository = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build_repository)


class BuildRepositoryTest(unittest.TestCase):
    def setUp(self):
        self.addons = ['https://github.com/Owner/One.git#main',
                       'https://github.com/owner/two.git#release:addon',
                       'https://github.com/owner/one.git:other']
        self.repositories = ['https://github.com/OWNER/one#main:repository',
                             'https://github.com/owner/three.git']

    def test_full_build_includes_all_sources_and_own_repository(self):
        command = build_repository.build_command(self.addons, self.repositories, '')
        self.assertIn('src/repository.shinn5112', command)
        self.assertNotIn('--update', command)
        for source in self.addons + self.repositories:
            self.assertIn(source, command)

    def test_selection_matches_all_source_paths_and_repository_types(self):
        command = build_repository.build_command(
            self.addons, self.repositories, 'OWNER/one, owner/three')
        self.assertIn('--update', command)
        self.assertNotIn('src/repository.shinn5112', command)
        for source in (self.addons[0], self.addons[2], *self.repositories):
            self.assertIn(source, command)
        self.assertNotIn(self.addons[1], command)
        self.assertEqual(command.count('--repository-source'), 2)

    def test_unknown_invalid_and_non_github_sources_fail(self):
        for selection in ('owner/missing', 'owner/one,owner/missing', 'owner/one/extra',
                          ', ,'):
            with self.subTest(selection=selection):
                with self.assertRaises(ValueError):
                    build_repository.build_command(self.addons, self.repositories, selection)
        self.assertIsNone(build_repository.source_repository(
            'https://github.com.evil.example/owner/one.git'))

    def test_selects_github_release_zips_by_repository_and_other_zips_by_url(self):
        tagged = 'https://github.com/Owner/One/releases/download/v1/addon.zip'
        latest = 'https://github.com/owner/one/releases/latest/download/repo.zip?download=1'
        external = 'https://example.com/addon.zip?version=1'
        addons = self.addons + [tagged, external]
        repositories = self.repositories + [latest]
        command = build_repository.build_command(addons, repositories, 'owner/one')
        self.assertIn(tagged, command)
        self.assertIn(latest, command)
        self.assertNotIn(external, command)
        command = build_repository.build_command(addons, repositories, external)
        self.assertIn(external, command)
        self.assertNotIn(tagged, command)
        self.assertNotIn(self.addons[0], command)
        self.assertIsNone(build_repository.source_repository(
            'https://github.com/owner/one/archive/refs/heads/main.zip'))
        with self.assertRaisesRegex(ValueError, 'No configured source'):
            build_repository.build_command(addons, repositories, external.upper())

    def test_dispatch_requires_caller_and_uses_it_instead_of_manual_input(self):
        env = {'GITHUB_EVENT_NAME': 'repository_dispatch',
               'SOURCE_REPO': 'owner/one', 'SELECTED_REPOSITORIES': 'owner/two',
               'ADDON_SOURCES': '\n'.join(self.addons)}
        with mock.patch.dict(os.environ, env, clear=True), \
                mock.patch.object(build_repository.subprocess, 'run') as run:
            build_repository.main()
            command = run.call_args.args[0]
            self.assertIn(self.addons[0], command)
            self.assertNotIn(self.addons[1], command)
        env['SOURCE_REPO'] = ''
        with mock.patch.dict(os.environ, env, clear=True):
            with self.assertRaisesRegex(ValueError, 'client_payload.repository'):
                build_repository.main()
        env['SOURCE_REPO'] = 'owner/one,owner/two'
        with mock.patch.dict(os.environ, env, clear=True):
            with self.assertRaisesRegex(ValueError, 'client_payload.repository'):
                build_repository.main()

    def test_manual_default_and_selection(self):
        env = {'GITHUB_EVENT_NAME': 'workflow_dispatch',
               'ADDON_SOURCES': '\r\n'.join(self.addons)}
        with mock.patch.dict(os.environ, env, clear=True), \
                mock.patch.object(build_repository.subprocess, 'run') as run:
            build_repository.main()
            self.assertNotIn('--update', run.call_args.args[0])
            os.environ['SELECTED_REPOSITORIES'] = 'owner/two'
            build_repository.main()
            command = run.call_args.args[0]
            self.assertIn('--update', command)
            self.assertIn(self.addons[1], command)
            self.assertNotIn(self.addons[0], command)


if __name__ == '__main__':
    unittest.main()
