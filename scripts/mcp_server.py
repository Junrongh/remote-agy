"""Local AGY MCP server. One newline-delimited JSON-RPC request at a time."""
from contextlib import closing
import json
import os
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import jobs
import panel
import selection
from transport import Fault, check, config

VERSIONS = ('2025-11-25', '2025-06-18', '2025-03-26', '2024-11-05')
MAX_LINE = 1024 * 1024
OWNER_KEY = 'antigravity.google/conversation_id'
UUID = r'[a-fA-F0-9]{8}-(?:[a-fA-F0-9]{4}-){3}[a-fA-F0-9]{12}'


def string(description, limit=256, **extra):
    return dict(type='string', description=description, minLength=1, maxLength=limit, **extra)


HOST = {'host': string('Configured host key or exact SSH alias. Never supply SSH options.')}
ROUTE = {
    **HOST,
    'project': string('Exact remote AGY project name. Mutually exclusive with project_id.'),
    'project_id': string('Allowed remote AGY project ID, in place of project.'),
    'environment_id': string('Optional remote environment within the chosen project.'),
    'model': string('Model family such as gemini-hydrogen, or full ID such as gemini-4-hydrogen-low.'),
    'effort': string('Thinking level. Must agree with an explicit model suffix.', enum=list(selection.EFFORTS)),
}
TASK = {
    **ROUTE,
    'title': string('Short non-sensitive task title.',160),
    'prompt': string('Complete remote task. No secrets. A receipt protocol is appended automatically.',65536),
    'tags': dict(type='array', maxItems=12, items=string('Tag',64,pattern=r'^[\w.-]+$')),
    'result_path': string('Optional receipt filename in the remote conversation artifact directory.',
                          69,pattern=r'^[A-Za-z0-9_-]{1,64}\.(md|json)$'),
}
JOB = {'job_id': string('Local job ID returned by dispatch, not the remote conversation ID.',
                        24,pattern='^[0-9a-f]{24}$')}


def tool(action, description, fields, required=(), read=False):
    return dict(name='remote_agy_'+action,description=description,
                inputSchema=dict(type='object',properties=fields,required=list(required),
                                 additionalProperties=False),
                annotations=dict(readOnlyHint=read,destructiveHint=action=='cancel',
                                 openWorldHint=action not in ('hosts','models','list')))


TOOLS = {t['name']: t for t in (
    tool('hosts','List configured SSH aliases and defaults.',{},read=True),
    tool('projects','Verify the Hub and list allowed remote projects.',HOST,['host'],True),
    tool('models','List known or configured model IDs. Entitlements are not verified.',HOST,['host'],True),
    tool('plan','Read-only preview of SSH host, remote project, model and effort. Creates nothing.',
         ROUTE,['host'],True),
    tool('dispatch','Start ONE independent task on an authorized SSH Hub. Return immediately after '
         'submission. Never repeat if a job_id exists. The original conversation gets a notification.',
         TASK,['host','title','prompt']),
    tool('list','List only this conversation’s jobs. Use before recovering an uncertain submission.',
         {},read=True),
    tool('status','Refresh the remote status of a job in this conversation.',JOB,['job_id']),
    tool('result','Read the concise remote receipt without acknowledging notification.',JOB,['job_id']),
    tool('fetch','Collect the receipt and acknowledge its notification in the original conversation.',
         JOB,['job_id']),
    tool('resume','Resume tracking an existing job without submitting another task.',JOB,['job_id']),
    tool('cancel','Stop local tracking only. Remote execution may continue.',JOB,['job_id']),
)}


TOOLS.update(panel.tools(tool,string,TASK,HOST))


def validate_value(v, spec):
    if spec['type'] == 'array':
        check(isinstance(v,list) and len(v)<=spec['maxItems'], 'invalid_array')
        for item in v:
            validate_value(item,spec['items'])
        return
    check(isinstance(v,str) and v.strip() and len(v)<=spec['maxLength'] and '\0' not in v,
          'invalid_string')
    if 'enum' in spec:
        check(v in spec['enum'],'invalid_effort')
    if 'pattern' in spec:
        check(re.fullmatch(spec['pattern'],v),'invalid_format')


def invoke(name, arguments, meta):
    check(isinstance(name,str) and name in TOOLS, 'unknown_tool')
    schema = TOOLS[name]['inputSchema']
    check(isinstance(arguments,dict) and arguments.keys() <= schema['properties'].keys()
          and set(schema['required']) <= arguments.keys(), 'invalid_arguments')
    for key,value in arguments.items():
        validate_value(value,schema['properties'][key])
    action = name.removeprefix('remote_agy_')
    if action == 'panel':
        return {'current':panel.owner(meta or {}),'panel':'远程委派'}
    try:
        cfg = config()
    except Fault as e:
        if str(e)!='config_missing' or action not in ('panel_context','panel_history','panel_options',
                                                     'panel_authorize','panel_tasks','panel_conversation','panel_remember'):
            raise
        cfg = {'hosts':{}}
    if action.startswith('panel_'):
        return panel.invoke(action,arguments,meta or {},cfg)
    if action == 'hosts':
        return {'hosts':selection.hosts(cfg)}
    if action in ('projects','models'):
        key = selection.host_key(cfg,arguments['host'])
        h = cfg['hosts'][key]
        return ({'projects':selection.project_list(h)} if action=='projects'
                else selection.catalog(h))
    caller = meta.get(OWNER_KEY) if isinstance(meta,dict) else None
    if action != 'plan':
        check(isinstance(caller,str) and re.fullmatch(UUID,caller), 'missing_agy_conversation')
    if action in ('plan','dispatch'):
        fields = {k:v for k,v in arguments.items() if k in ROUTE and k!='host'}
        route = selection.resolve(cfg,arguments['host'],**fields)
        if action == 'plan':
            return route
        check(cfg.get('callback_mode','sidecar')=='sidecar','sidecar_mode_required')
        result = jobs.dispatch(cfg, route['host'], arguments['title'], arguments['prompt'],
                               model=route['requested_model'],project=route['project_id'],project_name=route['project'],
                               environment=route['environment_id'],tags=arguments.get('tags'),
                               path=arguments.get('result_path','receipt.md'),caller=caller)
        return dict(result,route=route)
    if action == 'list':
        with closing(jobs.db()) as db:
            rows = db.execute('SELECT * FROM jobs WHERE callback=? ORDER BY created DESC LIMIT 100',
                              (caller,))
            return {'jobs':[jobs.view(r) for r in rows]}
    job = arguments['job_id']
    check(jobs.get(job)['callback']==caller,'unknown_job')
    if action in ('cancel','resume'):
        return jobs.control(cfg,job,action)
    result = jobs.retrieve(cfg,job,ack=action=='fetch',caller=caller)
    # Treat remote text as data. Never feed the conversation summary back as a result.
    result.pop('description',None)
    return result


def tool_result(params):
    try:
        data = invoke(params.get('name'),params.get('arguments',{}),params.get('_meta'))
    except Fault as exc:
        # Only expose diagnostic codes, never exception detail or transport output.
        code = str(exc)
        data = {'error':code if re.fullmatch('[a-z_]{1,64}',code) else 'transport_failed'}
    except Exception:
        data = {'error':'local_failure'}
    failed = bool(data.get('lookup_error') or (data.get('error') and not data.get('job_id')))
    return dict(content=[dict(type='text',text=json.dumps(data,ensure_ascii=False))],
                structuredContent=data,isError=failed)


def error(req_id, code, message):
    return dict(jsonrpc='2.0',id=req_id,error=dict(code=code,message=message))


class Session:
    def __init__(self):
        self.initialized = False

    def handle(self, req):
        if not isinstance(req,dict) or req.get('jsonrpc')!='2.0' or not isinstance(req.get('method'),str):
            return error(None,-32600,'Invalid request')
        method = req['method']
        if 'id' not in req:
            return None
        ident = req['id']
        if type(ident) not in (int,str):
            return error(None,-32600,'Invalid request id')
        params = req.get('params',{})
        if not isinstance(params,dict):
            return error(ident,-32602,'Invalid params')
        if method == 'initialize':
            version = params.get('protocolVersion')
            result = dict(protocolVersion=version if version in VERSIONS else VERSIONS[0],
                          capabilities={'tools':{'listChanged':False},'resources':{}},
                          serverInfo={'name':'remote-agy','version':'1.4.0'})
            self.initialized = True
        elif method == 'ping':
            result = {}
        elif method not in ('tools/list','tools/call','resources/list','resources/read','resources/templates/list'):
            return error(ident,-32601,'Method not found')
        elif not self.initialized:
            return error(ident,-32002,'Not initialized')
        elif method == 'tools/list':
            result = {'tools':list(TOOLS.values())}
        elif method == 'resources/list':
            result = {'resources':[panel.RESOURCE]}
        elif method == 'resources/templates/list':
            result = {'resourceTemplates':[]}
        elif method == 'resources/read':
            if params.get('uri')!=panel.URI:
                return error(ident,-32002,'Unknown resource')
            try:
                result = {'contents':[panel.content()]}
            except OSError:
                return error(ident,-32603,'Missing panel bundle')
        else:
            result = tool_result(params)
        return dict(jsonrpc='2.0',id=ident,result=result)


def serve(stream, output):
    session = Session()
    while line := stream.readline(MAX_LINE+1):
        if len(line)>MAX_LINE:
            while line and not line.endswith(b'\n'):
                line = stream.readline(MAX_LINE+1)
            reply = error(None,-32600,'Request too large')
        else:
            try:
                reply = session.handle(json.loads(line))
            except (ValueError,RecursionError):
                reply = error(None,-32700,'Parse error')
        if reply is not None:
            print(json.dumps(reply,ensure_ascii=True),file=output,flush=True)


if __name__ == '__main__':
    if os.name != 'nt':
        os.umask(0o077)
    serve(sys.stdin.buffer,sys.stdout)
