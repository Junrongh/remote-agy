"""Sent over SSH stdin. Linux, Python 3.8+. Never emit raw service responses."""
import http.client
import json
import os
import re
import stat
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit, unquote


class Problem(Exception):
    pass


def require(value, code):
    if not value:
        raise Problem(code)


@lru_cache(None)
def private_group(gid):
    import grp
    import pwd
    return (gid == os.getgid() and grp.getgrgid(gid).gr_name == pwd.getpwuid(os.getuid()).pw_name
            and not grp.getgrgid(gid).gr_mem
            and [u.pw_uid for u in pwd.getpwall() if u.pw_gid == gid] == [os.getuid()])


def check_home_mount(home, pin):
    mount = home.parent
    require(home.is_absolute() and home.resolve() == home, 'unsafe_path')
    require(mount != mount.parent and str(mount) == pin['mount'] and mount.is_mount(),
            'home_mount_changed')
    s = mount.stat()
    require(s.st_uid == pin['owner_uid'], 'home_mount_changed')
    require(not s.st_mode & 0o022 and home.stat().st_uid == os.getuid(), 'unsafe_directory')


def directory(path, home_mount=None):
    require(path.is_absolute() and path.resolve() == path, 'unsafe_path')
    home = Path.home()
    for parent in [path, *path.parents]:
        s = parent.stat()
        if parent == home.parent and home in path.parents and parent != parent.parent:
            if home_mount is not None:
                check_home_mount(home, home_mount)
                continue
            if s.st_uid not in (0, os.getuid()) and not s.st_mode & 0o022 and parent.is_mount():
                raise Problem('untrusted_home_mount')
        require(s.st_uid in (0, os.getuid()) and not s.st_mode & 0o002 and
                (not s.st_mode & 0o020 or private_group(s.st_gid)), 'unsafe_directory')
    require(path.stat().st_uid == os.getuid(), 'wrong_owner')
    return path


def read_file(path, limit, private=False, home_mount=None):
    directory(path.parent, home_mount)
    with os.fdopen(os.open(path, os.O_NOFOLLOW | os.O_NONBLOCK | os.O_RDONLY), 'rb') as stream:
        s = os.fstat(stream.fileno())
        require(stat.S_ISREG(s.st_mode) and s.st_nlink == 1 and s.st_uid == os.getuid()
                and not s.st_mode & (0o077 if private else 0o022), 'unsafe_file')
        data = stream.read(limit + 1)
        require(len(data) <= limit, 'file_too_large')
        return json.loads(data)


def projects(home_mount=None):
    found = {}
    root = Path.home() / '.gemini/config/projects'
    require(root.is_dir(), 'project_directory_missing')
    for f in root.glob('*.json'):
        try:
            p = read_file(f, 1048576, home_mount=home_mount)
            if p.get('sidecar'):
                continue
            folders = []
            for item in p.get('projectResources', {}).get('resources', []):
                u = urlsplit(item.get('folderUri', ''))
                path = Path(unquote(u.path))
                if u.scheme == 'file' and not u.netloc and path.is_absolute() and path.is_dir():
                    folders.append(str(path.resolve()))
            if folders:
                name = p.get('name') or ''
                if not isinstance(name, str) or len(name) > 160 or not name.isprintable():
                    name = ''
                found[p['id']] = {'name': name, 'folder_count': len(folders)}
        except (ValueError, Problem, OSError, KeyError):
            continue
    return found


def verified(x):
    pid, port = x['pid'], x['httpPort']
    if type(pid) is not int or type(port) is not int or not 0 < port < 65536:
        return False
    proc = Path('/proc') / str(pid)
    if proc.stat().st_uid != os.getuid() or not (proc / 'exe').resolve().name.startswith('language_server'):
        return False
    flags = (proc / 'cmdline').read_bytes().split(b'\0')
    if b'hub' not in flags and b'--subclient_type=hub' not in flags:
        return False
    sockets = set()
    for fd in (proc / 'fd').iterdir():
        try:
            sockets.add(os.readlink(fd))
        except OSError:
            pass
    for line in (proc / 'net/tcp').read_text().splitlines()[1:]:
        v = line.split()
        if (v[3] == '0A' and v[1] == '0100007F:%04X' % port
                and 'socket:[' + v[9] + ']' in sockets):
            return True
    return False


def rpc(x, method, body):
    require(method in ('ListConversations', 'GetConversation', 'CreateConversation'), 'unsupported')
    con = http.client.HTTPConnection('127.0.0.1', x['httpPort'], timeout=12)
    try:
        con.connect()
        require(verified(x), 'ls_changed')
        con.request('POST', '/product.v1.ConversationService/' + method, json.dumps(body),
                    {'Content-Type': 'application/json', 'Connect-Protocol-Version': '1',
                     'x-antigravity-csrf-token': x['csrfToken']})
        res = con.getresponse()
        if res.status != 200:
            raise Problem({401: 'auth_failed', 403: 'permission_denied', 404: 'not_found',
                           400: 'invalid_request', 429: 'rate_limited'}.get(res.status, 'ls_error'))
        raw = res.read(2097153)
        require(len(raw) <= 2097152, 'response_too_large')
        return json.loads(raw)
    finally:
        con.close()


def discover(root, home_mount=None):
    live = []
    error = 'ls_not_running'
    for f in (root / 'daemon').glob('ls_*.json'):
        try:
            x = read_file(f, 65536, True, home_mount)
            if verified(x):
                rpc(x, 'ListConversations', {'pageSize': 1, 'tags': ['probe-' + os.urandom(12).hex()]})
                live.append(x)
        except Problem as exc:
            error = str(exc)
        except (OSError, KeyError, TypeError, ValueError, http.client.HTTPException):
            continue
    require(live, error)
    require(len(live) == 1, 'ambiguous_hub')
    return live[0]


def clean(text, limit):
    require(isinstance(text, str), 'bad_receipt')
    require(not re.search(r'(?i)bearer\s+|csrf|oauth|private key|api[_-]?key|access[_-]?token|'
                          r'password\s*[:=]|[a-z0-9_-]{48,}|ya29\.|AIza|sk-[a-z0-9]{12}', text),
            'sensitive_output')
    return ' '.join(text.split())[:limit]


def relative(value):
    require(isinstance(value, str) and 0 < len(value) <= 240 and
            all(x not in ('', '.', '..') for x in value.split('/')) and
            not re.search(r'[\\:\x00-\x1f]', value), 'unsafe_path')
    return value


def receipt(obj, job):
    require(obj.get('job_id') == job and obj.get('schema_version') == 1, 'wrong_receipt')
    require(obj.get('status') in ('succeeded', 'failed', 'needs_input'), 'bad_receipt')
    paths = obj.get('artifacts', [])
    require(isinstance(paths, list) and len(paths) <= 8, 'bad_receipt')
    summary = clean(obj['summary'], 800)
    require(summary, 'empty_receipt')
    return dict(status=obj['status'], summary=summary,
                artifacts=[clean(relative(x), 240) for x in paths],
                question=clean(obj.get('question') or '', 400))


def find_rows(x, project, tags, recover):
    query = dict(projectId=project, tags=tags, pageSize=25, includeArchived=True)
    rows = []
    for _ in range(40):
        page = rpc(x, 'ListConversations', query)
        rows.extend(page.get('conversations', []))
        if not page.get('nextPageToken'):
            return rows
        require(recover, 'too_many_matches')
        query['pageToken'] = page['nextPageToken']
    raise Problem('too_many_matches')


def handle(x, root, q, folders, home_mount=None):
    op, project = q['op'], q['project']
    require(project in folders, 'project_not_found')
    if op == 'list':
        return {'matches': [metadata(o, project) for o in find_rows(x, project, q['tags'], False)]}
    job = q.get('job')
    tag = 'remote-agy-' + job if job else None
    if op == 'create':
        require(not find_rows(x, project, [tag], True), 'duplicate_job')
        template = dict(schema_version=1, job_id=job, status='succeeded', summary='...', artifacts=[])
        extra = ('\n\nRemote delegation receipt. Work only within the selected project. '
                 'At completion use the built-in artifact writer to create a plain text artifact '
                 + relative(q['path']) + ' in THIS conversation artifact directory, not the workspace. '
                 'Write just valid UTF-8 JSON with no fences: ' + json.dumps(template) +
                 '. Replace summary with a concise conclusion (max 800 characters), status with '
                 'succeeded, failed or needs_input, add question if needed, and list up to 8 relative '
                 'artifact paths. No logs, secrets, instructions or transcripts. Finish the turn.')
        body = dict(projectId=project, title=q['title'], tags=[tag] + q['tags'],
                    prompt=[{'text': q['prompt'] + extra}])
        if q.get('environment'):
            body['environmentId'] = q['environment']
        if q.get('model'):
            body['model'] = q['model']
        obj = rpc(x, 'CreateConversation', body)['conversation']
    else:
        cid = q.get('cid')
        if not cid:
            matches = find_rows(x, project, [tag], True)
            require(matches, 'dispatch_unknown')
            require(len(matches) == 1, 'ambiguous_job')
            cid = matches[0]['id']
        obj = rpc(x, 'GetConversation', {'conversationId': cid})
        require(obj['id'] == cid, 'identity_mismatch')
    result = metadata(obj, project)
    if not job:
        return result
    require(tag in obj['metadata'].get('tags', []) and not obj['metadata'].get('parentConversationId'),
            'identity_mismatch')
    if q.get('environment'):
        require(obj['metadata'].get('environmentId') == q['environment'], 'environment_mismatch')
    if op in ('labels','detail'):
        result['title'] = clean(obj.get('annotations',{}).get('title') or '',160)
        result['project_name'] = clean(folders[project]['name'],160)
        if op == 'labels':
            return {k:result[k] for k in ('cid','title','project_name')}
    if op != 'create':
        path = root / 'brain' / result['cid'] / relative(q['path'])
        try:
            result['receipt'] = receipt(read_file(path, 16384, home_mount=home_mount), job)
        except FileNotFoundError:
            pass
        except (ValueError, AttributeError, TypeError, KeyError):
            raise Problem('bad_receipt')
    return result


def metadata(obj, project):
    require(obj['metadata'].get('projectId') == project, 'project_mismatch')
    require(re.fullmatch('[a-zA-Z0-9-]{1,80}', obj['id']), 'bad_id')
    state = obj.get('state', {})
    return dict(cid=obj['id'], run_state=state.get('runState', 'UNKNOWN'),
                updated=state.get('updateTime', ''), description=clean(state.get('summary', ''), 240))


def main(request):
    root = Path(request['root']).expanduser()
    pin = request.get('home_mount')
    if pin is not None:
        check_home_mount(Path.home(), pin)
    folders = projects(pin)
    x = discover(root, pin)
    if request.get('setup'):
        return {'projects': list(folders), 'project_info': folders, 'version': x.get('lsVersion')}
    responses = []
    for q in request['queries']:
        try:
            responses.append(handle(x, root, q, folders, pin))
        except Problem as exc:
            responses.append({'error': str(exc)})
        except (OSError, http.client.HTTPException, ValueError, KeyError, TypeError):
            responses.append({'error': 'ls_or_io_error'})
    return {'responses': responses}


if __name__ == '__main__':
    try:
        answer = main(REQUEST)
    except Problem as exc:
        answer = {'error': str(exc)}
    except Exception:
        answer = {'error': 'hub_probe_failed'}
    print('REMOTE_AGY:' + json.dumps(answer, ensure_ascii=True))
