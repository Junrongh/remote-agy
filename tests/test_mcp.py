"""Exercise the installed transport shape and the per-call AGY routing boundary."""
from contextlib import ExitStack
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'scripts'))
import jobs
import mcp_server as server
import selection


class MCPTests(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        temp = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.owner, self.other = str(uuid4()), str(uuid4())
        self.host = dict(ssh_target='test_alias', default_project_id='unit',
                         allowed_project_ids=['unit'], default_model='gemini-4-hydrogen-low')
        self.cfg = dict(schema_version=1,hosts={'primary':self.host})
        path = temp/'hosts.json'
        path.write_text(json.dumps(self.cfg))
        path.chmod(0o600)
        # A shared MCP process must never use a shell's ambient callback ID.
        stack.enter_context(patch.dict(os.environ,REMOTE_AGY_CONFIG=str(path),
                                      ANTIGRAVITY_CONVERSATION_ID=self.other))
        projects = dict(project_info={'unit':dict(name='Demo',folder_count=1)})
        self.discovery = stack.enter_context(patch.object(selection,'call',return_value=projects))
        self.send = stack.enter_context(patch.object(jobs,'call',return_value=[
            dict(cid='remote',run_state='RUN_STATE_RUNNING',updated='now')]))
        self.args = dict(host='test_alias',project='Demo',model='gemini-hydrogen',effort='low',
                         title='test',prompt='count only')
        self.session = server.Session()
        self.session.handle(dict(jsonrpc='2.0',method='initialize',id=1))

    def call(self, action, args, owner=None):
        meta = {server.OWNER_KEY:owner or self.owner,
                'antigravity.google/root_conversation_id':self.other}
        response = self.session.handle(dict(jsonrpc='2.0',method='tools/call',id=2,
            params=dict(name='remote_agy_'+action,arguments=args,_meta=meta)))
        result = response['result']
        self.assertEqual(json.loads(result['content'][0]['text']), result['structuredContent'])
        return result['structuredContent']

    def test_stdio_integration(self):
        messages = [
            dict(id=0,method='server/discover'),
            dict(id=1,method='initialize',params={'protocolVersion':'2025-11-25'}),
            dict(method='notifications/initialized'),
            dict(id=2,method='tools/list'),
            dict(id=3,method='tools/call',params=dict(name='remote_agy_hosts',arguments={})),
            dict(id=4,method='ping')]
        stream = '{\n' + ''.join(json.dumps(dict(m,jsonrpc='2.0'))+'\n' for m in messages)
        conf = json.loads((ROOT/'mcp_config.json').read_bytes())['mcpServers']['hub']
        command = [sys.executable]+[s.replace('$'+'{PLUGIN_ROOT}',str(ROOT)) for s in conf['args']]
        proc = subprocess.run(command,input=stream,capture_output=True,timeout=10,text=True,check=True)
        self.assertEqual(proc.stderr,'')
        rows = [json.loads(line) for line in proc.stdout.splitlines()]
        self.assertEqual([r['id'] for r in rows],[None,0,1,2,3,4])
        self.assertEqual(rows[0]['error']['code'],-32700)
        self.assertEqual(rows[1]['error']['code'],-32601)
        self.assertEqual(rows[2]['result']['protocolVersion'],'2025-11-25')
        schemas = {t['name']:t['inputSchema'] for t in rows[3]['result']['tools']}
        self.assertEqual(set(schemas),set(server.TOOLS))
        schema = schemas['remote_agy_dispatch']
        self.assertFalse(schema['additionalProperties'])
        self.assertTrue({'host','project','project_id','model','effort'} <= schema['properties'].keys())
        self.assertEqual(rows[4]['result']['structuredContent']['hosts'][0]['host'],'primary')
        self.assertEqual(rows[5]['result'],{})

    def test_plan_read_only(self):
        route = self.call('plan',{k:v for k,v in self.args.items() if k in server.ROUTE})
        self.assertEqual(route['project_id'],'unit')
        self.assertEqual(route['requested_model'],'gemini-4-hydrogen-low')
        self.assertFalse(jobs.dbpath().exists())
        self.send.assert_not_called()

    def test_missing_metadata_never_uses_process_env(self):
        r = server.tool_result(dict(name='remote_agy_dispatch',arguments=self.args))
        self.assertTrue(r['isError'])
        self.assertEqual(r['structuredContent']['error'],'missing_agy_conversation')
        self.send.assert_not_called()

    def test_reject_callback_spoof_and_invalid_types(self):
        for fields in [dict(callback_conv_id=self.other),dict(host=22),dict(tags='tag'),
                       dict(project_id='unit'),dict(effort='super'),dict(result_path='../a.md'),
                       dict(model='gemini-4-hydrogen-high'),dict(project='unknown')]:
            self.assertIn('error',self.call('dispatch',dict(self.args,**fields)))
        self.send.assert_not_called()

    def test_dispatch_routes_to_calling_conversation(self):
        r = self.call('dispatch',self.args)
        job = jobs.get(r['job_id'])
        self.assertEqual(job['callback'],self.owner)
        self.assertEqual(self.send.call_count,1)
        host, queries = self.send.call_args.args
        self.assertEqual(host['ssh_target'],'test_alias')
        self.assertEqual(queries[0]['project'],'unit')
        self.assertEqual(queries[0]['model'],'gemini-4-hydrogen-low')
        self.assertEqual(queries[0]['op'],'create')
        self.assertNotIn(self.owner,json.dumps(queries))

    def test_caller_isolation(self):
        job = self.call('dispatch',self.args)['job_id']
        for action in ['status','result','fetch','resume','cancel']:
            self.assertEqual(self.call(action,{'job_id':job},self.other),{'error':'unknown_job'})
        self.assertEqual(self.call('list',{},self.other),{'jobs':[]})
        self.assertEqual(self.call('list',{})['jobs'][0]['job_id'],job)
        self.assertEqual(self.send.call_count,1)
        self.assertFalse(jobs.get(job)['ack'])

    def test_fetch_ack(self):
        job = self.call('dispatch',self.args)['job_id']
        self.send.return_value = [dict(cid='remote',run_state='RUN_STATE_IDLE',updated='now',
                                       description='not the result',receipt=dict(status='succeeded',summary='ok'))]
        r = self.call('result',{'job_id':job})
        self.assertFalse(r['acknowledged'])
        self.assertNotIn('description',r)
        for _ in range(2):
            r = self.call('fetch',{'job_id':job})
            self.assertEqual(r['receipt']['summary'],'ok')
            self.assertTrue(r['acknowledged'])

    def test_unknown_tool_and_redaction(self):
        self.assertEqual(self.call('not_a_tool',{}),{'error':'unknown_tool'})
        self.discovery.side_effect = ValueError('sensitive details')
        self.assertEqual(self.call('dispatch',self.args),{'error':'local_failure'})

    def test_disabled_sidecar_mode(self):
        with patch.object(server,'config',return_value=dict(self.cfg,callback_mode='manual')):
            self.assertEqual(self.call('dispatch',self.args),{'error':'sidecar_mode_required'})
        self.send.assert_not_called()


if __name__ == '__main__':
    unittest.main()
