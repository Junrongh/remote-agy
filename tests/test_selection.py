"""Selection and CLI request contracts. No real AGY requests."""
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import jobs
import remote_agy
import selection as s
from transport import Fault


class SelectionTests(unittest.TestCase):
    def setUp(self):
        self.h = dict(ssh_target='unit_device',allowed_project_ids=['one','two'],
                      default_project_id='one',default_model='gemini-4-hydrogen-low')
        self.cfg = dict(hosts={'primary':self.h})
        self.info = dict(project_info={
            'one':dict(name='Alpha',folder_count=1),
            'two':dict(name='Beta',folder_count=2),
            'hidden':dict(name='Other',folder_count=1)})
        probe = patch.object(s,'call',return_value=self.info)
        self.probe = probe.start()
        self.addCleanup(probe.stop)

    def test_device_alias_and_name(self):
        r = s.resolve(self.cfg,'unit_device','Beta',model='gemini-hydrogen',effort='low')
        self.assertEqual((r['host'],r['project_id'],r['requested_model']),
                         ('primary','two','gemini-4-hydrogen-low'))
        self.assertFalse(r['remote_model_verified'])

    def test_ambiguous_host(self):
        self.cfg['hosts']['unit_device'] = dict(self.h,ssh_target='other')
        with self.assertRaisesRegex(Fault,'ambiguous_host'):
            s.resolve(self.cfg,'unit_device')
        self.probe.assert_not_called()

    def test_unknown_or_unauthorized_project(self):
        for name in ['Other','NoMatch','alpha']:
            with self.assertRaisesRegex(Fault,'not_found_or_not_allowed'):
                s.resolve(self.cfg,'primary',name)

    def test_ambiguous_project(self):
        self.info['project_info']['two']['name']='Alpha'
        with self.assertRaisesRegex(Fault,'ambiguous_project'):
            s.resolve(self.cfg,'primary','Alpha')
        self.assertEqual(s.resolve(self.cfg,'primary',project_id='two')['project_id'],'two')

    def test_effort_only(self):
        self.assertEqual(s.model_id(self.h,effort='high'),('gemini-4-hydrogen-high','high'))

    def test_conflicting_effort(self):
        with self.assertRaisesRegex(Fault,'conflict'):
            s.model_id(self.h,'gemini-4-hydrogen-low','high')

    def test_unknown_model_or_level(self):
        for model,level in [('gemini-carbon','xhigh'),('nonexistent','low'),('gemini-neon',None)]:
            with self.assertRaises(Fault):
                s.model_id(self.h,model,level)

    def test_host_catalog(self):
        self.h.update(default_model='gemini-hydrogen',default_effort='low',
                      allowed_model_ids=['gemini-4-hydrogen-low','custom-high'])
        self.assertEqual(s.model_id(self.h)[0],'gemini-4-hydrogen-low')
        self.assertEqual(s.model_id(self.h,'custom','high')[0],'custom-high')
        with self.assertRaises(Fault):
            s.model_id(self.h,'hydrogen','high')

    def test_cli_plan_never_creates(self):
        with patch.object(sys,'argv',['cli','plan','unit_device','--project','Beta']), \
                patch.object(remote_agy,'config',return_value=self.cfg), patch.object(jobs,'dispatch') as create:
            self.assertEqual(remote_agy.run()['project_id'],'two')
            create.assert_not_called()

    def test_dispatch_pins_request_and_journal(self):
        argv = ['cli','dispatch','unit_device','--title','test','--project','Beta',
                '--model','gemini-hydrogen','--effort','low','--manual']
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ,REMOTE_AGY_CONFIG=str(Path(d)/'x')), \
                patch.object(sys,'argv',argv), patch.object(sys,'stdin',io.TextIOWrapper(io.BytesIO(b'test'))), \
                patch.object(remote_agy,'config',return_value=self.cfg), \
                patch.object(jobs,'call',return_value=[dict(cid='cid',run_state='RUN_STATE_RUNNING',updated='')]) as send:
            r = remote_agy.run()
            q = send.call_args.args[1][0]
            self.assertEqual(q['project'],'two')
            self.assertEqual(q['model'],'gemini-4-hydrogen-low')
            self.assertEqual(jobs.get(r['job_id'])['requested_model'],q['model'])
