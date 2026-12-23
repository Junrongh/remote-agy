"""Offline tests with a temporary database and fake SSH/AGY."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'scripts'))
import hub
import jobs
import transport as t


class Cases(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cwd = Path(tmp.name)
        env = patch.dict(os.environ, REMOTE_AGY_CONFIG=str(self.cwd/'hosts.json'),
                         ANTIGRAVITY_CONVERSATION_ID='a'*36)
        env.start()
        self.addCleanup(env.stop)
        self.h = dict(ssh_target='unit_target', default_project_id='unit', allowed_project_ids=['unit'])
        self.cfg = dict(schema_version=1,hosts={'test':self.h})
        self.running = dict(cid='cid',run_state='RUN_STATE_RUNNING',updated='now')
        self.done = dict(self.running,run_state='RUN_STATE_IDLE',
                         receipt=dict(summary='ok',status='succeeded',artifacts=[]))

    def create(self):
        with patch.object(jobs,'call',return_value=[self.running]):
            return jobs.dispatch(self.cfg,'test','demo','private task text')['job_id']

    def test_example(self):
        with patch.dict(os.environ,REMOTE_AGY_SSH_TARGET='test_a',REMOTE_AGY_PROJECT_ID='unit',
                        REMOTE_AGY_SECOND_TARGET='test_b',REMOTE_AGY_SECOND_PROJECT='two'):
            doc = json.loads((ROOT/'examples/hosts.example.json').read_bytes())
            self.assertEqual(len(t.validate(t.expand(doc))['hosts']),2)

    def test_bad_target(self):
        for value in ['-V','abc;id','a b','ab\ncd']:
            with self.assertRaises(t.Fault):
                t.target(value)

    def test_ssh_allowlist(self):
        self.h['ssh_options'] = dict(ProxyCommand='invalid')
        with self.assertRaises(t.Fault):
            t.validate(self.cfg)
        self.assertIn('BatchMode=yes', t.ssh_args(self.h))
        self.assertIn('ClearAllForwardings=yes', t.ssh_args(self.h))

    def test_stdin_only(self):
        with patch.object(t.subprocess,'run') as process:
            process.return_value.returncode = 0
            process.return_value.stdout = b'REMOTE_AGY:{"responses":[{}]}'
            t.call(self.h,[{'prompt':'hello-demo'}])
            args, kw = process.call_args
            self.assertNotIn('hello-demo',str(args))
            self.assertIn(b'hello-demo',kw['input'])
            self.assertFalse(any(key.startswith('ANTIGRAVITY_') for key in kw['env']))

    def test_untrusted_callback(self):
        with self.assertRaises(t.Fault):
            jobs.dispatch(self.cfg,'test','title','body',callback='b'*36)

    def test_project_scope(self):
        with self.assertRaises(t.Fault):
            jobs.host(self.cfg,'test','other')

    def test_invalid_path(self):
        for value in ('../result.md','sub/result.md','wrong.txt'):
            with self.assertRaises(t.Fault):
                jobs.dispatch(self.cfg,'test','title','body',path=value)
        for value in ('../a','../../b','/abs','..\\b','x/./a'):
            with self.assertRaises(hub.Problem):
                hub.relative(value)

    def test_receipt(self):
        rec = dict(schema_version=1,job_id='job',status='succeeded',summary='hello '*200)
        self.assertEqual(len(hub.receipt(rec,'job')['summary']),800)
        with self.assertRaises(hub.Problem):
            hub.receipt(rec,'different')
        with self.assertRaises(hub.Problem):
            hub.receipt(dict(rec,summary='Bearer REDACTED'),'job')

    def test_idle_needs_receipt(self):
        self.assertEqual(jobs.classify({'idle':0},{'run_state':'RUN_STATE_IDLE'},10),('idle_pending',10))
        self.assertEqual(jobs.classify({'idle':10},{'run_state':'RUN_STATE_IDLE'},42)[0],'unconfirmed')

    def test_needs_input(self):
        self.assertEqual(jobs.classify({},dict(self.running,receipt={'status':'needs_input'}),1)[0],
                         'needs_input')
        self.assertEqual(jobs.classify({},dict(self.running,run_state='UNKNOWN'),1)[0],'attention')

    def test_no_prompt_stored(self):
        self.create()
        self.assertNotIn(b'private task text',jobs.dbpath().read_bytes())

    def test_disconnect_recovery(self):
        with patch.object(jobs,'call',side_effect=t.Fault('ssh_timeout')):
            job = jobs.dispatch(self.cfg,'test','title','body')['job_id']
        self.assertEqual(jobs.get(job)['state'],'reconnecting')
        with patch.object(jobs,'call',return_value=[self.done]) as send:
            result = jobs.control(self.cfg,job,'resume')
            self.assertEqual(send.call_args.args[1][0]['op'],'get')
            self.assertEqual(result['status'],'succeeded')
            self.assertEqual(result['remote_conversation_id'],'cid')

    def test_cancel_race(self):
        job = self.create()
        stale = jobs.get(job)
        self.assertFalse(jobs.control(self.cfg,job,'cancel')['remote_cancelled'])
        jobs.apply(stale,self.done,self.h)
        self.assertEqual(jobs.get(job)['state'],'stopped')

    def test_timeout(self):
        job = self.create()
        jobs.update(jobs.get(job),deadline=0)
        with patch.object(jobs,'call') as send:
            jobs.refresh([jobs.get(job)],self.h)
            send.assert_not_called()
        self.assertEqual(jobs.get(job)['state'],'timeout')

    def test_idempotent_notify(self):
        job = self.create()
        jobs.apply(jobs.get(job),self.done,self.h)
        row = jobs.get(job)
        with patch.object(jobs.shutil,'which',return_value='agentapi'),patch.object(jobs.subprocess,'run') as send:
            send.return_value.returncode = 0
            jobs.notify(row)
            jobs.notify(row)
            self.assertEqual(send.call_count,1)
            self.assertEqual(send.call_args.args[0][-1],'REMOTE_AGY_FETCH_'+job+'_SUCCEEDED')
            self.assertFalse(jobs.get(job)['ack'])
            with patch.object(jobs,'call',return_value=[self.done]):
                self.assertTrue(jobs.retrieve(self.cfg,job,True)['acknowledged'])

    def test_batched_poll(self):
        for job in [self.create(),self.create()]:
            jobs.update(jobs.get(job),due=0)
        with patch.object(jobs,'call',return_value=[self.running]*2) as send:
            jobs.tick(self.cfg)
            self.assertEqual(send.call_count,1)
            self.assertEqual(len(send.call_args.args[1]),2)

    def test_config_changed(self):
        job = self.create()
        self.h['ssh_target']='different'
        with self.assertRaises(t.Fault):
            jobs.retrieve(self.cfg,job)

    def test_manual(self):
        self.cfg['callback_mode']='manual'
        job = self.create()
        jobs.update(jobs.get(job),due=0)
        with patch.object(jobs,'call') as send:
            jobs.tick(self.cfg)
            send.assert_not_called()

    def test_duplicate_correlation(self):
        with patch.object(hub,'find_rows',return_value=[{},{}]):
            with self.assertRaisesRegex(hub.Problem,'ambiguous_job'):
                hub.handle({},self.cwd,dict(op='get',project='unit',job='job'),{'unit':[]})

    def test_multiple_hubs(self):
        (self.cwd/'daemon').mkdir()
        for i in range(2):
            (self.cwd/'daemon'/('ls_%d.json'%i)).touch()
        with patch.object(hub,'verified',return_value=True),patch.object(hub,'rpc'),patch.object(hub,'read_file',return_value={}):
            with self.assertRaisesRegex(hub.Problem,'ambiguous_hub'):
                hub.discover(self.cwd)


if __name__ == '__main__':
    unittest.main()
