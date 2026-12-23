import { App,applyDocumentTheme,applyHostStyleVariables } from '@modelcontextprotocol/ext-apps';
import {taskViews} from './tasks.js';
import {conversationPicker,routePicker} from './conversation-picker.js';
const app = new App({name:'Remote AGY',version:'1.4.1'},{},{autoResize:true});
const $ = id => document.getElementById(id);
const buttons = [...document.querySelectorAll('[data-mode]')];
const levels={none:'无',low:'低',medium:'中',high:'高',xhigh:'超高',max:'最高'};
const labels={'gemini-4-hydrogen':'Gemini Hydrogen','gemini-4-neon':'Gemini Neon','gemini-4-carbon':'Gemini Carbon','gemini-helium':'Gemini Helium','claude-opus-5-5':'Claude Opus 5.5','claude-sonnet-5-5':'Claude Sonnet 5.5','gemini-pro-orchestrator':'Orchestrator · Carbon','gemini-pro-orchestrator-neon':'Orchestrator · Neon'};
const issues={
 local_hub_missing:'未找到可验证的本机 AGY 服务。请从桌面端打开面板。',local_hub_ambiguous:'检测到多个本机服务，无法安全选择。',local_call_failed:'无法访问本机会话，请刷新后检查。',config_missing:'请先在本机配置 SSH 主机。',ssh_failed:'SSH 连接失败，请检查网络和 SSH 配置。',ssh_auth_failed:'SSH 认证失败。',ssh_timeout:'SSH 连接超时。',invalid_recipient:'目标会话不可用，请刷新后重新选择。',project_not_found_or_not_allowed:'项目已不可用，请刷新项目。',missing_agy_conversation:'无法识别当前会话，请选择已有会话或新建会话。',duplicate_submission:'该任务已经提交，请检查回执会话，勿重复发送。',sidecar_mode_required:'请将回调模式设为 sidecar。',no_projects:'此主机没有可用的授权项目。',unsupported_model_or_effort:'此主机未配置该模型或思考强度。',no_host:'未配置可用的 SSH 设备。'
};
let current='',origin='',mode='current',options=[],busy=false,loaded=false,seq=0,boot=0,submission='',hasContext=false;
const picker=conversationPicker({$,call,errorText,change:()=>{submission='';button()}});
const hosts=routePicker($('host'),'没有匹配的主机',()=>{submission='';chooseHost(true)});
const projects=routePicker($('project'),'没有匹配的项目',()=>{
 submission='';permission();
 if(projects.value)remember();
});
function theme(ctx){
 if(ctx?.theme){document.documentElement.dataset.theme=ctx.theme;applyDocumentTheme(ctx.theme)}
 if(ctx?.styles?.variables)applyHostStyleVariables(ctx.styles.variables);
}
function notice(message='',error=false){
 $('notice').hidden=!message;$('notice').className=error?'error':'';$('notice').textContent=message;
}
Object.assign(issues,{
 untrusted_home_mount:'用户主目录的上级是独立挂载点。请先向管理员核实路径和所有者，再配置 trusted-home-mounts.json。',
 home_mount_changed:'远端挂载路径、挂载状态或所有者已变化。请重新核实挂载配置。',
 invalid_mount_config:'本机 trusted-home-mounts.json 配置或文件权限不符合要求。',
 unsafe_directory:'远端 AGY 目录或上级目录的所有者、写权限不符合安全要求。',
 no_host:'没有发现 SSH 别名，请检查用户 SSH 配置。',no_projects:'此主机没有可用的普通 AGY 项目。',
 ssh_host_key:'主机密钥校验失败，请先在 SSH 中核实此设备。',ls_not_running:'远端 AGY Hub 未运行，请先在 AGY 中连接此主机。',
 remote_python_missing:'远端缺少 Python 3。',local_not_found:'找不到本机回执会话，可能已删除。',not_found:'找不到远程会话，可能已删除。',
 host_config_changed:'主机配置已改变，请刷新后重选。',unknown_host:'此主机不在当前配置中，请刷新。',
 empty_recipient:'这条会话还没开始过对话，无法自动领取。请先在该会话发言，或选择新建会话。'
});
let remoteProjects=[];
function selected(){return remoteProjects.find(p=>p.project_id===projects.value)}
function permission(){
 const p=selected();
 $('permission').hidden=!p||p.allowed;
 $('scope').textContent=p&&!p.allowed?'允许插件今后向 '+hosts.selected.name+' 上的「'+(p.project||p.project_id)+'」派发任务。权限保存在本机。':'';
 button();
}
function errorText(e){return issues[e.message]||(/^[a-z_]+$/.test(e.message)?'操作失败 · '+e.message:'连接异常，请检查插件的 MCP 服务。')}
async function call(action,args={}){
 const r=await app.callServerTool({name:'remote_agy_panel_'+action,arguments:args});
 const v=r.structuredContent||JSON.parse(r.content[0].text);
 if(r.isError||v.error)throw Error(v.error||'panel_error');
 return v;
}
function fill(id,rows,selected,placeholder=''){
 const s=$(id);
 s.replaceChildren(...rows.map(([v,label])=>new Option(label,v)));
 if(placeholder)s.prepend(new Option(placeholder,''));
 if([...s.options].some(x=>x.value===selected))s.value=selected;
 else s.selectedIndex=0;
 s.disabled=!rows.length;
}
function button(){
 $('counter').textContent=$('prompt').value.length+' / 65536';
 $('send').disabled=busy||!loaded||!selected()?.allowed||!$('effort').value||!$('prompt').value.trim()||
  (mode==='current'&&!current)||(mode==='existing'&&!picker.value)||(mode==='new'&&!$('localProject').value);
}
function recipient(next){
 mode=next;
 for(const b of buttons){const match=b.dataset.mode===mode;b.setAttribute('aria-pressed',String(match));$(b.dataset.mode+'Box').hidden=!match}
 button();
}
function showLevels(selected){
 const rows=options.filter(m=>m.family===$('model').value);
 fill('effort',rows.map(m=>[m.id,m.effort?(levels[m.effort]||m.effort)+' · '+m.effort:'模型默认']),selected);
 button();
}
function connection(text,ok){$('connection').textContent=text;if(ok===undefined)delete $('connection').dataset.ok;else $('connection').dataset.ok=ok}
function remember(){
 if(!loaded||!hosts.value||!$('effort').value)return;
 const prefs={host:hosts.value,model:$('effort').value};
 if(projects.value)prefs.project_id=projects.value;
 const n=seq;
 call('remember',prefs).catch(e=>{if(n===seq)notice('未能保存上次选择。'+errorText(e),true)});
}
function clearRoute(message){
 loaded=false;remoteProjects=[];options=[];
 projects.reset([],'',message);
 for(const id of ['model','effort'])fill(id,[],null,message);
 permission();
}
async function chooseHost(explicit=false){
 const n=++seq;
 const host=hosts.value;
 clearRoute(host?'加载中…':'请先选择主机');notice();
 if(!host){connection('选择后连接');return}
 connection('查询项目…');
 try{
  const data=await call('options',explicit?{host,remember:'yes'}:{host});
  if(n!==seq)return;
  if(!data.projects.length)throw Error('no_projects');
  remoteProjects=data.projects;
  const prior=data.previous||{};
  const pid=prior.project_id||data.projects.find(p=>p.default)?.project_id;
  const counts=data.projects.map(p=>p.project);
  projects.reset(data.projects.map(p=>({id:p.project_id,pending:!p.allowed,
   name:p.project&&counts.filter(v=>v===p.project).length===1?p.project:(p.project||'项目')+' · '+p.project_id.slice(0,8)
  })),pid,'选择或搜索项目');
  options=data.models;
  const def=prior.model?options.find(m=>m.id===prior.model):options.find(m=>m.id===data.default_model)||options[0];
  fill('model',[...new Set(options.map(m=>m.family))].map(x=>[x,labels[x]||x]),def?.family,def?'':'请重新选择模型');
  showLevels(def?.id);loaded=true;permission();connection('已连接',true);
  if((prior.project_id&&!projects.value)||!def)notice('上次选择的项目或模型已不可用，请重新选择。',true);
  else if(explicit)remember();
 }catch(e){
  if(n!==seq)return;connection('连接失败',false);notice(errorText(e),true);
  clearRoute('暂不可用');
 }finally{button()}
}
async function refresh(){
 const n=++boot;seq++;clearRoute('加载中…');notice();connection('加载中…');$('reload').disabled=true;$('host').disabled=true;
 try{
  const data=await call('context');
  if(n!==boot)return;
  if(!data.hosts.length)throw Error('no_host');
  hosts.reset(data.hosts.map(h=>({id:h.host,name:h.ssh_alias||h.host,pending:h.pending})),
              data.last_host,'选择或搜索主机');
  hasContext=!!data.current;
  current=data.current||origin;
  picker.reset(data);
  const here=data.items.find(o=>o.id===current);
  $('currentTitle').textContent=here?here.title:'本机当前会话';
  $('currentTitle').title=$('currentTitle').textContent;
  buttons[0].disabled=!current;
  fill('localProject',[['__none','无项目'],...Object.entries(data.local_projects)],$('localProject').value||'__none');
  recipient(!current&&mode==='current'?'existing':mode);
  await chooseHost();
 }catch(e){connection('未连接',false);notice(errorText(e),true)}
 finally{if(n===boot)$('reload').disabled=false}
}
function newId(){return [...crypto.getRandomValues(new Uint8Array(16))].map(v=>v.toString(16).padStart(2,'0')).join('')}
async function send(){
 if(busy||$('send').disabled)return;
 const model=options.find(m=>m.id===$('effort').value);
 submission ||= newId();
 const a={host:hosts.value,project_id:projects.value,model:model.id,prompt:$('prompt').value.trim(),destination:mode,request_id:submission};
 if(model.effort)a.effort=model.effort;
 if($('title').value.trim())a.title=$('title').value.trim();
 if(mode==='existing')a.conversation=picker.value;
 // Some App versions attach the conversation ID only to the initial entrypoint call.
 if(mode==='current'&&!hasContext&&origin){a.destination='existing';a.conversation=origin}
 if(mode==='new'){
  if($('localProject').value!=='__none')a.local_project=$('localProject').value;
  if($('localTitle').value.trim())a.local_title=$('localTitle').value.trim();
 }
 const lock=[...document.querySelectorAll('button,select,input,textarea')].filter(x=>!x.disabled);
 busy=true;lock.forEach(x=>x.disabled=true);$('send').lastElementChild.textContent='发送中…';notice();
 try{
  const r=await call('send',a);
  notice((r.submitted?'已发送':'已登记，等待确认')+' · '+r.job_id+'\n回执 → '+r.recipient.title+(r.diagnostic?' · '+r.diagnostic:''),!r.submitted);
  if(r.submitted){$('title').value='';$('prompt').value='';$('localTitle').value='';submission=''}
  if(mode==='new'){picker.add(r.recipient);recipient('existing')}
  if(r.submitted && current)recipient('current');
 }catch(e){notice(errorText(e)+' 如已提交，请先检查回执，避免重复发送。',true)}
 finally{busy=false;lock.forEach(x=>x.disabled=false);$('send').lastElementChild.textContent='发送任务';button()}
}
$('allow').onclick=async()=>{
 if(busy||!loaded||!selected()||selected().allowed)return;
 const host=hosts.value,p=selected();
 const lock=['host','project','allow','reload','tasksTab','model','effort'].filter(id=>!$(id).disabled);
 busy=true;lock.forEach(id=>$(id).disabled=true);$('allow').textContent='核验中…';notice();
 try{
  await call('authorize',{host,project_id:p.project_id});
  p.allowed=true;
  hosts.selected.pending=false;
  projects.selected.pending=false;
  notice('已授权所选项目。');
 }catch(e){notice(errorText(e),true)}
 finally{busy=false;lock.forEach(id=>$(id).disabled=false);$('allow').textContent='授权此项目';permission()}
};
$('model').onchange=()=>{showLevels();remember()};
$('effort').onchange=remember;
taskViews({$,call,refresh,labels,levels,errorText,context:()=>({history:picker.items,host:hosts.value,remoteProjects,loaded})});
buttons.forEach(b=>b.onclick=()=>{submission='';recipient(b.dataset.mode)});
$('send').onclick=send;
for(const event of ['input','change'])document.addEventListener(event,()=>{submission='';button()});
app.onhostcontextchanged=theme;
app.ontoolresult=r=>{
 origin=r.structuredContent?.current||'';
 if(!boot)refresh();
};
app.connect().then(()=>{theme(app.getHostContext());setTimeout(()=>{if(!boot)refresh()},400)}).catch(()=>notice('无法连接 AGY，请重新打开面板。',true));
