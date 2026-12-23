"""Exercise panel submission through the MCP boundary without contacting a real Hub."""
from contextlib import ExitStack
from pathlib import Path
import os
import sys
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import jobs
import local_app
import mcp_server as server
import panel
import selection
from transport import Fault


class PanelTests(unittest.TestCase):
    def setUp(self):
        stack=ExitStack()
        self.addCleanup(stack.close)
        folder=stack.enter_context(tempfile.TemporaryDirectory())
        stack.enter_context(patch.dict(os.environ,REMOTE_AGY_CONFIG=str(Path(folder)/'hosts.json')))
        self.current,self.other,self.created=[str(uuid4()) for _ in range(3)]
        self.cfg={'hosts':{'primary':dict(ssh_target='unit_alias',default_project_id='test',
                          allowed_project_ids=['test'],default_model='gemini-4-hydrogen-low')}}
        stack.enter_context(patch.object(server,'config',return_value=self.cfg))
        stack.enter_context(patch.object(selection,'call',return_value={
            'project_info':{'test':dict(name='Demo',folder_count=1)}}))
        self.send=stack.enter_context(patch.object(jobs,'call',return_value=[
            dict(cid='mock',run_state='RUN_STATE_RUNNING',updated='today')]))
        stack.enter_context(patch.object(local_app,'discover',return_value={}))
        stack.enter_context(patch.object(local_app.LocalApp,'projects',return_value={'p':'Local'}))
        self.rpc=stack.enter_context(patch.object(local_app.LocalApp,'rpc',side_effect=self.respond))
        self.args=dict(host='primary',project_id='test',prompt='First line\nSecond line',
                       model='gemini-4-hydrogen-low',effort='low',destination='current',
                       request_id=uuid4().hex)

    def respond(self,method,body):
        if method=='CreateConversation':
            return {'conversation':dict(id=self.created,metadata={'projectId':body.get('projectId')},
                                        annotations={'title':body['title']})}
        if method=='GetConversation':
            return dict(id=body['conversationId'],state={'runState':'RUN_STATE_IDLE','summary':'Demo'})
        return {'conversations':[dict(id=self.other),dict(id=self.current,annotations={'archived':True})]}

    def submit(self,**fields):
        r=server.tool_result(dict(name='remote_agy_panel_send',arguments=dict(self.args,**fields),
                                  _meta={server.OWNER_KEY:self.current}))
        return r['structuredContent']

    def test_menu_and_resource(self):
        s=server.Session()
        def request(method,**params):
            return s.handle(dict(id=1,jsonrpc='2.0',method=method,params=params))
        self.assertIn('resources',request('initialize')['result']['capabilities'])
        self.assertEqual(request('resources/list')['result']['resources'][0]['uri'],panel.URI)
        view=request('resources/read',uri=panel.URI)['result']['contents'][0]
        self.assertEqual(view['mimeType'],'text/html;profile=mcp-app')
        for key in ('host','project','model','effort','title','prompt','history','localTitle','localProject','send'):
            self.assertIn('id="'+key+'"',view['text'])
        self.assertNotIn('/* APP */',view['text'])
        self.assertIn('error',request('resources/read',uri='file:invalid'))
        ep=server.TOOLS['remote_agy_panel']['_meta']['com.google.antigravity/ui']['entrypoints']
        self.assertEqual({e['type'] for e in ep},{'global','aux_pane'})
        for k,t in server.TOOLS.items():
            if k.startswith('remote_agy_panel_'):
                self.assertEqual(t['_meta']['ui']['visibility'],['app'])

    def test_default_route_and_title(self):
        r=self.submit()
        self.assertTrue(r['submitted'])
        self.assertEqual(jobs.get(r['job_id'])['callback'],self.current)
        self.assertEqual(self.send.call_args.args[1][0]['title'],'First line')

    def test_single_conversation_picker(self):
        html=panel.content()['text']
        self.assertEqual(html.count('role="combobox"'),3)
        for key in ('host','project'):
            self.assertIn(f'id="{key}" role="combobox"',html)
            self.assertIn(f'id="{key}List" role="listbox"',html)
        self.assertIn('aria-controls="history"',html)
        self.assertIn('id="history" role="listbox"',html)
        self.assertNotIn('<select id="history"',html)
        self.assertNotIn('请选择本机项目或无项目',html)
        self.assertNotIn('id="more"',html)

    def test_existing_route(self):
        r=self.submit(destination='existing',conversation=self.other,title='标题')
        self.assertEqual(jobs.get(r['job_id'])['callback'],self.other)
        self.assertEqual(self.send.call_args.args[1][0]['title'],'标题')
        self.rpc.assert_called_once_with('GetConversation',{'conversationId':self.other})

    def test_new_with_project(self):
        r=self.submit(destination='new',local_project='p',local_title='Inbox',title='Remote')
        self.assertEqual(jobs.get(r['job_id'])['callback'],self.created)
        payload=self.rpc.call_args.args[1]
        self.assertEqual(payload['projectId'],'p')
        self.assertEqual(payload['title'],'Inbox')
        self.assertEqual(self.send.call_args.args[1][0]['title'],'Remote')
        self.assertIn('remote_agy_fetch',payload['prompt'][0]['text'])
        self.assertNotIn(self.args['prompt'],payload['prompt'][0]['text'])

    def test_new_without_project_and_duplicate(self):
        self.submit(destination='new')
        self.assertNotIn('projectId',self.rpc.call_args.args[1])
        self.assertEqual(self.submit(destination='new')['error'],'duplicate_submission')
        self.assertEqual(self.send.call_count,1)
        self.assertEqual(self.rpc.call_count,1)

    def test_unsafe_selection(self):
        self.assertIn('error',self.submit(destination='existing'))
        self.assertIn('error',self.submit(conversation=self.other))
        self.assertIn('error',self.submit(destination='new',project_id='other'))
        self.assertIn('error',self.submit(destination='new',local_project='unknown'))
        self.rpc.assert_not_called()
        self.send.assert_not_called()

    def test_context_is_scoped(self):
        r=server.invoke('remote_agy_panel_context',{}, {server.OWNER_KEY:self.current})
        self.assertEqual(r['current'],self.current)
        self.assertEqual([v['id'] for v in r['items']],[self.other])
        self.assertEqual(server.invoke('remote_agy_panel',{},{}).get('current'),None)
        with self.assertRaisesRegex(Fault,'missing_agy_conversation'):
            server.invoke('remote_agy_panel_send',self.args,{})
        self.send.assert_not_called()

    def test_no_delivery_to_empty_conversation(self):
        self.rpc.side_effect=None
        self.rpc.return_value={'id':self.other,'state':{'runState':'RUN_STATE_IDLE'}}
        self.assertEqual(self.submit(destination='existing',conversation=self.other)['error'],'empty_recipient')
        self.send.assert_not_called()

    def test_remote_options(self):
        data=server.invoke('remote_agy_panel_options',{'host':'primary'}, {})
        self.assertEqual(data['projects'][0]['project'],'Demo')
        self.assertIn(dict(id='gemini-4-hydrogen-low',family='gemini-4-hydrogen',effort='low'),
                      data['models'])
