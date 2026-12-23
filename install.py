"""Install the current release into the user's Antigravity plugin directory."""
import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile

ROOT = Path(__file__).resolve().parent
NAME = 'remote-agy'
# Shared with the release builder. Never recursively copy the working tree.
RUNTIME = (
    'plugin.json', 'mcp_config.json', 'assets/logo.svg', 'skills/remote-agy/SKILL.md',
    'sidecars/tracker/sidecar.json', 'panel/app.html', 'panel/THIRD_PARTY.txt',
    'LICENSE', 'VERSION',
    *(f'scripts/{file}' for file in (
        'hub.py', 'jobs.py', 'local_app.py', 'mcp_server.py', 'open_conversation.ps1',
        'panel.py', 'panel_hosts.py', 'panel_tasks.py', 'remote_agy.py', 'selection.py', 'transport.py')),
)


def regular(path):
    if not path.is_file() or path.is_symlink():
        raise ValueError('Missing or unsafe package file.')


def packaged(root, name, windows):
    data = packaged_raw(root, name)
    if name == 'plugin.json' and json.loads(data).get('name') != NAME:
        raise ValueError('Unexpected plugin name.')
    if name in ('mcp_config.json', 'sidecars/tracker/sidecar.json'):
        doc = json.loads(data)
        service = doc['mcpServers']['hub'] if name == 'mcp_config.json' else doc
        service['command'] = 'python' if windows else 'python3'
        data = (json.dumps(doc, indent=2) + '\n').encode()
    return data


def validate_existing(dest):
    if not dest.is_dir() or dest.is_symlink() or dest.resolve() != dest.parent.resolve() / NAME:
        raise ValueError('Expected an existing, unlinked remote-agy installation.')
    regular(dest / 'plugin.json')
    if json.loads((dest / 'plugin.json').read_bytes()).get('name') != NAME:
        raise ValueError('Another plugin occupies this directory.')


def operate(action, config, root=ROOT):
    parent = config / 'plugins'
    dest = parent / NAME
    exists = os.path.lexists(dest)
    if action == 'install' and exists:
        raise ValueError('Already installed. Disable the plugin before using --upgrade.')
    if action != 'install':
        validate_existing(dest)
    if action == 'check':
        for name in RUNTIME:
            if packaged(root, name, os.name == 'nt') != packaged_raw(dest, name):
                raise ValueError('Installed file differs from this package: ' + name)
        return
    if action in ('upgrade', 'uninstall'):
        if root.resolve().is_relative_to(dest.resolve()):
            raise ValueError('Run from a separate extracted release directory.')
        backups = config / 'remote-agy-backups'
        backups.mkdir(mode=0o700, exist_ok=True)
        if backups.is_symlink() or backups.resolve() != config.resolve() / backups.name:
            raise ValueError('Unsafe backup directory.')
        backup = backups / datetime.now().strftime('%Y%m%d-%H%M%S-%f')
        if action == 'uninstall':
            dest.rename(backup)
            return backup.name
    parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.remote-agy-', dir=config) as work:
        stage = Path(work) / NAME
        for name in RUNTIME:
            out = stage / name
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(packaged(root, name, os.name == 'nt'))
        if exists:
            dest.rename(backup)
        try:
            stage.rename(dest)
        except OSError:
            if exists and not os.path.lexists(dest):
                backup.rename(dest)
            raise
    return backup.name if exists else None


def packaged_raw(dest, name):
    path = dest / name
    regular(path)
    if path.resolve() != dest.resolve() / name:
        raise ValueError('Linked directories are not supported.')
    return path.read_bytes()


def main():
    if sys.version_info < (3, 10):
        sys.exit('Local Python 3.10+ required.')
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    for action, help_text in (
        ('check', 'Compare installed files with this release and check commands on PATH.'),
        ('upgrade', 'Back up a disabled installation and replace it with this release.'),
        ('uninstall', 'Move a disabled installation into the backup directory.')):
        group.add_argument('--' + action, dest='action', action='store_const', const=action, help=help_text)
    action = parser.parse_args().action or 'install'
    try:
        backup = operate(action, Path.home() / '.gemini' / 'config')
        if backup:
            print('Backup: ~/.gemini/config/remote-agy-backups/' + backup)
        if action == 'uninstall':
            print('Plugin removed. User configuration and job history preserved.')
            return
        missing = [c for c in ('python' if os.name == 'nt' else 'python3', 'ssh') if not shutil.which(c)]
        if missing:
            print('Missing on PATH: ' + ', '.join(missing), file=sys.stderr)
            if action == 'check':
                sys.exit(1)
        if action == 'check':
            print('Installed files match this release. Hub connectivity was not tested.')
        else:
            print('Installed remote-agy. Enable the plugin, hub MCP server and tracker in Antigravity.')
    except (OSError, KeyError, TypeError, json.JSONDecodeError) as exc:
        sys.exit('Operation failed (' + type(exc).__name__ + '). Check package, permissions and backups.')
    except ValueError as exc:
        sys.exit(str(exc))


if __name__ == '__main__':
    main()
