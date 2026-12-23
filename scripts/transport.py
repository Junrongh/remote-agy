"""User-owned configuration and non-interactive OpenSSH transport."""
import json
import os
import re
import subprocess
from pathlib import Path


class Fault(Exception):
    pass


def check(ok, code='invalid_config'):
    if not ok:
        raise Fault(code)


def config_path():
    base = Path(os.getenv('XDG_CONFIG_HOME') or Path.home() / '.config')
    return Path(os.getenv('REMOTE_AGY_CONFIG') or base / 'remote-agy/hosts.json').expanduser()


def expand(value):
    if isinstance(value, list):
        return [expand(v) for v in value]
    if isinstance(value, dict):
        return {k: expand(v) for k, v in value.items()}
    if isinstance(value, str) and value.startswith('$'):
        match = re.fullmatch(r'\$\{(REMOTE_AGY_[A-Z0-9_]+)\}', value)
        check(match and os.getenv(match[1]), 'missing_variable')
        return os.environ[match[1]]
    return value


def target(value):
    check(isinstance(value, str) and re.fullmatch(
        r'(?:[a-zA-Z0-9_][\w.-]*@)?[a-zA-Z0-9_][\w.-]*', value, re.ASCII), 'invalid_target')
    return value


def validate(config):
    check(set(config) <= {'schema_version', 'callback_mode', 'hosts'} and
          config.get('schema_version') == 1 and config.get('hosts'))
    check(config.get('callback_mode', 'sidecar') in ('sidecar', 'manual', 'waiter'))
    for name, h in config['hosts'].items():
        check(re.fullmatch(r'[a-zA-Z0-9_-]{1,64}', name))
        check(set(h) <= {'ssh_target', 'remote_data_dir', 'default_project_id',
                         'default_environment_id', 'default_model', 'allowed_project_ids',
                         'allowed_model_ids', 'default_effort',
                         'poll_interval_seconds', 'timeout_seconds', 'ssh_options'})
        target(h['ssh_target'])
        check(isinstance(h['allowed_project_ids'], list) and h['allowed_project_ids'])
        check(all(isinstance(p, str) and p for p in h['allowed_project_ids']))
        check(not h.get('default_project_id') or h['default_project_id'] in h['allowed_project_ids'])
        if 'allowed_model_ids' in h:
            ids = h['allowed_model_ids']
            check(isinstance(ids, list) and ids and all(isinstance(v, str) and
                  re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_.:-]{0,127}', v) for v in ids))
        check(h.get('default_effort') in (None, 'none','low','medium','high','xhigh','max'))
        for key, low, high in [('poll_interval_seconds', 5, 300), ('timeout_seconds', 15, 604800)]:
            val = h.get(key, low)
            check(type(val) is int and low <= val <= high)
        for k, val in h.get('ssh_options', {}).items():
            check(k in ('ConnectTimeout', 'ServerAliveInterval', 'ServerAliveCountMax')
                  and type(val) is int and 1 <= val <= 120)
    return config


def config():
    path = config_path()
    check(path.is_file(), 'config_missing')
    check(path.is_absolute() and not path.is_symlink(), 'unsafe_config')
    if os.name != 'nt':
        check(path.stat().st_uid == os.getuid() and not path.stat().st_mode & 0o077, 'unsafe_config')
    return validate(expand(json.loads(path.read_text(encoding='utf-8-sig'))))


def trusted_home_mount(h):
    """Allow an explicit owner pin even before an SSH alias has any approved project."""
    path = config_path().with_name('trusted-home-mounts.json')
    error = 'invalid_mount_config'
    try:
        check(path.is_absolute() and not path.is_symlink(), error)
        if not path.exists():
            return None
        s = path.stat()
        check(path.is_file() and s.st_size <= 65536, error)
        if os.name != 'nt':
            check(s.st_uid == os.getuid() and not s.st_mode & 0o077, error)
        pins = json.loads(path.read_text(encoding='utf-8-sig'))
    except (OSError, ValueError):
        raise Fault(error) from None
    check(isinstance(pins, dict), error)
    alias = target(h['ssh_target'])
    if alias not in pins:
        return None
    pin = pins[alias]
    check(isinstance(pin, dict) and set(pin) == {'mount', 'owner_uid'} and
          isinstance(pin['mount'], str) and pin['mount'].startswith('/') and pin['mount'] != '/' and
          type(pin['owner_uid']) is int and 0 < pin['owner_uid'] < 2**32-1, error)
    return pin


def ssh_args(h):
    options = dict(BatchMode='yes', StrictHostKeyChecking='yes', ClearAllForwardings='yes',
                   ForwardAgent='no', ForwardX11='no', UpdateHostKeys='no', ControlPath='none',
                   RemoteCommand='none', ConnectTimeout=10, ServerAliveInterval=15, ServerAliveCountMax=3)
    for key in ('ConnectTimeout', 'ServerAliveInterval', 'ServerAliveCountMax'):
        if key in h.get('ssh_options', {}):
            options[key] = h['ssh_options'][key]
    args = ['ssh', '-T']
    for k, v in options.items():
        args.extend(['-o', f'{k}={v}'])
    return args + [target(h['ssh_target']), 'python3 -IB -']


def call(h, queries=None):
    payload = dict(root=h.get('remote_data_dir', '~/.gemini/antigravity'),
                   setup=queries is None, queries=queries, home_mount=trusted_home_mount(h))
    source = Path(__file__).with_name('hub.py').read_text(encoding='utf-8')
    code = 'import json\nREQUEST=json.loads(' + repr(json.dumps(payload)) + ')\n' + source
    keep = {'PATH','HOME','USERPROFILE','SYSTEMROOT','WINDIR','COMSPEC','PATHEXT','TEMP','TMP',
            'HOMEDRIVE','HOMEPATH','USER','USERNAME','SSH_AUTH_SOCK','LANG','LOCALAPPDATA','APPDATA',
            'PROGRAMDATA','PROGRAMFILES','PROGRAMFILES(X86)','SYSTEMDRIVE','USERDOMAIN','COMPUTERNAME',
            'ALLUSERSPROFILE','OS','PROCESSOR_ARCHITECTURE'}
    env = {k:v for k,v in os.environ.items() if k.upper() in keep}
    try:
        p = subprocess.run(ssh_args(h), input=code.encode(), capture_output=True, env=env,
                           timeout=h.get('ssh_options', {}).get('ConnectTimeout', 10)+45,
                           creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    except subprocess.TimeoutExpired:
        raise Fault('ssh_timeout')
    except OSError:
        raise Fault('ssh_unavailable')
    if p.returncode:
        for s, code in [(b'Permission denied','ssh_auth_failed'),(b'Host key verification','ssh_host_key'),
                        (b'python3:', 'remote_python_missing'), (b'Could not resolve','ssh_dns')]:
            if s in p.stderr:
                raise Fault(code)
        raise Fault('ssh_failed')
    lines = [v for v in p.stdout.splitlines() if v.startswith(b'REMOTE_AGY:')]
    check(len(lines) == 1, 'invalid_response')
    data = json.loads(lines[0].split(b':', 1)[1])
    check('error' not in data, data.get('error'))
    if queries is None:
        return data
    check(len(data['responses']) == len(queries), 'invalid_response')
    return data['responses']


def setup(alias, ssh_target, project=None):
    path = config_path()
    check(not path.exists(), 'config_exists')
    h = dict(ssh_target=target(ssh_target), default_model='gemini-4-hydrogen-low',
             poll_interval_seconds=10, timeout_seconds=3600)
    info = call(h)
    if not project:
        check(len(info['projects']) == 1, 'select_project_explicitly')
        project = info['projects'][0]
    check(project in info['projects'], 'project_not_found')
    h.update(allowed_project_ids=[project], default_project_id=project)
    doc = validate(dict(schema_version=1, callback_mode='sidecar', hosts={alias:h}))
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), 'w') as f:
        json.dump(doc, f, indent=2)
    return dict(configured=alias, hub_version=info['version'])
