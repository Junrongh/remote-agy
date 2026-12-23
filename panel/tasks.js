const states={submitting:'提交中',running:'运行中',idle_pending:'等待回执',reconnecting:'重连中',
 succeeded:'已完成',failed:'失败',needs_input:'待确认',unconfirmed:'缺少回执',timeout:'超时',
 attention:'需检查',stopped:'已停跟踪'};
const runs={RUN_STATE_IDLE:'空闲',RUN_STATE_RUNNING:'运行中',RUN_STATE_CANCELLING:'取消中'};
function el(tag,text='',cls=''){
 const node=document.createElement(tag);
 node.textContent=text;node.className=cls;
 return node;
}
function action(text,fn,cls=''){
 const b=el('button',text,cls);
 b.onclick=fn;b.disabled=!fn;return b;
}
function date(ms){
 return new Date(ms).toLocaleString('zh-CN',{month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hour12:false});
}
function duration(row){
 if(!row.active&&!row.end)return '耗时未知';
 const sec=Math.max(0,Math.floor((row.end??Date.now()/1000)-row.created));
 const h=Math.floor(sec/3600),m=Math.floor(sec/60)%60;
 return (row.estimated?'约 ':'')+(h?h+' 小时 ':'')+(m||h?m+' 分 ':'')+sec%60+' 秒';
}

export function taskViews({$,call,refresh,labels,levels,errorText,context}){
 let tab='compose',page=0,stack=[null],cursor,request=0,timer,clock,detail,scroll=0,rows=[];
 const args=()=>stack[page]?{before:stack[page]}:{};
 const host=()=>context().host;
 const missing=new Set();
 function show(view){
  tab=view;request++;clearTimeout(timer);clearInterval(clock);
  for(const id of ['compose','tasks','detail'])$(id).hidden=id!==view;
  $('composeTab').setAttribute('aria-pressed',String(view==='compose'));
  $('tasksTab').setAttribute('aria-pressed',String(view!=='compose'));
  window.scrollTo(0,0);
 }
 function draw(){
  const {history,remoteProjects,loaded}=context();
  const active=rows.filter(r=>r.active).length;
  $('counts').textContent=rows.length?'本页 '+rows.length+' 条 · '+active+' 条跟踪中':'暂无派发记录';
  $('sync').hidden=!loaded||!rows.some(r=>!r.title&&r.cid&&host()===r.host&&!missing.has(r.job));
  $('pages').hidden=!page&&!cursor;$('page').textContent='第 '+(page+1)+' 页';
  $('next').disabled=!cursor;$('prev').disabled=!page;
  const cards=rows.map(r=>{
   const card=el('article');
   const top=el('div','','head');
   const title=r.title||'旧任务 · '+r.job.slice(0,8);
   const badge=el('span',states[r.state]||r.state,'badge');
   badge.dataset.kind=r.state==='succeeded'?'done':r.active?'live':r.state==='stopped'?'off':'warn';
   top.append(el('h2',title),badge);
   const project=r.project||(r.host===host()&&remoteProjects.find(p=>p.project_id===r.project_id)?.project)||r.project_id;
   const route=el('div',r.device+'  /  '+project,'route');
   const model=labels[r.model]||r.model||'模型未记录';
   const effort=r.effort?(levels[r.effort]||r.effort)+' · '+r.effort:r.model?'默认':'未记录';
   const meta=el('div',model+'  ·  思考强度 '+effort,'model');
   const time=el('div','','head');
   const elapsed=el('span',duration(r),'elapsed');
   time.append(el('span',date(r.created*1000)+' 派发'),elapsed);
   const local=history.find(x=>x.id===r.callback)?.title||r.recipient||r.callback?.slice(0,8);
   const links=el('div','','links');
   const remote=action(!r.cid?'等待会话编号':missing.has(r.job)?'远程会话未找到':'远程会话 ↗',r.cid?()=>open(r,'remote'):null);
   const receipt=action(r.callback?'本机回执 · '+local+' ↗':'无本机回执会话',r.callback?()=>open(r,'local'):null);
   receipt.title=r.callback?'本机回执 · '+local:'';
   links.append(remote,receipt);
   card.append(top,route,meta,time);
   if(r.error)card.append(el('small',errorText(Error(r.error)),'problem'));
   card.append(links);
   return card;
  });
  $('records').replaceChildren(...cards);
  if(!rows.length)$('records').append(el('p','从「派发任务」发送后，可在这里查看进度和回执。','empty'));
  clearInterval(clock);
  if(active)clock=setInterval(()=>rows.forEach((r,i)=>{
   if(r.active)cards[i].querySelector('.elapsed').textContent=duration(r);
  }),1000);
 }
 async function list(quiet=false,restore=false){
  if(tab!=='tasks')show('tasks');
  clearTimeout(timer);
  const n=++request;
  if(!quiet)$('counts').textContent='正在读取任务…';
  try{
   const data=await call('tasks',args());
   if(n!==request)return;
   if(!quiet||JSON.stringify(rows)!==JSON.stringify(data.items)){
    rows=data.items;cursor=data.cursor;draw();
   }
   if(restore)window.scrollTo(0,scroll);
  }catch(e){if(n===request)$('counts').textContent=errorText(e)}
  finally{if(n===request&&rows.some(x=>x.active))timer=setTimeout(()=>list(true),5000)}
 }
 async function open(row,side,jump=true){
  if(tab==='tasks')scroll=window.scrollY;
  detail={row,side};show('detail');
  const n=request,local=side==='local',cid=local?row.callback:row.cid;
  const body=el('article'),info=el('div','正在定位会话…','summary');
  const title=el('h2',local?'本机回执会话':'远程会话 · '+row.device);
  const id=el('input');id.readOnly=true;id.value=cid;id.setAttribute('aria-label','会话编号');
  id.onclick=()=>id.select();
  const copy=action('复制编号',async()=>{
   try{await navigator.clipboard.writeText(cid);copy.textContent='已复制'}
   catch{id.focus();id.select();copy.textContent='请手动复制'}
  });
  const line=el('div','','head');line.append(id,copy);
  body.append(title,info,line);
  $('viewer').replaceChildren(body);
  if(row.cid&&row.callback)$('viewer').append(action(local?'查看远程会话 →':'查看本机回执会话 →',()=>open(row,local?'remote':'local')));
  try{
   if(jump){
    const draft=['title','prompt','localTitle'].some(id=>$(id).value.trim());
    const native=!draft&&await call('jump',{job_id:row.job,side});
    if(n!==request)return;
    if(native?.opened)return list(false,true);
    body.insertBefore(el('small',draft?'已保留草稿，仅在面板预览。':'未能定位唯一的侧栏链接，以下为会话预览。'),info);
   }
   info.textContent='正在读取会话…';
   const v=await call('conversation',{job_id:row.job,side});
   if(n!==request)return;
   const meta=[v.project,runs[v.run_state]||v.run_state,v.updated&&date(v.updated)].filter(Boolean);
   info.replaceChildren(el('strong',v.title||'未命名会话'),el('small',meta.join(' · ')),
    el('p',v.summary||'暂无会话摘要'));
   if(v.question)info.append(el('p',v.question));
   for(const path of v.artifacts||[])info.append(el('code',path));
  }catch(e){if(n===request){info.textContent=errorText(e);if(e.message==='not_found')missing.add(row.job)}}
 }
 $('sync').onclick=async()=>{
  const n=++request;clearTimeout(timer);$('sync').disabled=true;
  try{
   const v=await call('sync_labels',{host:host(),...args()});
   v.missing.forEach(id=>missing.add(id));
   if(n===request)await list();
  }catch(e){if(n===request)$('counts').textContent=errorText(e)}
  finally{$('sync').disabled=false}
 };
 $('next').onclick=()=>{if(cursor){stack[++page]=cursor;window.scrollTo(0,0);list()}};
 $('prev').onclick=()=>{if(page){page--;window.scrollTo(0,0);list()}};
 $('tasksTab').onclick=()=>{page=0;list()};
 $('composeTab').onclick=()=>show('compose');
 $('back').onclick=()=>list(false,true);
 $('reload').onclick=()=>tab==='tasks'?list():tab==='detail'?open(detail.row,detail.side,false):refresh();
}
