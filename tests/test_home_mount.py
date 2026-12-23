"""The sole directory ownership exception is a local per-target mount pin."""
from contextlib import ExitStack
import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
import hub
import transport


class MountTests(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        stack.enter_context(patch.dict(os.environ,REMOTE_AGY_CONFIG=str(root/'hosts.json')))
        self.config = root/'trusted-home-mounts.json'
        self.host = dict(ssh_target='unit_alias')
        self.pin = dict(mount='/test-volume', owner_uid=321)

    def write(self, pin):
        self.config.write_text(json.dumps({'unit_alias':pin}), encoding='utf8')
        self.config.chmod(0o600)

    def test_only_exact_target_and_no_default(self):
        self.assertIsNone(transport.trusted_home_mount(self.host))
        self.write(self.pin)
        self.assertEqual(transport.trusted_home_mount(self.host),self.pin)
        self.assertIsNone(transport.trusted_home_mount(dict(ssh_target='other_alias')))

    def test_invalid_entries_fail_closed(self):
        for pin in (True,dict(self.pin,owner_uid=True),dict(self.pin,owner_uid=-1),
                    dict(self.pin,mount='/'),dict(self.pin,mount='relative')):
            self.write(pin)
            with self.assertRaisesRegex(transport.Fault,'invalid_mount_config'):
                transport.trusted_home_mount(self.host)

    def test_pin_sent_for_discovery_and_tracking(self):
        self.write(self.pin)
        with patch.object(transport.subprocess,'run') as execute:
            execute.return_value.returncode=0
            execute.return_value.stdout=b'REMOTE_AGY:{"responses":[{}]}'
            for queries in (None,[{'op':'get'}]):
                transport.call(self.host,queries)
                args,kw=execute.call_args
                self.assertIn(json.dumps(self.pin).encode(),kw['input'])
                self.assertNotIn(self.pin['mount'],str(args))

    def check_path(self, *, trusted=True, mounted=True, mode=0o755, uid=321,
                   user=123, subdir=123, mount_name=None):
        # A synthetic filesystem hierarchy with no real ownership changes.
        mount=Path.cwd()/'volume'
        home=mount/'home-dir'
        leaf=home/'data'/'daemon'
        pin=dict(self.pin,mount=mount_name or str(mount)) if trusted else None
        def metadata(path):
            owner={mount:uid,home:user,home/'data':subdir,leaf:123}.get(path,0)
            return SimpleNamespace(st_uid=owner,st_mode=mode if path==mount else 0o755)
        with ExitStack() as stack:
            stack.enter_context(patch.object(hub.os,'getuid',return_value=123,create=True))
            stack.enter_context(patch.object(Path,'home',return_value=home))
            stack.enter_context(patch.object(Path,'is_mount',lambda p: p==mount and mounted))
            stack.enter_context(patch.object(Path,'resolve',lambda p:p))
            stack.enter_context(patch.object(Path,'stat',metadata))
            return hub.directory(leaf,pin)

    def test_only_pinned_mount_accepted(self):
        self.assertTrue(self.check_path())
        self.assertTrue(self.check_path(uid=0,trusted=False))
        with self.assertRaisesRegex(hub.Problem,'untrusted_home_mount'):
            self.check_path(trusted=False)
        for change in (dict(mounted=False),dict(uid=322),dict(mount_name='elsewhere')):
            with self.assertRaisesRegex(hub.Problem,'home_mount_changed'):
                self.check_path(**change)

    def test_permissions_and_other_owners_not_exempt(self):
        for change in (dict(mode=0o775),dict(mode=0o757),dict(subdir=321),dict(user=0)):
            with self.assertRaisesRegex(hub.Problem,'unsafe_directory'):
                self.check_path(**change)
