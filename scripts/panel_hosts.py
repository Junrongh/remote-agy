"""SSH picker for the human panel. Listing aliases never executes SSH."""
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import tempfile

import jobs
import selection
import transport
from transport import check


def aliases():
    root = (Path.home()/'.ssh').resolve()
    seen, names = set(), {}

    def visit(path, depth):
        try:
            path = path.resolve()
            if (depth > 12 or len(seen) >= 128 or path in seen or not path.is_relative_to(root)
                    or not path.is_file() or path.stat().st_size > 1048576):
                return
            seen.add(path)
            lines = path.read_text(encoding='utf-8-sig', errors='replace').splitlines()
        except (OSError, RuntimeError):
            return
        for line in lines:
            match = re.match(r'^\s*(Host|Include)(?:\s*=\s*|\s+)(.+)$', line, re.I)
            if not match:
                continue
            try:
                words = shlex.split(match[2], comments=True)
            except ValueError:
                continue
            for word in words:
                if match[1].lower() == 'host':
                    if re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_.-]{0,252}', word):
                        names.setdefault(word.lower(), word)
                else:
                    if word.startswith('~/.ssh/'):
                        word = word[7:]
                    if Path(word).anchor or '..' in Path(word).parts or '**' in word:
                        continue
                    try:
                        for child in root.glob(word):
                            visit(child, depth+1)
                    except (OSError, ValueError, RuntimeError):
                        continue
    visit(root/'config', 0)
    return list(names.values())


def picker(cfg):
    rows = selection.hosts(cfg)
    taken = {k.lower() for k in cfg['hosts']}
    taken.update(h['ssh_target'].lower() for h in cfg['hosts'].values())
    for name in aliases():
        if name.lower() in taken:
            continue
        key = 'ssh_' + hashlib.sha256(name.encode()).hexdigest()[:20]
        if key not in taken:
            rows.append(dict(host=key, ssh_alias=name, pending=True))
    return rows


def resolve(cfg, key):
    if key in cfg['hosts']:
        return cfg['hosts'][key]
    row = next((r for r in picker(cfg) if r.get('pending') and r['host']==key), None)
    check(row, 'unknown_host')
    return dict(ssh_target=transport.target(row['ssh_alias']), allowed_project_ids=[],
                default_model='gemini-4-hydrogen-low')


def projects(h):
    return [dict(project_id=pid, project=item['name'], folders=item['folder_count'],
                 default=pid==h.get('default_project_id'), allowed=pid in h['allowed_project_ids'])
            for pid,item in selection.call(h)['project_info'].items()
            if isinstance(pid,str) and re.fullmatch(r'[a-zA-Z0-9._-]{1,256}',pid)]


def _preferences(db):
    # The full catalogue ID already encodes the thinking level, including models without one.
    db.execute("""CREATE TABLE IF NOT EXISTS panel_routes (
        seq INTEGER PRIMARY KEY AUTOINCREMENT, host TEXT UNIQUE NOT NULL,
        fingerprint TEXT NOT NULL, project TEXT, model TEXT)""")


def _previous(db, key=None):
    where = ' WHERE host=?' if key else ''
    args = (key,) if key else ()
    row = db.execute('SELECT * FROM panel_routes'+where+' ORDER BY seq DESC LIMIT 1', args).fetchone()
    if row or not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='panel_requests'").fetchone():
        return row
    # Upgrade from the last actual panel dispatch. Agent and CLI jobs must not change the form.
    return db.execute("""SELECT host,fingerprint,project,requested_model AS model
                         FROM jobs JOIN panel_requests USING(job) WHERE cid IS NOT NULL"""
                      + (' AND host=?' if key else '')+' ORDER BY jobs.created DESC LIMIT 1',args).fetchone()


def previous(cfg, key=None, *, remember_host=False, project_id=None, model=None):
    """Read or atomically update one route. No SSH and no change to project permissions."""
    write = remember_host or project_id is not None or model is not None
    if not write and not jobs.dbpath().exists():
        return {}
    if write:
        check(key,'unknown_host')
        jobs.dbpath().parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    with closing(jobs.db()) as db:
        _preferences(db)
        if write:
            db.execute('BEGIN IMMEDIATE')
        row = _previous(db,key)
        if not key:
            if not row:
                return {}
            key = row['host']
        try:
            h = resolve(cfg,key)
        except transport.Fault:
            if write:
                raise
            return {}
        fingerprint = jobs.fingerprint(h)
        if not row or row['fingerprint']!=fingerprint:
            if not write:
                return {}
            row = dict(project=None,model=None)
        if project_id is not None:
            check(re.fullmatch(r'[a-zA-Z0-9._-]{1,256}',project_id),'invalid_project')
        if model is not None:
            check(model in selection.catalog(h)['model_ids'],'unsupported_model_or_effort')
        project_id = project_id or row['project']
        model = model or row['model']
        if write:
            db.execute('INSERT OR REPLACE INTO panel_routes(host,fingerprint,project,model) VALUES(?,?,?,?)',
                       (key,fingerprint,project_id,model))
            db.commit()
        return dict(host=key,project_id=project_id,model=model)


def authorize(cfg, key, pid):
    h = resolve(cfg,key)
    check(any(p['project_id']==pid for p in projects(h)), 'project_not_found_or_not_allowed')
    path = transport.config_path()
    check(path.is_absolute() and not path.is_symlink(), 'unsafe_config')
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    # Serialize plugin writers and refuse stale forms. Don't persist expanded environment variables.
    with closing(jobs.db()) as db:
        db.execute('BEGIN IMMEDIATE')
        if path.exists():
            check(transport.config()==cfg, 'host_config_changed')
            raw = path.read_bytes()
            doc = json.loads(raw.decode('utf-8-sig'))
            check(transport.expand(doc)==cfg, 'host_config_changed')
        else:
            check(not cfg['hosts'], 'host_config_changed')
            raw = None
            doc = dict(schema_version=1,callback_mode='sidecar',hosts={})
        if key not in doc['hosts']:
            check(resolve(cfg,key)==h, 'host_config_changed')
            doc['hosts'][key] = dict(h,allowed_project_ids=[pid],default_project_id=pid)
        elif pid not in h['allowed_project_ids']:
            doc['hosts'][key]['allowed_project_ids'].append(pid)
        transport.validate(transport.expand(doc))
        with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
            tmp = Path(f.name)
        try:
            tmp.write_text(json.dumps(doc,indent=2,ensure_ascii=False)+'\n', encoding='utf8')
            check(not path.is_symlink() and
                  (path.read_bytes() if path.exists() else None)==raw,'host_config_changed')
            os.replace(tmp,path)
        finally:
            tmp.unlink(missing_ok=True)
    return dict(host=key, project_id=pid)
