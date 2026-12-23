"""Panel history, authorization and navigation, using fake SSH and temporary user data."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import jobs
import mcp_server as mcp
import panel_hosts
import panel_tasks
import selection
import transport


class PanelTaskTests(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root=Path(folder.name)
        self.config=self.root/'hosts.json'
        self.env=patch.dict(os.environ,REMOTE_AGY_CONFIG=str(self.config),
                            REMOTE_AGY_TARGET='unit_alias',SystemRoot=str(self.root))
        self.env.start()
        self.addCleanup(self.env.stop)
        home=patch.object(Path,'home',return_value=self.root)
        home.start()
        self.addCleanup(home.stop)
        ssh=self.root/'.ssh'
        ssh.mkdir()
        (ssh/'config').write_text('Host unit_alias * !exclude test? -bad\nInclude parts/*\n')
        (ssh/'parts').mkdir()
        (ssh/'parts'/'test').write_text('Host=second.demo SECOND.DEMO # x\nInclude config\n')
        self.raw=dict(schema_version=1,hosts={'one':dict(ssh_target='${REMOTE_AGY_TARGET}',
                      allowed_project_ids=['p'],default_model='gemini-4-hydrogen-low',
                      default_project_id='p')})
        self.config.write_text(json.dumps(self.raw))
        self.config.chmod(0o600)
        self.cfg=transport.config()
        self.remote=str(uuid4())
        self.local=str(uuid4())
        self.projects=dict(project_info={'p':dict(name='Demo',folder_count=1),
                                        'q':dict(name='Second',folder_count=2)})

    def send(self, title='Example'):
        data=dict(cid=self.remote,updated='now',run_state='RUN_STATE_RUNNING')
        with patch.object(jobs,'call',return_value=[data]):
            return jobs.dispatch(self.cfg,'one',title,'hidden body',project_name='Demo',
                                 recipient_title='Inbox',caller=self.local)['job_id']

    def test_picker_does_not_connect(self):
        with patch.object(selection,'call') as connect:
            rows=panel_hosts.picker(self.cfg)
            self.assertEqual([r['ssh_alias'] for r in rows],['unit_alias','second.demo'])
            with self.assertRaises(transport.Fault):
                mcp.invoke('remote_agy_panel_options',dict(host='unlisted'),{})
            connect.assert_not_called()

    def test_last_selection_is_per_device_and_does_not_grant_access(self):
        other=panel_hosts.picker(self.cfg)[1]['host']
        remember='remote_agy_panel_remember'
        with patch.object(selection,'call',return_value=self.projects) as connect:
            self.assertEqual(panel_hosts.previous(self.cfg),{})
            first=mcp.invoke(remember,dict(host='one',project_id='p',model='gemini-4-hydrogen-high'),{})
            second=mcp.invoke(remember,dict(host=other,project_id='q',model='gemini-4-neon-low'),{})
            connect.assert_not_called()
            self.assertEqual(transport.config(),self.cfg)
            self.assertEqual(panel_hosts.previous(transport.config()),second)
            self.assertEqual(panel_hosts.previous(self.cfg,'one'),first)
            preview=mcp.invoke('remote_agy_panel_options',dict(host=other),{})
            self.assertTrue(all(not p['allowed'] for p in preview['projects']))
            result=mcp.invoke('remote_agy_panel_options',dict(host='one',remember='yes'),{})
            self.assertEqual(result['previous'],first)
            self.assertEqual(panel_hosts.previous(self.cfg),first)
            self.assertEqual(mcp.invoke(remember,dict(host='one',model='gemini-4-neon-low'),{})['project_id'],'p')
            self.assertEqual(panel_hosts.previous(self.cfg,other),second)
            self.assertNotIn(other,self.cfg['hosts'])

    def test_invalid_or_reassigned_device_does_not_restore(self):
        args=dict(host='one',model='gemini-4-hydrogen-low',project_id='p')
        remember='remote_agy_panel_remember'
        mcp.invoke(remember,args,{})
        for invalid in (dict(host='unknown'),dict(model='unsupported'),dict(project_id='bad id'),dict(prompt='input')):
            with self.assertRaises(transport.Fault):
                mcp.invoke(remember,dict(args,**invalid),{})
        self.assertEqual(panel_hosts.previous(self.cfg),args)
        self.cfg['hosts']['one']['ssh_target']='reassigned'
        self.assertEqual(panel_hosts.previous(self.cfg),{})
        self.assertEqual(panel_hosts.previous(dict(hosts={})),{})

    def test_panel_upgrade_seeds_last_route_without_other_jobs(self):
        job=self.send()
        self.assertEqual(panel_hosts.previous(self.cfg),{})
        with jobs.closing(jobs.db()) as db:
            db.execute('CREATE TABLE panel_requests (job TEXT)')
            db.execute('INSERT INTO panel_requests VALUES (?)',(job,))
        other=self.send()
        jobs.update(jobs.get(other),requested_model='gemini-4-neon-high')
        self.assertEqual(panel_hosts.previous(self.cfg),dict(host='one',project_id='p',
                                                              model='gemini-4-hydrogen-low'))

    def test_pending_preview_and_explicit_grant(self):
        key=panel_hosts.picker(self.cfg)[1]['host']
        with patch.object(selection,'call',return_value=self.projects) as connect:
            options=mcp.invoke('remote_agy_panel_options',dict(host=key),{})
            self.assertEqual(connect.call_args.args[0]['ssh_target'],'second.demo')
            self.assertFalse(any(p['allowed'] for p in options['projects']))
            self.assertEqual(transport.config(),self.cfg)
            with self.assertRaises(transport.Fault):
                selection.resolve(self.cfg,key,project_id='q')
            with self.assertRaises(transport.Fault):
                panel_hosts.authorize(self.cfg,key,'gone')
            mcp.invoke('remote_agy_panel_authorize',dict(host=key,project_id='q'),{})
            self.assertEqual(transport.config()['hosts'][key]['allowed_project_ids'],['q'])
            self.assertEqual(json.loads(self.config.read_text())['hosts']['one'],self.raw['hosts']['one'])
            with self.assertRaisesRegex(transport.Fault,'host_config_changed'):
                panel_hosts.authorize(self.cfg,'one','q')

    def test_first_host_and_additional_project(self):
        self.config.unlink()
        key=panel_hosts.picker(dict(hosts={}))[0]['host']
        with patch.object(selection,'call',return_value=self.projects):
            for pid in ['q','p','p']:
                mcp.invoke('remote_agy_panel_authorize',dict(host=key,project_id=pid),{})
        host=transport.config()['hosts'][key]
        self.assertEqual(host['default_project_id'],'q')
        self.assertEqual(host['allowed_project_ids'],['q','p'])

    def test_list_no_ssh_no_body_and_frozen_duration(self):
        job=self.send()
        jobs.update(jobs.get(job),state='succeeded')
        with patch.object(transport,'call') as call:
            item=mcp.invoke('remote_agy_panel_tasks',{}, {})['items'][0]
            call.assert_not_called()
        self.assertEqual([item[k] for k in ('title','project','model','effort','recipient')],
                         ['Example','Demo','gemini-4-hydrogen','low','Inbox'])
        self.assertNotIn('hidden body',str(item))
        self.assertFalse(item['active'])
        self.assertGreaterEqual(item['end'],item['created'])
        jobs.update(jobs.get(job),ack=1)
        self.assertEqual(item['end'],jobs.get(job)['finished'])
        jobs.update(jobs.get(job),state='running')
        self.assertIsNone(jobs.get(job)['finished'])
        self.assertEqual(mcp.invoke('remote_agy_list',{}, {mcp.OWNER_KEY:str(uuid4())})['jobs'],[])

    def test_legacy_missing_and_pagination(self):
        job=self.send()
        jobs.update(jobs.get(job),title=None,project_name=None)
        with patch.object(selection,'call',return_value=self.projects):
            mcp.invoke('remote_agy_panel_options',dict(host='one'),{})
        self.assertEqual(jobs.get(job)['project_name'],'Demo')
        with patch.object(transport,'call',return_value=[dict(error='not_found')]):
            self.assertEqual(panel_tasks.sync_labels(self.cfg,'one')['missing'],[job])
        with patch.object(transport,'call',return_value=[dict(cid=self.remote,title='Old',project_name='Demo')]):
            panel_tasks.sync_labels(self.cfg,'one')
        self.assertEqual(jobs.get(job)['title'],'Old')
        with patch.object(panel_tasks,'PAGE',1):
            recent=self.send('password=hidden')
            page=panel_tasks.tasks(self.cfg)
            self.assertEqual(page['items'][0]['job'],recent)
            self.assertNotIn('password',str(page))
            self.assertEqual(panel_tasks.tasks(self.cfg,page['cursor'])['items'][0]['job'],job)

    def test_conversation_is_bound_to_job(self):
        job=self.send()
        with patch.object(transport,'call',return_value=[dict(cid=self.remote,receipt=dict(summary='OK'))]):
            result=panel_tasks.conversation(self.cfg,job,'remote')
            self.assertEqual(result['summary'],'OK')
            self.assertFalse(jobs.get(job)['ack'])
        with patch.object(panel_tasks,'LocalApp') as app:
            app.return_value.rpc.return_value=dict(id=self.local,annotations={'title':'Inbox'})
            self.assertEqual(panel_tasks.conversation(self.cfg,job,'local')['title'],'Inbox')
        self.cfg['hosts']['one']['ssh_target']='changed'
        with self.assertRaisesRegex(transport.Fault,'host_config_changed'):
            panel_tasks.jump(self.cfg,job,'remote')
        with self.assertRaises(transport.Fault):
            mcp.invoke('remote_agy_panel_jump',dict(job_id=job,side='remote',url='other'),{})

    def test_native_only_uses_recorded_id(self):
        job=self.send()
        with patch.object(panel_tasks,'LocalApp') as app,patch.object(sys,'platform','win32'), \
                patch.object(panel_tasks.subprocess,'run') as run:
            app.return_value.endpoint=dict(httpPort=12345)
            run.return_value.returncode=0
            for side,cid in [('remote',self.remote),('local',self.local)]:
                self.assertTrue(panel_tasks.jump(self.cfg,job,side)['opened'])
                args=run.call_args.args[0]
                self.assertEqual(args[args.index('-Conversation')+1],cid)
                self.assertNotIn('hidden body',str(args))
            run.return_value.returncode=3
            self.assertFalse(panel_tasks.jump(self.cfg,job,'remote')['opened'])
