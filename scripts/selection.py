"""Resolve explicit routing choices without creating an AGY conversation."""
import re

from transport import call, check

EFFORTS = ('none', 'low', 'medium', 'high', 'xhigh', 'max')
# Known ID spellings, not an entitlement check. Hosts may replace this list.
FAMILIES = {
    'gemini-4-hydrogen': ('low','medium','high','xhigh'),
    'gemini-4-neon': ('low','medium','high','xhigh'),
    'gemini-4-carbon': ('low','medium','high'),
    'gemini-helium': ('low','medium','high','xhigh'),
    'claude-opus-5-5': ('low','medium','high'),
    'claude-sonnet-5-5': ('low','medium','high'),
}
KNOWN = [f'{family}-{level}' for family, levels in FAMILIES.items() for level in levels]
KNOWN += ['gemini-pro-orchestrator', 'gemini-pro-orchestrator-neon']
ALIASES = {short: family for family in FAMILIES if family.startswith('gemini-')
           for short in (family.split('-')[-1], 'gemini-' + family.split('-')[-1])}


def host_key(cfg, device):
    found = [key for key, h in cfg['hosts'].items() if device in (key,h['ssh_target'])]
    check(found, 'unknown_host')
    check(len(found) == 1, 'ambiguous_host')
    return found[0]


def device_label(h):
    value = h['ssh_target']
    return value if re.fullmatch(r'[a-zA-Z_][a-zA-Z0-9_.-]*',value) else None


def hosts(cfg):
    return [dict(host=key,ssh_alias=device_label(h),default_model=h.get('default_model'),
                 default_effort=h.get('default_effort') or split(h.get('default_model') or '')[1],
                 allowed_projects=len(h['allowed_project_ids'])) for key,h in cfg['hosts'].items()]


def split(value):
    family, _, suffix = value.rpartition('-')
    return (family,suffix) if family and suffix in EFFORTS else (value,None)


def catalog(h):
    return dict(source='host_config' if 'allowed_model_ids' in h else 'known_ids',
                remote_availability_verified=False, model_ids=h.get('allowed_model_ids',KNOWN))


def model_id(h, model=None, effort=None):
    check(effort is None or effort in EFFORTS, 'invalid_effort')
    default = h.get('default_model')
    if not model and not default:
        check(not effort and not h.get('default_effort') and not h.get('allowed_model_ids'),
              'model_required')
        return None, None
    raw = model or default
    check(isinstance(raw,str) and raw, 'invalid_model')
    base, pinned = split(raw)
    base = ALIASES.get(base,base)
    if model and pinned:
        check(not effort or effort == pinned, 'model_effort_conflict')
    if not model and not effort and pinned and h.get('default_effort'):
        check(pinned == h['default_effort'], 'default_effort_conflict')
    level = effort or pinned or h.get('default_effort')
    if model and not level and default:
        fallback, default_level = split(default)
        if ALIASES.get(fallback,fallback) == base:
            level = default_level
    ids = catalog(h)['model_ids']
    if not level and any(split(x)[0] == base and split(x)[1] for x in ids):
        check(False, 'effort_required')
    exact = base + '-' + level if level else base
    check(exact in ids, 'unsupported_model_or_effort')
    return exact, level


def project_list(h):
    info = call(h)
    return [dict(project_id=pid,project=item['name'],folders=item['folder_count'],
                 default=pid == h.get('default_project_id'))
            for pid,item in info['project_info'].items() if pid in h['allowed_project_ids']]


def resolve(cfg, device, project=None, project_id=None, model=None, effort=None,
            environment_id=None):
    key = host_key(cfg,device)
    h = cfg['hosts'][key]
    exact, level = model_id(h,model,effort)
    check(not (project is not None and project_id is not None), 'conflicting_project')
    if project is None:
        pid = project_id if project_id is not None else h.get('default_project_id')
        check(pid, 'project_required')
        check(pid in h['allowed_project_ids'], 'project_not_allowed')
    else:
        check(project.strip(), 'project_required')
    rows = [r for r in project_list(h) if (r['project'] == project if project is not None
                                          else r['project_id'] == pid)]
    check(rows, 'project_not_found_or_not_allowed')
    check(len(rows) == 1, 'ambiguous_project_use_id')
    row = rows[0]
    env = environment_id or (h.get('default_environment_id') if row['default'] else None)
    return dict(host=key,ssh_alias=device_label(h),project=row['project'],
                project_id=row['project_id'],project_verified=True,folders=row['folders'],
                environment_id=env,requested_model=exact,effort=level,
                model_source=catalog(h)['source'] if exact else 'server_default',
                remote_model_verified=False)
