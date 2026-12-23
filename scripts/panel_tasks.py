"""Panel history and navigation. Never acknowledge receipts or advance the tracker."""
from contextlib import closing
import os
from pathlib import Path
import re
import subprocess
import sys
import jobs
import selection
import transport
from local_app import LocalApp, label, brief
from transport import check, Fault

PAGE = 25


def remember_projects(cfg, key, projects):
    """Backfill labels only for legacy rows matching the verified host and project."""
    if key not in cfg['hosts'] or not jobs.dbpath().exists():
        return
    fingerprint=jobs.fingerprint(cfg['hosts'][key])
    with closing(jobs.db()) as db:
        db.executemany('UPDATE jobs SET project_name=? WHERE host=? AND fingerprint=? '
                       'AND project=? AND project_name IS NULL',
                       [(label(p['project'],None,160),key,fingerprint,p['project_id'])
                        for p in projects if p['allowed'] and p['project']])


def jump(cfg, job, side):
    row = jobs.get(job)
    check(side in ('local','remote'),'invalid_arguments')
    if side=='remote':
        jobs.binding(cfg,row)
    cid = row['cid'] if side=='remote' else row['callback']
    if sys.platform!='win32' or not re.fullmatch(jobs.CID,cid or ''):
        return dict(opened=False)
    try:
        port=LocalApp().endpoint['httpPort']
        shell=Path(os.environ['SystemRoot'])/'System32/WindowsPowerShell/v1.0/powershell.exe'
        command=[str(shell),'-NoProfile','-NonInteractive','-File',
                 str(Path(__file__).with_name('open_conversation.ps1')),
                 '-Conversation',cid,'-Side',side,'-Port',str(port)]
        result=subprocess.run(command,timeout=7,capture_output=True,
                              creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        return dict(opened=result.returncode==0)
    except (Fault, OSError, subprocess.SubprocessError):
        return dict(opened=False)


def tasks(cfg, before=None):
    if not jobs.dbpath().exists():
        return dict(items=[],cursor=None)
    with closing(jobs.db()) as db:
        where = 'WHERE rowid < ?' if before else ''
        rows = db.execute(f'SELECT rowid,* FROM jobs {where} ORDER BY rowid DESC LIMIT ?',
                          ([int(before)] if before else [])+[PAGE+1]).fetchall()
    items = []
    for r in rows[:PAGE]:
        active = r['state'] in jobs.ACTIVE
        end = None if active else r['finished'] or r['checked']
        device = r['device']
        try:
            h = jobs.binding(cfg,r)
            device = device or selection.device_label(h)
        except Fault:
            pass
        model, effort = selection.split(r['requested_model'] or '')
        items.append(dict(job=r['job'], title=r['title'], device=device or r['host'],
                          host=r['host'], project=r['project_name'], project_id=r['project'],
                          model=model, effort=effort, state=r['state'], active=active,
                          created=r['created'], end=end, estimated=bool(end and not r['finished']),
                          cid=r['cid'], callback=r['callback'], recipient=r['recipient_title'],
                          error=r['error'], ack=bool(r['ack'])))
    return dict(items=items,cursor=str(rows[PAGE-1]['rowid']) if len(rows)>PAGE else None)


def sync_labels(cfg, key, before=None):
    """Only query the explicitly selected host and the current page of old jobs."""
    data = tasks(cfg,before)
    rows = []
    for item in data['items']:
        if item['host']==key and item['cid'] and not item['title']:
            r = jobs.get(item['job'])
            jobs.binding(cfg,r)
            rows.append(r)
    missing = []
    if rows:
        responses = transport.call(cfg['hosts'][key],[dict(jobs.query(r),op='labels') for r in rows])
        with closing(jobs.db()) as db:
            for row,v in zip(rows,responses):
                if v.get('error')=='not_found':
                    missing.append(row['job'])
                    continue
                check(not v.get('error') and v.get('cid')==row['cid'],'label_lookup_failed')
                db.execute('UPDATE jobs SET title=COALESCE(title,?),project_name=COALESCE(project_name,?) '
                           'WHERE job=? AND cid=?',(label(v.get('title'),None,160),
                           label(v.get('project_name'),None,160),row['job'],row['cid']))
    return dict(missing=missing)


def conversation(cfg, job, side):
    r = jobs.get(job)
    if side=='local':
        cid = r['callback']
        check(cid and re.fullmatch(jobs.CID,cid),'invalid_recipient')
        app = LocalApp()
        obj = app.rpc('GetConversation',{'conversationId':cid})
        check(obj.get('id')==cid and not obj.get('metadata',{}).get('parentConversationId'),
              'invalid_recipient')
        info = brief(obj)
        state = obj.get('state',{})
        return dict(cid=cid, title=info['title'], project=app.projects().get(info['project']),
                    updated=info['updated'],run_state=state.get('runState'),
                    summary=label(state.get('summary'),'',400))
    check(side=='remote' and r['cid'],'missing_remote_conversation')
    result = transport.call(jobs.binding(cfg,r),[dict(jobs.query(r),op='detail')])[0]
    check(not result.get('error'),result.get('error'))
    check(result.get('cid')==r['cid'],'identity_mismatch')
    receipt = result.get('receipt') or {}
    return dict(cid=r['cid'],title=label(result.get('title'),r['title'],160),
                project=label(result.get('project_name'),r['project_name'],160),
                run_state=result.get('run_state'),updated=result.get('updated'),
                summary=label(receipt.get('summary') or result.get('description'),'',800),
                question=label(receipt.get('question'),'',400),
                artifacts=[label(s,'路径已隐藏',240) for s in receipt.get('artifacts',[])[:8]])
