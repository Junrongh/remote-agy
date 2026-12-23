// Labels can repeat. Search text is never a valid ID.
export function conversationPicker({$,call,errorText,change}){
 let projects={},colors=new Map();
 const project=row=>projects[row.project]||'对话';
 const label=row=>project(row)+' · '+row.title;
 function paint(node,row){
  const prefix=document.createElement('span'),title=document.createElement('span');
  prefix.className='projectName';
  prefix.dataset.color=colors.get(row.project)??'none';
  prefix.textContent=project(row);
  title.className='conversationName';
  title.textContent=row.title;
  node.replaceChildren(prefix,' · ',title);
  node.title=label(row);
 }
 const picker=searchPicker({input:$('search'),label,paint,chosen:$('chosen'),call,errorText,change,empty:'没有匹配的会话'});
 return {
  get value(){return picker.value},
  get items(){return picker.items},
  reset(data){
   projects=data.local_projects;
   colors=new Map(Object.keys(projects).sort().map((key,i)=>[key,String(i%6)]));
   picker.reset(data.items,picker.value,data.cursor);
  },
  add:picker.add
 };
}

export function routePicker(input,empty,change){
 const picker=searchPicker({input,label:row=>row.name,empty,change,paint(node,row){
  node.textContent=row.name;
  node.title=row.name;
  if(row.pending){
   const hint=document.createElement('small');
   hint.textContent='待授权';
   node.append(hint);
  }
 }});
 return {
  get value(){return picker.value},
  get selected(){return picker.selected},
  reset(rows,id,placeholder){
   picker.reset(rows,id);
   input.placeholder=placeholder;
   input.disabled=!rows.length;
  }
 };
}

function searchPicker({input,label,paint,chosen,call,errorText,change,empty}){
 const list=document.getElementById(input.getAttribute('aria-controls'));
 const popup=list.parentElement,status=popup.querySelector('[role=status]');
 let rows=[],selected=null,visible=[],active=-1;
 let cursor='',generation=0,loading=false,problem='';
 function position(){
  if(popup.hidden)return;
  const rect=input.getBoundingClientRect();
  const above=rect.top,below=window.innerHeight-rect.bottom;
  const up=below<275&&above>below;
  popup.classList.toggle('above',up);
  popup.style.maxHeight=Math.max(72,Math.min(310,(up?above:below)-12))+'px';
 }
 function highlight(index,scroll=true){
  list.children[active]?.classList.remove('active');
  active=index;
  const item=list.children[index];
  if(!item){input.removeAttribute('aria-activedescendant');return}
  item.classList.add('active');
  input.setAttribute('aria-activedescendant',item.id);
  if(scroll)item.scrollIntoView({block:'nearest'});
 }
 function render(reset=false){
  if(popup.hidden)return;
  const terms=selected?[]:input.value.toLowerCase().trim().split(/\s+/).filter(Boolean);
  visible=rows.filter(row=>{
   const key=(label(row)+' '+row.id).toLowerCase();
   return terms.every(term=>key.includes(term));
  });
  const items=visible.map((row,index)=>{
   const item=document.createElement('div');
   item.id=list.id+'-'+index;
   item.setAttribute('role','option');
   item.setAttribute('aria-selected',String(selected?.id===row.id));
   paint(item,row);
   item.onclick=()=>choose(row);
   return item;
  });
  list.replaceChildren(...items);
  status.textContent=problem||(cursor?'正在加载更多会话…':!items.length?empty:'');
  status.hidden=!status.textContent;
  position();
  if(reset)popup.scrollTop=0;
  const index=reset?visible.findIndex(row=>row.id===selected?.id):active;
  highlight(index,reset);
 }
 async function loadPages(){
  if(loading||!cursor)return;
  const epoch=generation,seen=new Set(),ids=new Set(rows.map(row=>row.id));
  loading=true;
  try{
   while(cursor&&epoch===generation&&!popup.hidden){
    if(seen.has(cursor))throw Error('local_call_failed');
    seen.add(cursor);
    const page=await call('history',{cursor});
    if(epoch!==generation)return;
    for(const row of page.items){
     if(!ids.has(row.id)){rows.push(row);ids.add(row.id)}
    }
    cursor=page.cursor;
    render();
   }
  }catch(e){
   if(epoch===generation){problem=errorText(e)+' 请重新展开重试。';render()}
  }finally{if(epoch===generation)loading=false}
 }
 function open(){
  if(input.disabled)return;
  if(popup.hidden){
   popup.hidden=false;problem='';
   input.setAttribute('aria-expanded','true');
   render(true);
   loadPages();
  }
  if(selected)input.select();
 }
 function close(){
  popup.hidden=true;
  input.setAttribute('aria-expanded','false');
  highlight(-1);
  list.replaceChildren();
  visible=[];
 }
 function setValue(row){
  selected=row;
  input.value=row?label(row):'';
  if(chosen){
   if(row)paint(chosen,row);
   chosen.hidden=!row;
  }
 }
 function choose(row){
  if(input.disabled)return;
  setValue(row);
  close();
  input.blur();
  change();
 }
 input.onfocus=open;
 input.onclick=open;
 input.onblur=close;
 popup.onmousedown=e=>e.preventDefault();
 input.oninput=()=>{
  selected=null;if(chosen)chosen.hidden=true;
  if(popup.hidden)open();else render(true);
  change();
 };
 input.onkeydown=e=>{
  if(e.isComposing||e.keyCode===229)return;
  if(e.key==='Escape'){close();return}
  if(e.key==='ArrowDown'||e.key==='ArrowUp'){
   e.preventDefault();
   if(popup.hidden){open();if(selected)return}
   if(!visible.length)return;
   const delta=e.key==='ArrowDown'?1:-1;
   highlight(active<0?(delta===1?0:visible.length-1):(active+delta+visible.length)%visible.length);
  }else if(e.key==='Enter'&&!popup.hidden){
   e.preventDefault();
   const row=visible[active<0?0:active];
   if(row)choose(row);
  }
 };
 window.addEventListener('resize',position);
 window.addEventListener('scroll',position);
 return {
  get value(){return selected?.id||''},
  get selected(){return selected},
  get items(){return rows},
  reset(items,id,next=''){
   generation++;loading=false;cursor=next;rows=[...items];
   close();
   setValue(rows.find(r=>r.id===id)||null);
  },
  add(row){
   rows=[row,...rows.filter(r=>r.id!==row.id)];
   setValue(row);
   close();
  }
 };
}
