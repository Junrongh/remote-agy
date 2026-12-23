"""CLI entry point. Python 3.10+."""
import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import jobs
import selection
from transport import Fault, call, check, config, setup


class Parser(argparse.ArgumentParser):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, allow_abbrev=False, **kwargs)

    def error(self, message):
        raise Fault('invalid_arguments_use_help')


def run():
    p = Parser(prog='remote-agy')
    sub = p.add_subparsers(dest='action', required=True)
    s = sub.add_parser('setup')
    s.add_argument('host')
    s.add_argument('ssh_target')
    s.add_argument('--project-id')
    sub.add_parser('hosts')
    for command in ('projects','models'):
        sub.add_parser(command).add_argument('host')
    smoke = sub.add_parser('smoke',help='dispatch one read-only directory count task from the local App')
    d = sub.add_parser('dispatch', help='read the task from UTF-8 stdin')
    for parser in (d, smoke, sub.add_parser('plan',help='read-only route check')):
        parser.add_argument('host', help='configured host key or exact SSH target')
        group = parser.add_mutually_exclusive_group()
        group.add_argument('--project',help='exact remote project name')
        group.add_argument('--project-id')
        parser.add_argument('--environment-id')
        parser.add_argument('--model')
        parser.add_argument('--effort',choices=selection.EFFORTS)
    d.add_argument('--title', required=True)
    d.add_argument('--callback-conv-id')
    d.add_argument('--tag',action='append')
    d.add_argument('--result-path',default='receipt.md')
    d.add_argument('--manual',action='store_true')
    for action in ('status','fetch','result','wait','resume','cancel'):
        s = sub.add_parser(action)
        s.add_argument('job')
    for action in ('lookup','doctor'):
        s = sub.add_parser(action)
        s.add_argument('host')
        if action == 'lookup':
            s.add_argument('--project-id')
            g = s.add_mutually_exclusive_group(required=True)
            g.add_argument('--conversation-id')
            g.add_argument('--tag',action='append')
    sub.add_parser('list')
    sub.add_parser('watch')
    a = p.parse_args()
    if a.action == 'setup':
        return setup(a.host,a.ssh_target,a.project_id)
    if a.action == 'watch':
        return jobs.watcher()
    cfg = config()
    if a.action == 'hosts':
        return selection.hosts(cfg)
    if hasattr(a,'host'):
        a.host = selection.host_key(cfg,a.host)
    if a.action == 'projects':
        return selection.project_list(cfg['hosts'][a.host])
    if a.action == 'models':
        return selection.catalog(cfg['hosts'][a.host])
    if a.action in ('plan','dispatch','smoke'):
        if a.action == 'smoke' and not a.model and not a.effort:
            a.model = 'gemini-4-hydrogen-low'
        route = selection.resolve(cfg,a.host,a.project,a.project_id,a.model,a.effort,a.environment_id)
        if a.action == 'plan':
            return route
        if a.action == 'smoke':
            args = dict(title='Remote AGY smoke', tags=['smoke-loop'],prompt=(
                'Use shell to count only top-level regular files and directories in the default '
                'working directory, excluding the root itself. Use find with maxdepth 1 and mindepth 1. '
                'No workspace edits or reading contents. Report only files=N dirs=M in the receipt '
                'summary. Leave artifacts list empty.'))
        else:
            args = dict(title=a.title,prompt=sys.stdin.buffer.read(262145).decode('utf-8-sig'),
                        tags=a.tag,path=a.result_path,callback=a.callback_conv_id,manual=a.manual)
        result = jobs.dispatch(cfg,a.host,model=route['requested_model'],project=route['project_id'],
                               project_name=route['project'],environment=route['environment_id'],**args)
        return dict(result,route=route)
    if a.action == 'list':
        with jobs.closing(jobs.db()) as c:
            return [jobs.view(r) for r in c.execute('SELECT * FROM jobs ORDER BY created DESC LIMIT 100')]
    if a.action in ('doctor','lookup'):
        h, project = jobs.host(cfg,a.host,getattr(a,'project_id',None))
        if a.action == 'doctor':
            info = call(h)
            check(project in info['projects'],'project_not_found')
            return dict(host=a.host,version=info['version'],project_verified=True,
                        mode=cfg.get('callback_mode','sidecar'))
        q = dict(project=project, op='list' if a.tag else 'get', tags=a.tag,cid=a.conversation_id)
        response = call(h,[q])[0]
        check('error' not in response,response.get('error'))
        return response
    if a.action in ('fetch','result','status'):
        return jobs.retrieve(cfg,a.job,ack=a.action=='fetch')
    return jobs.control(cfg,a.job,a.action)


if __name__ == '__main__':
    if os.name != 'nt':
        os.umask(0o077)
    try:
        result = run()
        print(json.dumps(result,ensure_ascii=True))
        if isinstance(result,dict) and (result.get('error') or result.get('lookup_error')):
            sys.exit(1)
    except Fault as exc:
        print(json.dumps({'error':str(exc)}))
        sys.exit(1)
    except Exception as exc:
        print(json.dumps({'error':'local_failure','type':type(exc).__name__}))
        sys.exit(1)
