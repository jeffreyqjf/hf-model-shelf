'use strict'
const $=id=>document.getElementById(id), esc=s=>String(s).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;')
const size=n=>{if(!n)return '0 B';let k=Math.min(4,Math.floor(Math.log(n)/Math.log(1024)));return +(n/1024**k).toFixed(2)+' '+['B','KiB','MiB','GiB','TiB'][k]}
const folder='<svg class="icon" viewBox="0 0 20 18"><path fill="currentColor" d="M1 4Q1 2 3 2H8L10 4H17Q19 4 19 6V14Q19 16 17 16H3Q1 16 1 14Z"/></svg>'
const parent=p=>p.split('/').slice(0,-1).join('/'), base=p=>p.split('/').pop(), join=(a,b)=>a?a+'/'+b:b
let live=false,liveRepo='',liveOpen=new Set(),undoAction=null
let data,repo=localStorage.repo,chosen=new Set(),opened=new Set(JSON.parse(localStorage.openFolders||'[]')),collapsed=new Set(),rows=[],timer,act
const entries=()=>data.plan.repos[repo], snap=()=>data.remote[repo], states=()=>data.states[repo]
async function api(path,params={}){
 const res=await fetch('/'+path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({version:data?.plan.version,repo,...params})})
 const result=await res.json();if(result.error==='未知操作')throw Error('服务版本过旧，请关闭旧窗口，重新运行 start.bat 并刷新页面');if(result.error)throw Error(result.error);return result
}
function note(msg){if(data?.legacy)msg='旧版服务正在运行，请关闭旧命令行窗口，重新启动 start.bat 后刷新页面。 '+(msg||'');$('note').hidden=!msg;$('note').textContent=msg}
async function refresh(){
 clearTimeout(timer);data=await api('state')
 const repos=Object.keys(data.plan.repos).sort((a,b)=>a.localeCompare(b))
 data.legacy=data.apiVersion!==7
 $('plans').disabled=$('locate').disabled=data.legacy
 data.report??={results:{}}
 data.links??={}
 for(const r of repos)data.links[r]??=[{},[]]
 for(const f of Object.values(data.files))if(f.cfg&&!f.aux)f.aux='可选配置'
 $('auto').disabled=data.legacy
 $('folders').disabled=data.legacy||data.job.busy
 $('extras').disabled=data.legacy
 if(!repos.includes(repo))repo=repos[0]
 $('repo').innerHTML=repos.map(x=>'<option class="'+(repoBadge(x).pending?'pendingOption':'')+'" value="'+esc(x)+'">'+esc(x)+(x===repo?'':'  ·  '+repoBadge(x).label)+'</option>').join('');$('repo').value=repo
 $('login').textContent=data.login?'● 本机已有凭据':'○ 需 hf auth login'
 $('login').style.color=data.login?'#087669':'#b53e36'
 $('link').href='https://huggingface.co/'+repo+'/tree/main'
 const badge=repoBadge(repo)
 $('privacy').className='pill '+badge.color;$('privacy').textContent=badge.label;$('privacy').title=badge.tip
 $('link').hidden=!snap()
 $('createNow').hidden=!!snap()||badge.known
 $('createNow').disabled=data.job.busy||data.legacy
 $('upload').hidden=!snap()
 $('repo').title=repo

 $('time').textContent=snap()?'快照 '+snap().time:'本地草稿'
 renderTransfer(data.job.transfer)
 note([...data.warnings,data.job.message].filter(Boolean).join('　'))
 for(let id of ['scan','upload','sync','all','more'])$(id).disabled=data.job.busy
 if(data.legacy)for(const id of ['all','upload','more','sync'])$(id).disabled=true
 const [matches,hints]=data.links[repo]
 const pending=repos.filter(k=>repoBadge(k).pending).length
 $('overview').textContent='全部仓库 · '+repos.length+(pending?' ｜ '+pending+' 未创建':'')
 $('overview').className=pending?'pendingCount':''
 $('liveView').textContent='远端实况 · '+remoteKeys().length
 $('liveView').disabled=data.legacy
 $('editView').textContent='本地计划 · '+repos.length
 $('extras').textContent='配套文件 · '+hints.length
 $('extras').className=hints.some(h=>!h.planned&&h.state!=='已上传'&&data.files[h.src].aux.includes('推荐'))?'amber':''
 $('summary').textContent=data.report.results[repo]?'上次核对失败，请查看全部仓库':('自动匹配 '+Object.keys(matches).length+' 个文件')
 chosen=new Set([...chosen].filter(s=>data.files[s]))
 rows=[...new Set([...Object.keys(entries()),...Object.keys(snap()?.tree||{})])].sort().map(d=>{
 let src=Object.hasOwn(entries(),d)?entries()[d]:null
 const match=Object.hasOwn(matches,d)?matches[d]:null
 return {d,src,match,state:src?states()[d]:match?'已上传':'仅远端',bytes:data.files[src]?.size??snap()?.tree[d]?.size??0}
 })
 let planned=rows.filter(x=>x.src), counts=(...args)=>planned.filter(x=>args.includes(x.state)).length
 $('stats').innerHTML=[['▤','计划文件',planned.length,'blue'],['↑','待上传',counts('待上传'),'amber'],['✓','已上传',counts('已上传'),'green'],['◎','计划总量',size(planned.reduce((n,x)=>n+x.bytes,0)),'gray']].map(([ico,label,n,c])=>'<section><em class="'+c+'">'+ico+'</em><div><span>'+label+'</span><strong>'+n+'</strong></div></section>').join('')
 renderLocal();renderTree();renderDrafts();if(live)renderLive()
 if(data.job.busy)timer=setTimeout(poll,900)
}
async function poll(){try{const j=await api('job');renderTransfer(j.transfer);if(!j.busy)return await refresh();note(j.message);timer=setTimeout(poll,j.action==='upload'?750:1500)}catch(e){note(e.message);timer=setTimeout(poll,4000)}}
function modal(title,html,cb,ok='确认'){
 $('title').textContent=title;$('content').innerHTML=html;$('error').textContent='';$('ok').textContent=ok;act=cb;$('modal').showModal()
}
$('form').onsubmit=async e=>{e.preventDefault();$('ok').disabled=true;try{await act();$('modal').close()}catch(err){$('error').textContent=err.message}finally{$('ok').disabled=false}}
$('cancel').onclick=()=>$('modal').close()
async function save(repos){await api('save',{repos});await refresh()}
function bind(id,fn){$(id).onclick=async()=>{try{await fn()}catch(e){alert(e.message)}}}
function selected(){
 $('selected').textContent='已选 '+chosen.size+' · '+size([...chosen].reduce((n,s)=>n+data.files[s].size,0));$('add').disabled=!chosen.size||(data.job.busy&&data.job.action!=='all')
}
function rememberFolders(){localStorage.openFolders=JSON.stringify([...opened])}
function branch(name,path){return {name,path,children:new Map(),models:[],leaves:[]}}
let treeKeys=[],searchClosed=new Set()
function renderLocal(){
 const el=$('local'),q=$('find').value.trim().toLowerCase(),scope=$('scope').value
 const mapped=new Map(),roots=new Map()
 for(const [r,m] of Object.entries(data.plan.repos))for(const [d,s] of Object.entries(m))mapped.set(s,[...(mapped.get(s)||[]),r+'/'+d])
 for(const [r,[matches]] of Object.entries(data.links))for(const [d,s] of Object.entries(matches))mapped.set(s,[...(mapped.get(s)||[]),'匹配 '+r+'/'+d])
 for(const [key,path] of Object.entries(data.roots))roots.set(key,branch(key,path))
 let count=0
 for(const [s,f] of Object.entries(data.files)){
  if(!s.toLowerCase().includes(q)||scope&&mapped.has(s)!==(scope==='已安排'))continue
  let node=roots.get(f.source)
  if(!node)continue
  if(!f.cfg){node.models.push(s);count++}
  if(f.group!=='.')for(const part of f.group.split('/')){
   if(!node.children.has(part))node.children.set(part,branch(part,node.path+'\\'+part))
   node=node.children.get(part)
   if(!f.cfg)node.models.push(s)
  }
  node.leaves.push(s)
 }
 const scroll=el.scrollTop,frag=document.createDocumentFragment()
 const indent=(div,depth)=>div.style.paddingLeft=(12+Math.min(depth,10)*17)+'px'
 treeKeys=[]
 function draw(node,depth,visible){
  const key=node.path,open=q?!searchClosed.has(key):opened.has(key),models=node.models
  treeKeys.push(key)
  if(visible){
   const div=document.createElement('div');div.className='group'+(depth?'':' topdir');div.title=key
   indent(div,depth)
   div.innerHTML='<button class="caret" aria-expanded="'+open+'" aria-label="展开或折叠">'+(open?'⌄':'›')+'</button><input type="checkbox" title="勾选该目录及子目录的可见权重">'+folder+'<span class="name">'+esc(node.name)+(depth?'':'<span class="path">'+esc(key)+'</span>')+'</span><span class="muted">'+models.length+'</span><button title="加入该目录及下级权重">＋</button>'
   const box=div.querySelector('input'),n=models.filter(s=>chosen.has(s)).length
   box.checked=!!n&&n===models.length;box.indeterminate=!!n&&n<models.length;box.disabled=!models.length
   box.onclick=e=>{e.stopPropagation();models.forEach(s=>box.checked?chosen.add(s):chosen.delete(s));renderLocal()}
   div.onclick=()=>{const set=q?searchClosed:opened;set.has(key)?set.delete(key):set.add(key);rememberFolders();renderLocal()}
   div.lastChild.onclick=e=>{e.stopPropagation();add(models)};div.lastChild.disabled=!models.length
   if(models.length)drag(div,models)
   frag.append(div)
  }
  for(const child of node.children.values())draw(child,depth+1,visible&&open)
  if(!visible||!open)return
  if(!node.children.size&&!node.leaves.length){
   let msg=document.createElement('div');msg.className='item muted';msg.textContent='没有可显示的模型';frag.append(msg)
  }
  for(const s of node.leaves){
   const f=data.files[s],label=document.createElement('label');label.className='item';indent(label,depth+2)
   label.title=[s,...(mapped.get(s)||[])].join('\n')
   label.innerHTML='<input type="checkbox" '+(chosen.has(s)?'checked':'')+'><span class="name">'+esc(f.name)+(f.cfg?'<span class="path">'+esc(f.aux)+'</span>':'')+(mapped.has(s)?'<span class="path">'+esc(mapped.get(s).join(', '))+'</span>':'')+'</span><span class="muted">'+size(f.size)+'</span>'
   label.firstChild.onchange=e=>{e.target.checked?chosen.add(s):chosen.delete(s);renderLocal()};drag(label,[s]);frag.append(label)
  }
 }
 for(const node of roots.values())if(!(q||scope)||node.children.size||node.leaves.length)draw(node,0,true)
 el.replaceChildren(frag);el.scrollTop=scroll
 if(!el.childElementCount)el.innerHTML='<div class="empty">没有匹配的文件</div>'
 $('count').textContent=count+' 个权重'
 $('fold').textContent=treeKeys.some(k=>q?!searchClosed.has(k):opened.has(k))?'全部折叠':'全部展开'
 selected()
}
bind('fold',()=>{
 const collapse=$('fold').textContent==='全部折叠'
 if($('find').value.trim())searchClosed=new Set(collapse?treeKeys:[])
 else{opened=new Set(collapse?[]:treeKeys);rememberFolders()}
 renderLocal()
})
bind('folders',()=>{
 let removable=Object.keys(data.roots).filter(k=>!data.builtins.includes(k))
 modal('管理本地目录','<div class="muted">粘贴本机文件夹路径，将递归扫描模型。移除来源会保留原文件和仓库计划，相关计划将显示缺失。</div>'+
 Object.entries(data.roots).map(([k,v])=>'<div class="hint">'+esc(k)+'<div class="muted">'+esc(v)+'</div></div>').join('')+
 '<select id="rootMode"><option value="">添加本地文件夹</option>'+removable.map(k=>'<option value="'+esc(k)+'">移除来源 · '+esc(k)+'</option>').join('')+'</select><input id="rootInput" required placeholder="例如 D:\\Models">',async()=>{
 const remove=$('rootMode').value,path=$('rootInput').value
 const {label}=await api('roots',remove?{remove}:{path})
 if(remove)opened.delete(data.roots[remove])
 $('find').value=$('scope').value=''
 await refresh()
 if(!remove)opened.add(data.roots[label])
 rememberFolders();renderLocal()
 },'添加并扫描')
 $('rootMode').onchange=()=>{const remove=!!$('rootMode').value;$('rootInput').disabled=$('rootInput').hidden=remove;$('ok').textContent=remove?'确认移除来源':'添加并扫描'}
})
let dragging
function drag(el,list){el.draggable=true;el.ondragstart=e=>{dragging=list.length===1&&chosen.has(list[0])?[...chosen]:list;e.dataTransfer.setData('text/plain','model')};el.ondragend=()=>dragging=null}
function drop(el,path){
 el.ondragover=e=>{if(dragging){e.preventDefault();e.stopPropagation();el.classList.add('over')}}
 el.ondragleave=()=>el.classList.remove('over')
 el.ondrop=e=>{e.preventDefault();e.stopPropagation();document.querySelectorAll('.over').forEach(x=>x.classList.remove('over'));if(dragging?.length)add(dragging,path)}
}
function renderTree(){
 let el=$('tree');el.innerHTML='';drop(el,'')
 let filter=$('filter').value,q=$('search').value.toLowerCase()
 let visible=rows.filter(x=>(!filter||x.state===filter)&&x.d.toLowerCase().includes(q))
 function build(items,path='',level=0){
 let dirs=new Map(),leaf=[]
 for(let x of items){let tail=x.d.slice(path?path.length+1:0);if(!tail.includes('/'))leaf.push(x);else{let dir=join(path,tail.split('/')[0]);if(!dirs.has(dir))dirs.set(dir,[]);dirs.get(dir).push(x)}}
 function line(d,bytes,state,dir=false){
 let div=document.createElement('div');div.className='row'+(dir?' folder':'')
 div.innerHTML='<div class="line"><span class="name"></span></div><span class="muted">'+size(bytes)+'</span><span class="state '+state+'">'+state+'</span><button>···</button>'
 div.firstChild.style.paddingLeft=Math.min(level*16,96)+'px';div.title=d;el.append(div);return div
 }
 for(let [d,children] of dirs){
 let shut=collapsed.has(d),div=line(d,children.reduce((n,x)=>n+x.bytes,0),children.length+' 项',true)
 div.firstChild.innerHTML=(shut?'›':'⌄')+folder+'<span class="name">'+esc(base(d))+'</span>'
 div.onclick=()=>{shut?collapsed.delete(d):collapsed.add(d);renderTree()}
 div.lastChild.onclick=e=>{e.stopPropagation();edit(rows.filter(x=>x.src&&x.d.startsWith(d+'/')),d)}
 drop(div,d);if(!shut)build(children,d,level+1)
 }
 for(let x of leaf){
 let div=line(x.d,x.bytes,x.state)
 div.firstChild.innerHTML='<span class="muted">▧</span><span class="name">'+esc(base(x.d))+'<span class="path">'+esc(x.src||(x.match?'自动匹配 · '+x.match:'Hugging Face / main'))+'</span></span>'
 div.title=x.src||x.match||x.d
 if(x.src)div.lastChild.onclick=()=>edit([x])
 else div.lastChild.replaceWith(Object.assign(document.createElement('a'),{textContent:'↗',target:'_blank',rel:'noreferrer',href:'https://huggingface.co/'+repo+'/blob/main/'+x.d.split('/').map(encodeURIComponent).join('/')}))
 drop(div,path)
 }
 }
 build(visible)
 if(!visible.length)el.innerHTML=rows.length?'<div class="empty">没有匹配的文件</div>':'<div class="empty">'+folder+'<br><b>规划你的仓库目录</b><br>拖入左侧分组，或勾选文件后点击「加入目录」<br>可先核对远端，查看仓库已有文件</div>'
 $('expand').textContent=collapsed.size?'展开全部':'折叠全部'
}
function suggest(f,src){
 const suggestion=data.suggestions?.[src]
 if(suggestion?.[0]===repo)return parent(suggestion[1])
 if(f.source!=='AI Toolkit')return f.group==='.'?'':f.group
 return 'character/'+base(f.group).replace(/_lora_v1$/i,'').replace(/_lora_v1_/i,'_').replace(/_lora_/i,'_')
}
function insert(map,d,s){
 if(Object.hasOwn(map,d)&&map[d]!==s)throw Error('路径冲突，请换一个目录或文件名 '+d)
 Object.defineProperty(map,d,{value:s,enumerable:true,writable:true,configurable:true})
}
function add(list,path){
 if(!list.length)return
 let first=data.files[list[0]],multi=new Set(list.map(s=>JSON.stringify([data.files[s].source,data.files[s].group]))).size>1
 let cfg=Object.keys(data.files).filter(s=>data.files[s].cfg&&!list.includes(s)&&list.some(t=>data.files[t].group===data.files[s].group&&data.files[t].source===data.files[s].source&&
  (data.files[t].source==='AI Toolkit'||data.files[t].name.replace(/\.[^.]+$/,'').toLowerCase()+'.metadata.json'===data.files[s].name.toLowerCase())))
 cfg.sort((a,b)=>Number(data.files[a].aux.startsWith('可选'))-Number(data.files[b].aux.startsWith('可选')))
 modal('加入 '+repo,'目标目录（留空为根目录）<input id="dest" value="'+esc(path??(multi?'':suggest(first,list[0])))+'">'+(multi?'<label><input type="checkbox" id="keep" checked> 按各组建议路径创建子目录</label>':'')+(cfg.length?'<b>配套文件</b> · 请先检查密钥与个人路径'+cfg.map((s,i)=>'<label><input type="checkbox" id="cfg'+i+'"> '+esc(data.files[s].aux+' · '+(multi?data.files[s].group+'/':'')+data.files[s].name)+'</label>').join(''):'')+'<pre id="preview"></pre>',async()=>{
 let repos=structuredClone(data.plan.repos)
 for(let [d,s] of proposed())insert(repos[repo],d,s)
 collapsed.clear();$('filter').value='';$('search').value='';await save(repos);list.forEach(s=>chosen.delete(s));renderLocal()
 },'保存到计划')
 function proposed(){return [...list,...cfg.filter((s,i)=>$('cfg'+i).checked)].map(s=>{let f=data.files[s];return [join(join($('dest').value.trim().replace(/^\/+|\/+$/g,''),$('keep')?.checked?suggest(f,s):'').replace(/\/$/,''),f.name),s]})}
 let preview=()=>$('preview').textContent=proposed().map(([d])=>d).join('\n')
 $('content').oninput=preview;preview()
}
function edit(items,dir){
 if(!items.length)return alert('没有可编辑的本地计划')
 let single=items.length===1&&dir===undefined
 modal(single?'编辑文件':'批量编辑 '+items.length+' 项','操作<select id="mode"><option>移动或重命名</option><option>复制到仓库</option><option>移出计划</option></select><div id="fields">目标仓库<select id="target">'+Object.keys(data.plan.repos).map(r=>'<option>'+esc(r)+'</option>').join('')+'</select>'+(single?'完整文件路径':'目标目录（保留内部结构）')+'<input id="dest" value="'+esc(single?items[0].d:dir||'')+'"></div><pre>'+esc(items.map(x=>x.d+'\n'+x.src).join('\n'))+'</pre>仅修改本地计划，远端原文件将保留。',async()=>{
 let repos=structuredClone(data.plan.repos),mode=$('mode').selectedIndex,target=$('target').value
 if(mode!==1)items.forEach(x=>delete repos[repo][x.d])
 if(mode!==2)for(let x of items){
 let d=$('dest').value.trim();insert(repos[target],single?d:join(d,dir?x.d.slice(dir.length+1):x.d),x.src)}
 await save(repos)
 })
 $('target').value=repo;$('mode').onchange=()=>$('fields').hidden=$('mode').selectedIndex===2
}
$('modal').onclose=()=>$('content').oninput=null
bind('batch',()=>edit(rows.filter(x=>x.src&&(!$('filter').value||x.state===$('filter').value)&&x.d.toLowerCase().includes($('search').value.toLowerCase())), ''))
bind('expand',()=>{collapsed=collapsed.size?new Set():new Set(rows.map(x=>x.d.split('/')[0]));renderTree()})
bind('clear',()=>{chosen.clear();renderLocal()});bind('add',()=>add([...chosen]))
$('find').oninput=$('scope').onchange=()=>{searchClosed.clear();renderLocal()};$('search').oninput=$('filter').onchange=renderTree
$('repo').onchange=()=>{repo=localStorage.repo=$('repo').value;collapsed.clear();$('search').value=$('filter').value='';refresh()}
bind('new',()=>modal('添加模型仓库','仓库 ID<input id="rid" required placeholder="用户名/仓库名" value="'+esc(repo.split('/')[0])+'/">先添加本地草稿。若远端还不存在，可在「管理」中创建私有或公开仓库。',async()=>{
 let id=$('rid').value.trim();if(data.plan.repos[id])throw Error('仓库已存在')
 await save({...data.plan.repos,[id]:{}});$('repo').value=id;$('repo').onchange()
},'添加草稿'))
async function run(action,params){await api(action,params);await refresh()}
bind('scan',()=>run('scan'));bind('sync',()=>run('sync'))
bind('more',()=>{
 const canDelete=data.deletable?.includes(repo)
 const target=repo
 const sha=snap()?.sha
 modal('管理 '+esc(repo),'<select id="action">'+(snap()?'':'<option value="private">创建私有远端仓库</option><option value="public">创建公开远端仓库</option>')+'<option value="remove">仅移除本地仓库计划</option>'+(canDelete?'<option value="delete">永久删除 Hugging Face 远端仓库</option>':'')+'</select><div id="publish" hidden><label><input type="checkbox" id="confirmPublic"> 确认创建公开仓库，后续上传内容将对所有人可见</label></div><div id="removeInfo" hidden>本地计划将自动备份。远端仓库和原文件会保留，已有远端仓库在下一次同步时会重新出现。</div><div id="dangerZone" hidden>这会永久删除远端仓库及全部文件和历史。本地计划仍保留。请输入完整仓库名 <b>'+esc(target)+'</b><input id="confirmRepo" autocomplete="off"><label><input type="checkbox" id="permanent"> 我已了解远端删除不可撤销</label></div>',async()=>{
  if(target!==repo)throw Error('当前仓库已切换，请重新打开管理')
  const visibility=$('action').value
  if(visibility==='delete'){
   if($('confirmRepo').value!==target)throw Error('完整仓库名不一致')
   return run('delete-remote',{sha,confirm:target,permanent:$('permanent').checked})
  }
  if(visibility==='remove'){if(confirm('仅移除 '+target+' 的本地计划并备份？'))await run('remove-local',{remove:[target]});return}
  return run('create',{visibility,confirmPublic:$('confirmPublic').checked})
 })
 $('action').onchange=()=>{
  const mode=$('action').value
  $('confirmPublic').checked=$('permanent').checked=false
  $('publish').hidden=mode!=='public';$('removeInfo').hidden=mode!=='remove';$('dangerZone').hidden=mode!=='delete'
  $('confirmPublic').required=mode==='public';$('confirmRepo').required=$('permanent').required=mode==='delete'
  $('ok').textContent=({remove:'备份并移除',delete:'永久删除远端',private:'创建私有仓库',public:'创建公开仓库'})[mode]
 }
 $('action').onchange()
})
bind('upload',()=>{
 let items=rows.filter(x=>x.src&&x.state!=='已上传')
 if(!snap())return alert('请先核对远端。新仓库可在管理中创建。')
 if(!items.length)return alert('暂无需要上传的文件')
 if(items.some(x=>['缺失','待校验'].includes(x.state)))return alert('请先处理缺失文件并核对远端')
 let diff=items.filter(x=>x.state==='差异')
 modal('确认上传到 '+repo,'main · '+items.length+' 个文件 · '+size(items.reduce((n,x)=>n+x.bytes,0))+'<pre>'+esc(items.map(x=>x.state+'  '+x.d).join('\n'))+'</pre>提交说明<input id="message" value="Add '+items.length+' model files">'+(diff.length?'<label><input required type="checkbox" id="overwrite"> 允许更新以上 '+diff.length+' 个同名差异文件</label>':'')+(!snap().private?'<label><input required type="checkbox" id="public"> 确认向公开仓库发布</label>':'')+(items.some(x=>data.files[x.src].cfg)?'<label><input type="checkbox" required> 已检查配置，确认不含敏感信息</label>':'')+'上传前会再次核对远端，期间请保持服务运行。',()=>run('upload',{message:$('message').value,overwrite:!!$('overwrite')?.checked,public:!!$('public')?.checked,sha:snap().sha}),'确认上传')
})
bind('extras',()=>{
 let hints=data.links[repo][1]
 modal('配套文件',hints.length?'<div class="muted">根据已安排或自动匹配的权重查找。请检查路径、密钥和私密提示词，勾选只加入计划。</div>'+hints.map((h,i)=>
 '<label class="hint"><input type="checkbox" id="hint'+i+'" '+(h.conflict||h.planned||h.state==='已上传'?'disabled':'')+'> <b>'+esc(h.dest)+'</b><br>'+esc(data.files[h.src].aux)+' · <span class="state '+h.state+'">'+h.state+'</span> '+(h.conflict?'路径占用':h.planned?'已安排':'')+'<br><span class="muted">'+esc(h.src)+'</span></label>').join(''):'当前仓库尚未关联含配套文件的模型。',async()=>{
 let repos=structuredClone(data.plan.repos),changed=false
 hints.forEach((h,i)=>{if($('hint'+i).checked){insert(repos[repo],h.dest,h.src);changed=true}})
 if(changed)await save(repos)
 },hints.length?'加入所选文件':'关闭')
})
bind('overview',()=>{
 let r=data.report,keys=Object.keys(data.plan.repos).sort()
 modal('全部模型仓库',esc(r.error||[r.owner,r.time].filter(Boolean).join(' · ')||'尚未自动同步')+'<p class="muted">点击仓库名进入。勾选后可以批量移除本地计划，远端不变。</p>'+keys.map((k,i)=>{
 let t=data.remote[k],matches=Object.keys(data.links[k][0]).length+Object.values(data.states[k]).filter(v=>v==='已上传').length
 let info=(t?(t.private?'私有':'公开')+' · 远端 '+Object.keys(t.tree).length+' · 匹配 '+matches+' · '+t.time:'本地草稿')+' · 计划 '+Object.keys(data.plan.repos[k]).length
 return '<div class="line"><input type="checkbox" id="rm'+i+'"><button class="hint" type="button" id="repo'+i+'"><span class="pill '+repoBadge(k).color+'">'+repoBadge(k).label+'</span> <b>'+esc(k)+'</b><br>'+esc(info)+(r.results[k]?'<br>核对失败 · '+esc(r.results[k]):'')+'</button></div>'
 }).join(''),async()=>{
  const remove=keys.filter((k,i)=>$('rm'+i).checked)
  if(!remove.length)return
  if(confirm('移除以下本地计划？会自动备份。\n'+remove.join('\n')))await run('remove-local',{remove})
 },'移除勾选的本地计划')
 keys.forEach((k,i)=>$('repo'+i).onclick=()=>{$('modal').close();$('repo').value=k;$('repo').onchange()})
})
bind('all',()=>run('all'))
$('auto').checked=localStorage.auto!=='off'
async function automatic(){
 if(!data?.legacy&&$('auto').checked&&data?.login&&!data.job.busy&&!$('modal').open){
 try{await run(live?'live':'all')}catch(e){note(e.message)}
 }
}
$('auto').onchange=()=>{localStorage.auto=$('auto').checked?'on':'off';automatic()}
setInterval(automatic,30*60*1000)

function downloadPlan(name,content){
 const url=URL.createObjectURL(new Blob([content],{type:'application/octet-stream'}))
 const a=document.createElement('a');a.href=url;a.download=name.replace(/[\\/:*?"<>|]/g,'_');a.click();setTimeout(()=>URL.revokeObjectURL(url),30000)
}
bind('plans',async()=>{
 const {drafts,trash}=await api('drafts')
 const current={name:'当前计划',format:'model-shelf/1',repos:data.plan.repos}
 let preview=current,serial=0
 modal('计划与草稿','<div class="muted">草稿保存在本机。导出仅含仓库、路径和计划信息，不含权重或令牌。</div><details id="cleanup"><summary>批量删除草稿 / 回收站</summary><div class="line"><button id="markAll" type="button">全选草稿</button><button type="button" id="dropDrafts">放入回收站</button><button id="recover" type="button">恢复所选</button></div>'+drafts.map(d=>'<label><input class="draftCheck" type="checkbox" value="'+d.id+'"> '+esc(d.name+' · '+d.time+' · '+d.count+' 项')+'</label>').join('')+'<b>回收站 · '+trash.length+'</b>'+trash.map(d=>'<label><input type="checkbox" class="trashCheck" value="'+d.id+'"> '+esc(d.name+' · '+d.time)+'</label>').join('')+'</details><select id="pick"><option value="">当前计划</option>'+drafts.map(d=>'<option value="'+esc(d.id)+'">'+esc(d.name)+' · '+d.count+' 项 · '+esc(d.time)+'</option>').join('')+'<option value="file">导入 JSON 文件…</option></select><input type="file" id="jsonFile" hidden accept=".json"><div id="planPreview"></div><div class="line planTools"><button type="button" id="exportPlan">导出 JSON</button><button type="button" id="reportPlan">下载盘点报告</button></div><input id="draftName" maxlength="100" placeholder="草稿名称"><select id="planMode"><option value="save">另存为本地草稿</option><option value="merge">合并到当前计划，保留原排版</option><option value="replace">替换全部计划，先自动备份</option></select><div class="muted">只处理勾选的仓库。合并和替换均会自动备份，不会创建远端仓库或上传。</div>',async()=>{
  const repos=selection(),mode=$('planMode').value
  if(mode==='save'){
   await api('snapshot',{name:$('draftName').value,repos});await refreshDrafts();note('已保存草稿 · '+$('draftName').value)
  }else{
   if(mode==='replace'&&!confirm('将用所选仓库替换全部本地计划，继续吗？'))return Promise.reject(Error('已取消替换'))
   await api('apply',{repos,mode});repo=localStorage.repo=Object.keys(repos)[0];$('filter').value=$('search').value='';collapsed.clear();await refresh()
  }
 },'保存草稿')
 $('markAll').onclick=()=>{const boxes=[...document.querySelectorAll('.draftCheck')],all=boxes.every(b=>b.checked);boxes.forEach(b=>b.checked=!all)}
 async function recycle(restore){
  const ids=[...document.querySelectorAll(restore?'.trashCheck:checked':'.draftCheck:checked')].map(e=>e.value)
  if(!ids.length){$('error').textContent='请先勾选要操作的草稿';return}
  try{await api('trash',{ids,restore});await refreshDrafts();$('modal').close();await $('plans').onclick();$('cleanup').open=true}catch(e){$('error').textContent=e.message}
 }
 $('recover').onclick=()=>recycle(true);$('dropDrafts').onclick=()=>recycle(false)
 function selection(){
  if(!preview)throw Error('请选择有效的计划')
  const result=Object.fromEntries(Object.entries(preview.repos).filter((_,i)=>$('pickRepo'+i).checked))
  if(!Object.keys(result).length)throw Error('请至少选择一个仓库')
  return result
 }
 function show(doc){
  if(!doc?.repos||typeof doc.repos!=='object'||Array.isArray(doc.repos)||!Object.keys(doc.repos).length||doc.format&&doc.format!=='model-shelf/1')throw Error('不是支持的 Model Shelf 计划')
  const html=Object.entries(doc.repos).map(([r,m],i)=>{
   if(!m||typeof m!=='object'||Array.isArray(m)||Object.values(m).some(s=>typeof s!=='string'))throw Error('文件列表格式错误')
   const local=Object.values(m).map(s=>data.files[s]),missing=local.filter(f=>!f).length
   return '<label><input type="checkbox" checked id="pickRepo'+i+'"> <b>'+esc(r)+'</b> · '+local.length+' 项 · '+size(local.reduce((n,f)=>n+(f?.size||0),0))+(missing?' · 缺失 '+missing:'')+'</label><details><summary>查看路径</summary><pre>'+esc(Object.entries(m).map(([d,s])=>d+' ← '+s).join('\n'))+'</pre></details>'
  }).join('')
  preview=doc;$('planPreview').innerHTML=html;$('draftName').value=doc.name||'导入的计划';$('error').textContent=''
 }
 async function load(){
  const id=$('pick').value,token=++serial
  preview=null;$('error').textContent='';$('planPreview').innerHTML='';$('jsonFile').hidden=id!=='file'
  try{
   let doc=current
   if(id==='file'){
    const file=$('jsonFile').files[0];if(!file)return
    if(file.size>7500000)throw Error('文件太大，请分仓库导出')
    doc=JSON.parse(await file.text())
   }else if(id)doc=await api('draft',{id})
   if(token===serial)show(doc)
  }catch(e){$('error').textContent=e.message}
 }
 $('pick').onchange=$('jsonFile').onchange=load
 $('planMode').onchange=()=>{$('ok').textContent={save:'保存草稿',merge:'合并计划',replace:'替换全部'}[$('planMode').value]}
 $('exportPlan').onclick=()=>{try{
  const name=$('draftName').value||'ModelShelf'
  downloadPlan(name+'.json',JSON.stringify({format:'model-shelf/1',name,repos:selection()},null,2))
 }catch(e){$('error').textContent=e.message}}
 $('reportPlan').onclick=async()=>{try{downloadPlan('ComfyUI-plan.md',(await api('inventory')).text)}catch(e){$('error').textContent=e.message}}
 show(current)
})
bind('locate',()=>{
 const index=[],linked=new Set()
 for(const [r,m] of Object.entries(data.plan.repos)){
  const t=data.remote[r]?.tree||{},matches=data.links[r][0]
  for(const d of new Set([...Object.keys(m),...Object.keys(t)])){
   const src=m[d]||matches[d]||'',status=m[d]?data.states[r][d]:matches[d]?'已上传':'仅远端'
   if(src)linked.add(src)
   index.push({r,d,src,status})
  }
 }
 for(const src of Object.keys(data.files)){
  if(linked.has(src))continue
  const [r,d]=data.suggestions[src]||[data.files[src].source,data.files[src].name]
  index.push({r,d,src,status:'仅本地'})
 }
 modal('跨仓库查找模型','<input id="lookup" placeholder="输入模型、仓库或文件名，例如 Anima pose"><div id="quick"></div><div class="muted" id="hits"></div><div id="results"></div>',()=>{},'关闭')
 const quick=['Krea','MOSS','Anima','Illustrious','Wan','H3','ControlNet','Upscale']
 for(const key of quick){
  const b=document.createElement('button');b.type='button';b.textContent=key
  b.onclick=()=>{$('lookup').value=key;drawResults()};$('quick').append(b)
 }
 function drawResults(){
  const terms=$('lookup').value.trim().toLowerCase().split(/\s+/)
  const found=index.filter(x=>terms.every(term=>(x.r+' '+x.d+' '+x.src).toLowerCase().includes(term)))
  $('hits').textContent=found.length+' 条 · 仅本地文件显示建议分组，点击可定位'
  $('results').innerHTML=found.map((x,i)=>'<button type="button" class="hint" id="hit'+i+'"><span class="state '+x.status+'">'+x.status+'</span> <b>'+esc(x.r)+'</b><br>'+esc(x.d)+'<div class="muted">'+esc(x.src)+'</div></button>').join('')
  found.forEach((x,i)=>$('hit'+i).onclick=async()=>{
   $('modal').close()
   if(x.status==='仅本地'){
    $('find').value=x.src;$('scope').value='';$('find').oninput();$('local').scrollTop=0
    return
   }
   localStorage.repo=repo=x.r;collapsed.clear();$('search').value=x.d;$('filter').value=''
   await refresh();$('tree').scrollTop=0
  })
 }
 $('lookup').oninput=drawResults;$('lookup').focus();drawResults()
})
document.addEventListener('keydown',e=>{
 if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='k'&&data&&!live&&!$('modal').open){
  e.preventDefault();$('locate').click()
 }
})

function remoteKeys(){return (data.report.found??Object.keys(data.remote)).slice().sort((a,b)=>a.localeCompare(b))}
function repoBadge(id){
 const t=data.remote[id],r=data.report,known=remoteKeys().includes(id)
 const own=r.owner?.toLowerCase()===id.split('/')[0].toLowerCase()
 const tip='最近同步 '+(r.time||'未知')+' · 仅依据账号可见仓库判断'
 if(t&&(!own||known||!r.found))return {label:(r.error||r.results[id]?'缓存 · ':'已创建 · ')+(t.private?'私有':'公开'),color:r.error||r.results[id]?'gray':'green',tip,known}
 if(known)return {label:'已发现 · 待核对',color:'blue',tip,known}
 if(own&&r.found&&!r.error&&!t)return {label:'未创建 · 仅本地',color:'pending',pending:true,tip,known}
 return {label:t?'远端待确认':'未核实 · 本地计划',color:'gray',tip,known}
}
function renderDrafts(prefer){
 const pick=$('quickDraft'),prev=prefer??pick.value,all=data.drafts||[]
 pick.innerHTML='<option value="">选择草稿 · '+all.length+' 份</option>'+all.map(d=>'<option value="'+d.id+'">'+esc(d.name)+' · '+d.count+' 项 · '+esc(d.time.slice(5))+'</option>').join('')
 if(all.some(d=>d.id===prev))pick.value=prev
 updateDraftButtons()
}
function updateDraftButtons(){
 const blocked=data.legacy||!$('quickDraft').value
 $('loadDraft').disabled=$('mergeDraft').disabled=blocked||(data.job.busy&&data.job.action!=='live')
 $('deleteDraft').disabled=blocked
 $('saveDraft').disabled=data.legacy
 $('quickDraft').title=$('quickDraft').selectedOptions[0]?.textContent||''
}
async function refreshDrafts(prefer){
 data.drafts=(await api('drafts')).drafts
 renderDrafts(prefer)
}
function draftMessage(message,undo=null){
 $('draftText').textContent=message;$('draftMsg').hidden=false
 $('undoDraft').hidden=!undo;undoAction=undo
}
async function applyQuick(id,mode){
 if(!id)return
 const draft=await api('draft',{id})
 const result=await api('apply',{repos:draft.repos,mode})
 const previous=repo
 repo=localStorage.repo=Object.keys(draft.repos).includes(previous)?previous:Object.keys(draft.repos)[0]
 collapsed.clear();$('search').value=$('filter').value=''
 await refresh()
 const version=data.plan.version
 draftMessage((mode==='merge'?'已合并':'已加载')+'「'+draft.name+'」 · 原计划已备份',async()=>{
  if(version!==data.plan.version)throw Error('计划已经修改，请从草稿中选择应用前自动备份')
  await applyQuick(result.backup,'replace')
  draftMessage('已恢复应用前的计划')
 })
}
$('quickDraft').onchange=updateDraftButtons
bind('loadDraft',()=>applyQuick($('quickDraft').value,'replace'))
bind('mergeDraft',()=>applyQuick($('quickDraft').value,'merge'))
bind('saveDraft',async()=>{
 const name=prompt('为当前全部仓库计划命名','模型计划 '+new Date().toLocaleString())
 if(!name?.trim())return
 const result=await api('snapshot',{name:name.trim()})
 await refreshDrafts(result.id);draftMessage('已保存「'+name.trim()+'」')
})
bind('deleteDraft',async()=>{
 const id=$('quickDraft').value,draft=data.drafts.find(d=>d.id===id)
 if(!draft)return
 await api('trash',{ids:[id]})
 await refreshDrafts('')
 draftMessage('「'+draft.name+'」已放入回收站，当前计划未改变',async()=>{
  await api('trash',{ids:[id],restore:true});await refreshDrafts(id);draftMessage('已恢复草稿')
 })
})
bind('undoDraft',async()=>{if(undoAction)await undoAction()})
bind('createNow',()=>$('more').onclick())
function setView(mode){
 live=mode
 $('workspace').hidden=$('draftBar').hidden=$('draftMsg').hidden=live
 $('livePanel').hidden=$('liveTools').hidden=!live
 $('editView').setAttribute('aria-pressed',String(!live));$('liveView').setAttribute('aria-pressed',String(live))
 $('locate').hidden=$('scan').hidden=live
 if(!live)$('draftMsg').hidden=!$('draftText').textContent
 if(live)renderLive()
}
bind('editView',()=>setView(false))
bind('liveView',async()=>{
 if(live)return
 liveRepo=remoteKeys().includes(repo)?repo:liveRepo
 $('liveFind').value=$('liveSearch').value='';liveOpen.clear()
 setView(true)
 if(data.login&&!data.job.busy)await run('live')
})
bind('refreshLive',()=>run('live'))
function renderLive(){
 const keys=remoteKeys()
 if(!keys.includes(liveRepo))liveRepo=keys[0]||''
 $('refreshLive').disabled=data.job.busy
 $('liveStamp').textContent=(data.job.busy?'正在处理 · ':data.report.error||!data.login?'离线快照 · ':'最近同步 · ')+(data.report.time||'未同步')
 $('liveCount').textContent='远端仓库 · '+keys.length
 const list=$('liveList');list.replaceChildren()
 for(const k of keys){
  if(!k.toLowerCase().includes($('liveFind').value.trim().toLowerCase()))continue
  const b=document.createElement('button'),t=data.remote[k]
  b.className='liveRepo'+(k===liveRepo?' current':'')
  b.innerHTML='<span class="name">'+esc(k)+'</span><span class="path">'+(t?(t.private?'私有':'公开')+' · '+Object.keys(t.tree).length+' 个文件 · '+size(Object.values(t.tree).reduce((n,f)=>n+(f.size||0),0)):'暂无文件快照')+(data.report.results[k]?' · 核对失败':'')+'</span>'
  b.onclick=()=>{liveRepo=k;liveOpen.clear();$('liveSearch').value='';renderLive()}
  list.append(b)
 }
 if(!list.childElementCount)list.textContent=keys.length?'没有匹配仓库':'暂无可见远端仓库，请刷新'
 const t=data.remote[liveRepo]
 $('liveName').textContent=liveRepo||'远端文件'
 $('liveTime').textContent=t?'main · '+t.time:''
 $('liveLink').hidden=!liveRepo;$('liveLink').href='https://huggingface.co/'+liveRepo+'/tree/main'
 $('liveFoot').textContent=data.report.results[liveRepo]?'该仓库刷新失败，保留上次快照。':'只显示远端 main 文件，切换视图不会修改本地计划。'
 renderLiveTree()
}
function renderLiveTree(){
 const root=$('liveTree'),tree=data.remote[liveRepo]?.tree,q=$('liveSearch').value.trim().toLowerCase()
 root.replaceChildren()
 $('liveExpand').disabled=true
 const paths=Object.keys(tree||{}).sort().filter(d=>d.toLowerCase().includes(q))
 if(!paths.length){root.textContent=tree?(q?'没有匹配的远端文件':'该仓库为空'):'暂无文件快照';return}
 function walk(all,prefix='',depth=0){
  const dirs=new Map(),files=[]
  for(const path of all){
   const tail=path.slice(prefix.length)
   if(!tail.includes('/')){files.push(path);continue}
   const sub=prefix+tail.split('/')[0]+'/'
   if(!dirs.has(sub))dirs.set(sub,[])
   dirs.get(sub).push(path)
  }
  for(const [path,items] of dirs){
   const b=document.createElement('button'),open=liveOpen.has(path)||!!q
   b.className='liveEntry';b.style.paddingLeft=16+depth*18+'px'
   b.innerHTML=(open?'⌄':'›')+folder+'<b class="name">'+esc(base(path.slice(0,-1)))+'</b><span class="muted">'+items.length+' 项</span>'
   b.onclick=()=>{liveOpen.has(path)?liveOpen.delete(path):liveOpen.add(path);renderLiveTree()}
   root.append(b);if(open)walk(items,path,depth+1)
  }
  for(const path of files){
   const a=document.createElement('a')
   a.href='https://huggingface.co/'+liveRepo+'/blob/main/'+path.split('/').map(encodeURIComponent).join('/')
   a.target='_blank';a.rel='noreferrer';a.className='liveEntry';a.style.paddingLeft=24+depth*18+'px';a.title=path
   a.innerHTML='<span class="name">'+esc(base(path))+'</span><span class="muted">'+size(tree[path].size)+'</span> ↗'
   root.append(a)
  }
 }
 walk(paths)
 $('liveExpand').textContent=liveOpen.size?'折叠全部':'展开全部'
 $('liveExpand').disabled=!!q||!paths.some(p=>p.includes('/'))
}
$('liveSearch').oninput=renderLiveTree;$('liveFind').oninput=renderLive
bind('liveExpand',()=>{
 if(liveOpen.size)liveOpen.clear()
 else for(const p of Object.keys(data.remote[liveRepo]?.tree||{}))for(let i=0;i<p.length;i++)if(p[i]==='/')liveOpen.add(p.slice(0,i+1))
 renderLiveTree()
})
refresh().then(automatic).catch(e=>note(e.message))
function renderTransfer(t){
 const box=$('transfer')
 box.hidden=!t
 if(!t)return
 if(!t.finished&&box.dataset.last!=='running')box.open=true
 box.dataset.last=t.finished?'finished':'running'
 const fmt=v=>v==null?'—':size(Math.max(0,Math.floor(v)))
 const speed=v=>v==null?'—':fmt(v)+'/s'
 const elapsed=Math.floor(t.elapsed/60)+' 分 '+t.elapsed%60+' 秒'
 const pct=t.total?Math.min(100,100*t.done/t.total):null
 const bar=$('transferBar')
 if(pct===null)bar.removeAttribute('value');else bar.value=pct
 bar.hidden=t.finished&&!t.total
 $('transferTitle').textContent=t.repo+' · '+t.phase
 $('transferSummary').textContent=(t.count?t.completed+' / '+t.count+' 个文件 · '+fmt(t.done)+' / '+fmt(t.total)+' ('+pct.toFixed(1)+'%) · ':'')+elapsed
 const items=t.current?[t.current]:t.active
 $('transferItems').innerHTML=items.map(([name,n,total])=>'<div class="line"><span class="name" title="'+esc(name)+'">'+esc(name)+'</span><span>'+fmt(n)+' / '+fmt(total)+'</span><progress max="'+Math.max(total,1)+'" value="'+n+'"></progress></div>').join('')
 const ratio=t.measured?(100*t.dedup/t.measured).toFixed(2)+'%':'—'
 const metrics=[['进程读取',speed(t.readRate)],['Xet 处理',speed(t.processed)],['Xet 上传',speed(t.rate)],['已传数据',fmt(t.transferred??t.sent)],['新增分块',fmt(t.new)],['去重节省',fmt(t.dedup)],['去重率',ratio]]
 $('metrics').innerHTML=metrics.map(([label,value])=>'<div><span class="muted">'+label+'</span><strong>'+value+'</strong></div>').join('')
 $('transferDetail').textContent=[
  '跳过 '+t.skipped+' 个','哈希复用 '+t.cached+' 个','远端复制 '+t.reused+' 个（'+fmt(t.copied)+'）',
  t.commit?'提交 '+t.commit:'',
  !t.finished&&t.idle>=30?'已 '+t.idle+' 秒无进度更新，可能仍在等待服务器':'',
  '进程读取含系统缓存，上传量按 Xet 统计。去重结果在分块结束后显示。'
 ].filter(Boolean).join(' · ')
}
