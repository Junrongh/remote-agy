"""Offline, isolated release and installation tests. No access to an actual AGY profile."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import install
from tools import release


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name).resolve()
        self.config = self.work / 'profile'
        self.dest = self.config / 'plugins' / install.NAME

    def test_upgrade_preserves_custom_files_and_uninstall_is_reversible(self):
        install.operate('install', self.config)
        install.operate('check', self.config)
        with self.assertRaises(ValueError):
            install.operate('install', self.config)
        extra = self.dest / 'extra.txt'
        extra.write_text('local')
        backup = install.operate('upgrade', self.config)
        self.assertFalse(extra.exists())
        self.assertEqual((self.config / 'remote-agy-backups' / backup / extra.name).read_text(),'local')
        install.operate('check', self.config)
        removed = install.operate('uninstall', self.config)
        self.assertFalse(self.dest.exists())
        self.assertTrue((self.config / 'remote-agy-backups' / removed / 'plugin.json').exists())

    def test_foreign_folder_and_invalid_package(self):
        self.dest.mkdir(parents=True)
        manifest = self.dest / 'plugin.json'
        manifest.write_text('{"name":"other"}')
        for action in ('install','upgrade','uninstall','check'):
            with self.assertRaises(ValueError):
                install.operate(action,self.config)
        self.assertEqual(json.loads(manifest.read_text())['name'],'other')
        with self.assertRaises(ValueError):
            install.operate('install',self.work / 'empty',root=self.work)
        self.assertFalse((self.work / 'empty' / 'plugins' / install.NAME).exists())

    def test_both_command_variants(self):
        for windows in (True,False):
            for name in ('sidecars/tracker/sidecar.json','mcp_config.json'):
                doc = json.loads(install.packaged(ROOT,name,windows))
                service = doc['mcpServers']['hub'] if 'mcpServers' in doc else doc
                self.assertEqual(service['command'],'python' if windows else 'python3')

    def test_release_scan_rejects_synthetic_values(self):
        for data in ('-----BEGIN '+'PRIVATE KEY-----','192.'+'168.0.1','private-marker'):
            with self.assertRaises(ValueError):
                release.audit('test',data.encode(),['private-marker'])

    def test_documentation_images_are_preserved_and_metadata_free(self):
        _, files = release.collect(ROOT)
        for name in release.SCREENSHOTS:
            data = (ROOT / name).read_bytes()
            self.assertEqual(data,files[name])
            for doc in ('README.md','README.en.md'):
                self.assertIn(name.encode(),files[doc])
            for invalid in (data[:-1], data+b'unexpected', data.replace(b'IDAT',b'tEXt',1)):
                with self.assertRaises(ValueError):
                    release.audit(name,invalid)

    def test_archives_and_installed_mcp(self):
        out = self.work / 'release'
        hashes = release.build(ROOT,out)
        self.assertEqual(hashes,release.build(ROOT,out))
        self.assertEqual(len(hashes),2)
        for line in hashes:
            name = line.split()[1]
            is_source = name.endswith('-source.zip')
            with ZipFile(out / name) as archive:
                files = {n.split('/',1)[1] for n in archive.namelist()}
                self.assertEqual(files,set(release.SOURCE if is_source else release.PACKAGE))
                self.assertFalse(any('node_modules/' in n or n.endswith(('hosts.json','.sqlite3')) for n in files))
                if not is_source:
                    archive.extractall(self.work / 'unpacked')
        package = next((self.work / 'unpacked').iterdir())
        install.operate('install', self.config, root=package)
        install.operate('check', self.config, root=package)
        requests = [dict(jsonrpc='2.0',id=i,method=m,params={})
                    for i,m in enumerate(('initialize','tools/list','resources/list'),1)]
        env = dict(os.environ,REMOTE_AGY_CONFIG=str(self.work / 'absent.json'))
        proc = subprocess.run([sys.executable,'-IB',str(self.dest/'scripts/mcp_server.py')],
                              cwd=self.work,env=env,input=''.join(json.dumps(r)+'\n' for r in requests),
                              capture_output=True,text=True,timeout=15,check=True)
        init,tools,resources = [json.loads(line)['result'] for line in proc.stdout.splitlines()]
        self.assertEqual(init['serverInfo']['version'],(package/'VERSION').read_text().strip())
        self.assertIn('remote_agy_panel',{t['name'] for t in tools['tools']})
        self.assertTrue(resources['resources'])
