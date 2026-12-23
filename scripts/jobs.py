"""Persistent local task journal. The payload and receipts are never stored here."""
import hashlib
import json
import os
import re
import secrets
import shutil
import sqlite3
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path

from transport import Fault, call, check, config, config_path

ACTIVE = {'submitting', 'running', 'idle_pending', 'reconnecting'}
EVENTS = {'succeeded', 'failed', 'needs_input', 'unconfirmed', 'timeout', 'attention'}
CID = r'[a-fA-F0-9-]{36}'


def dbpath():
    return config_path().with_name('tasks.sqlite3')


def db():
    p = dbpath()
    check(not p.is_symlink(), 'unsafe_database')
    c = sqlite3.connect(p, timeout=10, isolation_level=None)
    c.row_factory = sqlite3.Row
    c.execute("""CREATE TABLE IF NOT EXISTS jobs (
        job TEXT PRIMARY KEY, host TEXT, fingerprint TEXT, project TEXT, environment TEXT,
        cid TEXT, path TEXT, callback TEXT, mode TEXT, state TEXT, run_state TEXT, updated TEXT,
        created REAL, deadline REAL, checked REAL, due REAL, idle REAL DEFAULT 0,
        error TEXT, attempts INTEGER DEFAULT 0, notify REAL DEFAULT 0, ack INTEGER DEFAULT 0,
        failures INTEGER DEFAULT 0, version INTEGER DEFAULT 0, requested_model TEXT)""")
    columns = dict(requested_model='TEXT', title='TEXT', project_name='TEXT',
                   device='TEXT', recipient_title='TEXT', finished='REAL')
    if columns.keys() - {col[1] for col in c.execute('PRAGMA table_info(jobs)')}:
        c.execute('BEGIN IMMEDIATE')
        try:
            for key in columns.keys() - {col[1] for col in c.execute('PRAGMA table_info(jobs)')}:
                c.execute(f'ALTER TABLE jobs ADD COLUMN {key} {columns[key]}')
            c.commit()
        except Exception:
            c.close()
            raise
    return c


def get(job):
    with closing(db()) as c:
        r = c.execute('SELECT * FROM jobs WHERE job=?', (job,)).fetchone()
        check(r, 'unknown_job')
        return dict(r)


def update(row, **values):
    if 'state' in values:
        if values['state'] in ACTIVE:
            values['finished'] = None
        elif row['state'] in ACTIVE:
            values['finished'] = time.time()
    with closing(db()) as c:
        setters = ','.join(k + '=?' for k in values)
        changed = c.execute('UPDATE jobs SET version=version+1,' + setters +
                            ' WHERE job=? AND version=?', (*values.values(), row['job'], row['version']))
        return bool(changed.rowcount)


def fingerprint(h):
    return hashlib.sha256(json.dumps([h['ssh_target'],h.get('remote_data_dir')]).encode()).hexdigest()


def host(cfg, name, project=None):
    check(name in cfg['hosts'], 'unknown_host')
    h = cfg['hosts'][name]
    project = project or h.get('default_project_id')
    check(project and project in h['allowed_project_ids'], 'project_not_allowed')
    return h, project


def binding(cfg, r):
    h, _ = host(cfg, r['host'], r['project'])
    check(fingerprint(h) == r['fingerprint'], 'host_config_changed')
    return h


def view(r):
    return dict(job_id=r['job'], host=r['host'], remote_conversation_id=r['cid'],
                project_id=r['project'], requested_model=r['requested_model'],
                run_state=r['run_state'], status=r['state'], updated=r['updated'],
                last_checked=r['checked'], callback_mode=r['mode'], error=r['error'],
                attempts=r['attempts'], acknowledged=bool(r['ack']), journal=dbpath().name)


def query(r):
    return {k:r[k] for k in ('job','project','environment','cid','path')} | {'op':'get'}


def classify(r, result, now):
    state = result.get('run_state')
    receipt = result.get('receipt', {})
    if receipt.get('status') == 'needs_input':
        return 'needs_input', 0
    if state == 'RUN_STATE_IDLE':
        if receipt:
            return receipt['status'], 0
        idle = r['idle'] or now
        return ('unconfirmed' if now-idle >= 30 else 'idle_pending'), idle
    if state in ('RUN_STATE_RUNNING','RUN_STATE_CANCELLING'):
        return 'running', 0
    return 'attention', 0


def apply(r, result, h):
    now = time.time()
    interval = h.get('poll_interval_seconds', 10)
    err = result.get('error')
    if err:
        n = r['failures'] + 1
        permanent = err in ('project_not_found','ambiguous_job','unsafe_path','identity_mismatch',
                            'project_mismatch','environment_mismatch','auth_failed','permission_denied',
                            'ssh_auth_failed','ssh_host_key','sensitive_output','invalid_request')
        update(r, state='attention' if permanent or n >= 4 else 'reconnecting',
               error=err, failures=n, due=now+min(interval*2**min(n-1,4),120))
    else:
        state, idle = classify(r, result, now)
        update(r, cid=result['cid'], run_state=result['run_state'], updated=result['updated'],
               state=state, checked=now, error=None, idle=idle, failures=0, due=now+interval)


def dispatch(cfg, name, title, prompt, model=None, project=None, environment=None,
             tags=None, path='receipt.md', callback=None, manual=False, *, caller=None,
             project_name=None, recipient_title=None):
    from local_app import label
    from selection import device_label
    h, project = host(cfg, name, project)
    current = caller if caller is not None else os.getenv('ANTIGRAVITY_CONVERSATION_ID', '')
    mode = 'manual' if manual else cfg.get('callback_mode','sidecar')
    check(not callback or callback == current, 'foreign_callback')
    check(mode == 'manual' or re.fullmatch(CID, current), 'local_conversation_required')
    check(re.fullmatch(r'[a-zA-Z0-9_-]{1,64}\.(md|json)', path), 'invalid_result_path')
    check(0 < len(title) <= 160 and prompt.strip() and len(prompt) <= 65536, 'invalid_input')
    check(len(tags or []) <= 12 and all(re.fullmatch(r'[\w.-]{1,64}', t) and
          not t.startswith('remote-agy-') for t in tags or []), 'invalid_tags')
    environment = environment or (h.get('default_environment_id') if project == h.get('default_project_id') else None)
    job = secrets.token_hex(12)
    now = time.time()
    with closing(db()) as c:
        c.execute("""INSERT INTO jobs
            (job,host,fingerprint,project,environment,path,callback,mode,state,created,deadline,due,requested_model,
             title,project_name,device,recipient_title)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (job,name,fingerprint(h),project,environment,path,current if mode=='sidecar' else '',
             mode,'submitting',now,now+h.get('timeout_seconds',3600),now+75,model or h.get('default_model'),
             label(title,'标题已隐藏',160),label(project_name,None,160),device_label(h) or name,
             label(recipient_title,None)))
    r = get(job)
    q = dict(query(r),op='create',title=title,prompt=prompt,model=model or h.get('default_model'),
             tags=tags or [])
    try:
        result = call(h,[q])[0]
    except Fault as e:
        result = {'error':str(e)}
    apply(r, result, h)
    return view(get(job))


def refresh(rows, h, force=False):
    active = []
    for r in rows:
        if not force and r['deadline'] <= time.time():
            update(r,state='timeout')
        else:
            active.append(r)
    if not active:
        return {}
    try:
        results = call(h, [query(r) for r in active])
    except Fault as e:
        results = [{'error':str(e)}] * len(active)
    for r, result in zip(active, results):
        if r['state'] in ACTIVE:
            apply(r, result, h)
    return dict(zip((r['job'] for r in active), results))


def retrieve(cfg, job, ack=False, *, caller=None):
    r = get(job)
    if ack and r['callback']:
        current = caller if caller is not None else os.getenv('ANTIGRAVITY_CONVERSATION_ID')
        check(r['callback'] == current, 'foreign_callback')
    data = refresh([r],binding(cfg,r),True)[job]
    r = get(job)
    result = view(r)
    if data.get('error'):
        result['lookup_error'] = data['error']
    else:
        result.update(data)
        if ack and r['state'] in EVENTS and (data.get('receipt') or r['state'] not in ('succeeded','failed','needs_input')):
            update(r,ack=1)
            result['acknowledged'] = bool(get(job)['ack'])
    return result


def notify(r):
    if (r['mode'] != 'sidecar' or r['ack'] or r['state'] not in EVENTS or
            r['attempts'] >= 3 or time.time() < r['notify']):
        return
    check(re.fullmatch(CID, r['callback']) and re.fullmatch('[0-9a-f]{24}', r['job']), 'bad_callback')
    if not update(r, attempts=r['attempts']+1, notify=time.time()+120):
        return
    message = 'REMOTE_AGY_FETCH_' + r['job'] + '_' + r['state'].upper()
    # A manually chosen inbox may have no prior instructions about this job.
    with closing(db()) as c:
        if (c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='panel_requests'").fetchone()
                and c.execute('SELECT 1 FROM panel_requests WHERE job=?',(r['job'],)).fetchone()):
            message += ' Call remote_agy_fetch with job_id ' + r['job'] + ' and summarize the receipt. Do not dispatch.'
    exe = shutil.which('agentapi')
    try:
        if exe and subprocess.run([exe, 'send-message', r['callback'], message], capture_output=True,
                                  timeout=20, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0)).returncode == 0:
            return
    except (OSError,subprocess.TimeoutExpired):
        pass
    latest = get(r['job'])
    if latest['version'] == r['version']+1:
        update(latest, error=r['error'] or 'callback_failed')


def tick(cfg):
    groups = {}
    now = time.time()
    with closing(db()) as c:
        # Release the read cursor before claiming tasks through a separate connection.
        rows = c.execute("""SELECT * FROM jobs WHERE mode='sidecar' AND ack=0
                            AND state IN ('submitting','running','reconnecting','idle_pending')
                            AND (due<=? OR deadline<=?)""", (now,now)).fetchall()
        for row in rows:
            r = dict(row)
            if r['state'] not in ACTIVE:
                continue
            try:
                binding(cfg, r)
            except Fault as e:
                update(r, state='attention', error=str(e))
                continue
            if update(r, due=now+90):
                groups.setdefault(r['host'],[]).append(get(r['job']))
    def poll(item):
        key, batch = item
        for start in range(0,len(batch),8):
            refresh(batch[start:start+8],cfg['hosts'][key])
    if groups:
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(poll,groups.items()))
    with closing(db()) as c:
        for row in c.execute("""SELECT * FROM jobs WHERE mode='sidecar' AND ack=0
                                AND attempts<3 AND notify<=?""",(time.time(),)).fetchall():
            notify(dict(row))


def control(cfg, job, action):
    r = get(job)
    if action == 'cancel':
        check(update(r,state='stopped',ack=1), 'retry_control')
        return dict(view(get(job)), remote_cancelled=False)
    h = binding(cfg,r)
    if action == 'resume':
        check(update(r,state='running',deadline=time.time()+h.get('timeout_seconds',3600),
                     due=0,failures=0,attempts=0,notify=0,ack=0,idle=0,error=None), 'retry_control')
    if action == 'wait':
        check(r['mode'] == 'waiter', 'not_waiter')
        while r['state'] in ACTIVE:
            refresh([r],h)
            r=get(job)
            if r['state'] in ACTIVE:
                time.sleep(max(1,min(r['due'],r['deadline'])-time.time()))
    return retrieve(cfg,job)


def watcher():
    while True:
        try:
            if config_path().exists() and dbpath().exists():
                tick(config())
        except Exception as exc:
            print('remote-agy tracker:',type(exc).__name__,flush=True)
            time.sleep(15)
        time.sleep(2)
