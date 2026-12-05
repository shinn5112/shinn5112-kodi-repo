#!/usr/bin/env python3
"""Select configured sources and build a full or incremental Kodi catalog."""

import os
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit

from create_repository import is_https_zip


DEFAULT_SOURCES = (
    'https://github.com/shinn5112/kodi-hdmi-cec-power-controls.git#main',
)
REPOSITORY_NAME = re.compile(r'^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$')


def source_repository(source):
    url = source.split('#', 1)[0]
    parsed = urlsplit(url)
    if parsed.scheme.lower() != 'https' or parsed.netloc.lower() != 'github.com':
        return None
    if is_https_zip(source):
        parts = parsed.path.strip('/').split('/')
        if (len(parts) != 6 or
                (parts[2:4] != ['releases', 'download'] and
                 parts[2:5] != ['releases', 'latest', 'download'])):
            return None
        path = '/'.join(parts[:2])
        return path.lower() if REPOSITORY_NAME.fullmatch(path) else None
    path = parsed.path.split(':', 1)[0].strip('/')
    if path.lower().endswith('.git'):
        path = path[:-4]
    return path.lower() if REPOSITORY_NAME.fullmatch(path) else None


def build_command(addon_sources, repository_sources, selection):
    command = [sys.executable, str(Path(__file__).with_name('create_repository.py')),
               '--no-parallel']
    if selection:
        requested = [name for name in re.split(r'[\s,]+', selection.strip()) if name]
        if not requested or any(not REPOSITORY_NAME.fullmatch(name) and
                                not is_https_zip(name) for name in requested):
            raise ValueError('Selection must contain GitHub owner/repo names or HTTPS ZIP URLs')
        requested_repos = {name.lower() for name in requested
                           if REPOSITORY_NAME.fullmatch(name)}
        requested_urls = {name for name in requested if is_https_zip(name)}
        configured = addon_sources + repository_sources
        matched_repos = {source_repository(source) for source in configured} & requested_repos
        missing = (requested_repos - matched_repos) | (requested_urls - set(configured))
        if missing:
            raise ValueError('No configured source for: {}'.format(', '.join(sorted(missing))))
        def selected(source):
            return source in requested_urls or source_repository(source) in requested_repos
        addon_sources = [source for source in addon_sources
                         if selected(source)]
        repository_sources = [source for source in repository_sources
                              if selected(source)]
        command.append('--update')
    else:
        command.append('src/repository.shinn5112')
    command.extend(addon_sources)
    for source in repository_sources:
        command.extend(('--repository-source', source))
    return command


def main():
    event = os.environ.get('GITHUB_EVENT_NAME', '')
    if event == 'repository_dispatch':
        selection = os.environ.get('SOURCE_REPO', '').strip()
        if not REPOSITORY_NAME.fullmatch(selection):
            raise ValueError(
                'Dispatch payload must include one client_payload.repository as owner/repo')
    elif event == 'workflow_dispatch':
        selection = os.environ.get('SELECTED_REPOSITORIES', '').strip()
    else:
        raise ValueError('Unsupported event: {}'.format(event))
    addon_sources = os.environ.get('ADDON_SOURCES', '').split() or list(DEFAULT_SOURCES)
    repository_sources = os.environ.get('REPOSITORY_SOURCES', '').split()
    command = build_command(addon_sources, repository_sources, selection)
    print('Building {} sources'.format(len(addon_sources) + len(repository_sources)),
          flush=True)
    subprocess.run(command, check=True)


if __name__ == '__main__':
    try:
        main()
    except (ValueError, subprocess.CalledProcessError) as error:
        print('Build failed: {}'.format(error), file=sys.stderr)
        sys.exit(1)
