"""Human-only panel operations. The normal agent tools never accept a recipient."""
from contextlib import closing
from pathlib import Path
import re
import sqlite3
import time

import jobs
import panel_hosts
import panel_tasks
import selection
from local_app import LocalApp
from transport import Fault, check

URI='ui://remote-agy/dispatch.html'
MIME='text/html;profile=mcp-app'
RESOURCE=dict(uri=URI,name='Remote AGY',mimeType=MIME)
ENTRY={'ui':{'resourceUri':URI},'com.google.antigravity/ui':{'entrypoints':[
    {'type':'aux_pane','title':'远程委派','hideFloatingComposer':True},
    {'type':'global','title':'远程委派'}]}}


def content():
    html=(Path(__file__).resolve().parents[1]/'panel'/'app.html').read_text(encoding='utf8')
    return dict(uri=URI,mimeType=MIME,text=html,_meta={'ui':{'prefersBorder':False}})


def tools(tool, string, task, host):
    def app(action,fields,required=()):
        t=tool('panel_'+action,'Remote AGY panel only',fields,required)
        t['_meta']={'ui':{'visibility':['app']}}
        return t
    launch=tool('panel','Open the remote task form in the Antigravity side pane.',{},read=True)
    launch.update(title='远程委派',_meta=ENTRY)
    send={k:task[k] for k in ('host','project_id','model','effort','title','prompt')}
    send.update(
        destination=string('Local recipient mode',enum=['current','existing','new']),
        conversation=string('Existing local conversation',36,pattern='^[a-fA-F0-9-]{36}$'),
        local_project=string('Local project for new conversation, omitted for no project'),
        local_title=string('Optional local conversation title',160),
        request_id=string('Unique form submission',32,pattern='^[a-f0-9]{32}$'))
    page={'before':string('Task page',18,pattern='^[0-9]+$')}
    link={'job_id':string('Task',24,pattern='^[0-9a-f]{24}$'),
          'side':string('Conversation',enum=['local','remote'])}
    return {t['name']:t for t in (
        launch, app('context',{}), app('history',{'cursor':string('Page cursor',4096)}),
        app('tasks',page),
        app('sync_labels',{**host,**page},['host']),
        app('conversation',link,['job_id','side']),
        app('jump',link,['job_id','side']),
        app('authorize',{**host,'project_id':task['project_id']},['host','project_id']),
        app('options',{**host,'remember':string('Explicit host selection',enum=['yes'])},['host']),
        app('remember',{k:task[k] for k in ('host','project_id','model')},['host','model']),
        app('send',send,['host','project_id','model','prompt','destination','request_id']))}


def owner(meta):
    for key in ('antigravity.google/conversation_id','com.google.antigravity/conversationId',
                'conversationId'):
        v=meta.get(key)
        if isinstance(v,str) and re.fullmatch(jobs.CID,v):
            return v
    return None


def invoke(action, args, meta, cfg):
    if action=='panel_context':
        app=LocalApp()
        cid=owner(meta)
        return dict(hosts=panel_hosts.picker(cfg),last_host=panel_hosts.previous(cfg).get('host'),
                    current=cid,local_projects=app.projects(),
                    **app.conversations())
    if action=='panel_tasks':
        return panel_tasks.tasks(cfg,args.get('before'))
    if action=='panel_sync_labels':
        return panel_tasks.sync_labels(cfg,args['host'],args.get('before'))
    if action=='panel_conversation':
        return panel_tasks.conversation(cfg,args['job_id'],args['side'])
    if action=='panel_jump':
        return panel_tasks.jump(cfg,args['job_id'],args['side'])
    if action=='panel_authorize':
        return panel_hosts.authorize(cfg,args['host'],args['project_id'])
    if action=='panel_history':
        return LocalApp().conversations(args.get('cursor',''))
    if action=='panel_remember':
        return panel_hosts.previous(cfg,args['host'],project_id=args.get('project_id'),model=args['model'])
    if action=='panel_options':
        h=panel_hosts.resolve(cfg,args['host'])
        prior=panel_hosts.previous(cfg,args['host'],remember_host=args.get('remember')=='yes')
        models=[]
        for mid in selection.catalog(h)['model_ids']:
            family,level=selection.split(mid)
            models.append(dict(id=mid,family=family,effort=level))
        try:
            default=selection.model_id(h)[0]
        except Fault:
            default=None
        projects=panel_hosts.projects(h)
        panel_tasks.remember_projects(cfg,args['host'],projects)
        return dict(projects=projects,models=models,default_model=default,previous=prior)
    check(action=='panel_send','unknown_tool')
    return submit(cfg,args,owner(meta))


def submit(cfg,a,current):
    check(cfg.get('callback_mode','sidecar')=='sidecar','sidecar_mode_required')
    mode=a['destination']
    check(mode in ('current','existing','new'),'invalid_recipient')
    check((mode=='existing')==('conversation' in a),'invalid_recipient')
    check(mode=='new' or not ('local_project' in a or 'local_title' in a),'invalid_recipient')
    check(mode!='current' or current,'missing_agy_conversation')
    title=a.get('title','').strip() or a['prompt'].strip().splitlines()[0][:60]
    check(0<len(title)<=160 and '\n' not in title,'invalid_title')
    route=selection.resolve(cfg,a['host'],project_id=a['project_id'],
                            model=a['model'],effort=a.get('effort'))
    app=LocalApp()
    # A timed-out iframe or a double click must not create a second local or remote conversation.
    with closing(jobs.db()) as c:
        c.execute('CREATE TABLE IF NOT EXISTS panel_requests (id TEXT PRIMARY KEY, created REAL, job TEXT)')
        c.execute('DELETE FROM panel_requests WHERE created<?',(time.time()-7*86400,))
        try:
            c.execute('INSERT INTO panel_requests(id,created) VALUES(?,?)',(a['request_id'],time.time()))
        except sqlite3.IntegrityError:
            raise Fault('duplicate_submission')
    if mode=='new':
        recipient=app.create(a.get('local_project'),a.get('local_title') or ('远程回执 · '+title)[:160])
    else:
        try:
            recipient=app.existing(current if mode=='current' else a['conversation'])
        except Fault:
            # No creation/dispatch was attempted. A refresh and retry is safe.
            with closing(jobs.db()) as c:
                c.execute('DELETE FROM panel_requests WHERE id=?',(a['request_id'],))
            raise
    result=jobs.dispatch(cfg,route['host'],title,a['prompt'],model=route['requested_model'],
                         project=route['project_id'],environment=route['environment_id'],
                         tags=['panel'],caller=recipient['id'],recipient_title=recipient['title'],
                         project_name=route['project'])
    with closing(jobs.db()) as c:
        c.execute('UPDATE panel_requests SET job=? WHERE id=?',(result['job_id'],a['request_id']))
    return {'job_id':result['job_id'],'recipient':recipient,'status':result['status'],
            'diagnostic':result.get('error'),'submitted':bool(result['remote_conversation_id'])}
