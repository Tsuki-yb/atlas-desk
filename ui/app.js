const $ = selector => document.querySelector(selector);
const esc = value => String(value ?? '').replace(/[&<>"']/g, char=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[char]));
const format = value => value.toLocaleString('zh-CN');
const sources = {auto:'自动发现',ai:'AI 登记',manual:'手动登记'};
const details = {work:'下一步',code:'启动方式',out:'交付版本',asset:'来源与授权'};
const pages = {registration:'登记中心',projects:'项目总览',activity:'项目动态',results:'成果库',shelf:'归档库',all:'目录总览',star:'收藏目录',work:'工作目录',out:'产物目录',code:'工程源码',asset:'资源素材',ai:'AI 已登记',missing:'路径失效',history:'归档记录'};
const pageIcons = {registration:'spark',results:'out',activity:'clock',shelf:'box',all:'grid',pending:'edit',missing:'alert',history:'archive',ai:'spark'};
const sorts = {new:'最近更新',old:'最早更新',big:'占用空间',count:'文件数量',name:'名称顺序'};
const roles = {work:'工作',code:'工程',out:'产物',asset:'资源'};
let db, channel, page='projects', active='', sort='new', origin='', phase='', area='', grid=false, query='', serial=0, pending=new Map(), timer, chosen, preview;
const current = () => db.rows.find(row=>row.path===active);
const live = () => db.rows.filter(row=>!row.missing);
function size(bytes){
  const order = bytes ? Math.min(4,Math.floor(Math.log(bytes)/Math.log(1024))) : 0;
  return `${Number((bytes/1024**order).toFixed(order>0?1:0))} ${['B','KB','MB','GB','TB'][order]}`;
}
function date(seconds,full=false){
  const when = new Date(seconds*1000), now = new Date();
  const pad = value => String(value).padStart(2,'0');
  const time = `${pad(when.getHours())}:${pad(when.getMinutes())}`;
  if(!full && when.toDateString()===now.toDateString()) return `今天 ${time}`;
  const short = `${pad(when.getMonth()+1)}-${pad(when.getDate())}`;
  return full ? `${when.getFullYear()}-${short} ${time}` : (when.getFullYear()===now.getFullYear()?short:`${when.getFullYear()}-${short}`);
}
function notify(message,warning=false){
  clearTimeout(timer);
  const toast = $('#toast');
  ($('#modal').open?$('#modal'):document.body).append(toast);
  toast.textContent=message; toast.className=warning?'notice':''; toast.hidden=false;
  timer=setTimeout(()=>toast.hidden=true,warning?6500:2700);
}
function request(action,payload={},label=''){
  if(!channel || locked()) return Promise.reject(new Error('请等待当前任务完成。'));
  const ticket=String(++serial);
  if(label){
    ($('#modal').open?$('#modal'):document.body).append($('#wait'));
    $('#status').textContent=label; $('#wait').hidden=false;
  }
  return new Promise((resolve,reject)=>{
    pending.set(ticket,{resolve,reject,background:['refresh','projectPulse','refreshPreview'].includes(action)});
    channel.request(ticket,action,JSON.stringify(payload));
  });
}
function btn(action,caption,symbol='',style='secondary',extra=''){
  return `<button type="button" data-do="${action}" class="${style}" ${extra}>${symbol?icon(symbol,16):''}${caption}</button>`;
}
function tool(action,title,symbol,extra=''){
  return btn(action,'',symbol,'tool',`title="${title}" aria-label="${title}" ${extra}`);
}
function options(items,value){
  return Object.entries(items).map(([key,title])=>`<option value="${esc(key)}" ${value===key?'selected':''}>${esc(title)}</option>`).join('');
}
function matches(row,section){
  if(section==='missing') return row.missing;
  if(row.missing) return false;
  return section==='all'||row.kind===section||(section==='star'&&row.star)||(section==='ai'&&row.source==='ai')||(section==='pending'&&!row.translated);
}
function filtered(){
  if(page==='projects') return visibleProjects().flatMap(project=>project.rows);
  if(page==='activity')return matchingActivityProjects().flatMap(item=>item.rows);
  if(page==='results')return [];
  const compare = {new:(left,right)=>right.modified-left.modified, old:(left,right)=>left.modified-right.modified,
    big:(left,right)=>right.size-left.size,count:(left,right)=>right.count-left.count,name:(left,right)=>left.title.localeCompare(right.title,'zh-CN')};
  return db.rows.filter(row=>matches(row,page)&&(!origin||origin===row.source)&&(!phase||phase===row.stage)&&(!area||row.path.split('/')[0]===area)&&
    query.split(/\s+/).every(word=>[row.name,row.title,row.path,row.project,row.summary,row.tags,db.projectLabels?.[row.project]?.projectType,...(db.projectLabels?.[row.project]?.projectTags||[]),row.detail,row.agent,...row.recent].join(' ').toLowerCase().includes(word))).sort(compare[sort]);
}
function nav(){
  const selectedPage=page==='projects'&&shelfOnly?'shelf':page==='projects'&&aiOnly?'ai':page;
  const groups=projectGroups();
  const counts={
    projects:groups.length,results:db.results?.all?.length??0,
    shelf:groups.filter(g=>g.holdings?.length).length,activity:groups.filter(g=>g.progress.events.length).length,
    ai:groups.filter(g=>matchesProject(g,'ai')).length,history:db.history.length,registration:db.registration?.batches?.length||0
  };
  const navButton=id=>{
    const count=counts[id]??db.rows.filter(row=>matches(row,id)).length;
    if(!count&&id==='missing'&&page!==id)return '';
    return `<button data-do="navigate" data-page="${id}" title="${esc(pages[id])}" class="${selectedPage===id?'active':''}">${icon(pageIcons[id]||id)}<em>${pages[id]}</em><span>${count}</span></button>`;
  };
  const temp=groups.filter(g=>g.labels?.projectType==='临时').length, favorites=groups.filter(g=>g.star).length;
  const admin=['all','star','work','out','code','asset','ai','missing','history'];
  const showAdmin=managementExpanded||admin.includes(selectedPage);
  $('#nav').innerHTML=`<h6>项目</h6>${['projects','results','shelf','activity'].map(navButton).join('')}
    <h6>快速访问</h6><button data-do="tempLibrary" class="${selectedPage==='projects'&&natureFilter==='临时'?'active':''}">${icon('clock')}<em>临时项目</em><span>${temp}</span></button>
    <button data-do="favoriteLibrary" class="${selectedPage==='projects'&&projectTab==='star'?'active':''}">${icon('star')}<em>收藏项目</em><span>${favorites}</span></button>
    <button data-do="toggleManagement" class="managementToggle" aria-expanded="${showAdmin}" title="目录与登记管理">${icon('gear')}<em>目录管理</em>${icon(showAdmin?'down':'right',14)}</button>
    ${showAdmin?`<div class="managementNav">${admin.map(navButton).join('')}</div>`:''}`;
  $('.footnav [data-page=registration]')?.classList.toggle('active',selectedPage==='registration');
}
function hero(){
  const rows=live(), keys=new Set(rows.map(row=>row.path));
  const total=rows.filter(row=>{
    const parts=row.path.split('/');
    while(parts.length>1){parts.pop();if(keys.has(parts.join('/')))return false;}
    return true;
  });
  const stats=[['已索引记录',rows.length],['交付与文档',rows.filter(row=>row.kind==='out').length],['AI 登记目录',rows.filter(row=>row.source==='ai').length],['占用空间',size(total.reduce((sum,row)=>sum+row.size,0))]];
  return `<section class="hero">${mountain()}<div class="eyebrow"><span class="led"></span>工作区概览 <em> / </em> <span class="mono">${esc(db.root)}</span></div><div class="stats">${stats.map(([label,value])=>`<div><strong>${typeof value==='number'?format(value):value.replace(' ','<small> ') + '</small>'}</strong><span>${label}</span></div>`).join('')}</div></section>`;
}
function mini(row){
  return `<div class="mini ${row.kind}">${icon(row.isFile?'file':row.kind,20)}</div>`;
}
function source(row){
  return `<span class="source ${row.source}">${row.source==='ai'?icon('spark',13):'<i></i>'}${sources[row.source]}</span>`;
}
function table(){
  const rows=filtered();
  if(!rows.some(row=>row.path===active)) active=rows[0]?.path||'';
  $('#resultCount').textContent=rows.length;
  const container=$('#list');
  const saved=container.scrollTop;
  const labels=`<div class="cols headrow"><span>名称与路径</span><span>类型</span><span>记录来源</span><span>大小</span><span>最近更新</span></div>`;
  container.className=grid?'cards':'table';
  container.innerHTML=rows.length?(!grid?labels:'')+rows.map(row=>`<button class="row cols ${row.path===active?'selected':''}" data-do="select" data-path="${esc(row.path)}">
    <div class="identity">${mini(row)}<div><b title="${esc(row.title)}">${esc(row.title)}${row.star?icon('star',13,true):''}</b><small title="${esc(row.path)}">${esc(row.path)}</small></div></div>
    <span class="badge ${row.kind}">${roles[row.kind]}</span>${source(row)}<span class="numeric">${size(row.size)}</span><span class="when" title="${date(row.modified,true)}">${date(row.modified)}</span>
    </button>`).join(''):`<div class="empty">${icon('folder',44)}<h3>这里还没有记录</h3><p>${query||origin||phase||area?'换个关键词，或清除当前筛选条件。':'扫描工作区或登记目录后，记录会显示在这里。'}</p>${btn('clear','返回全部目录','layers')}</div>`;
  container.scrollTop=saved;
  inspect();
}
function inspect(){
  const row=current(), panel=$('#inspector');
  panel.classList.remove('expanded');
  if(!row){panel.innerHTML='<div class="empty">选择目录查看详情</div>';return;}
  const peers=live().filter(item=>belongs(item,row.project));
  const summary = row.summary||`${db.kinds[row.kind]}，包含 ${format(row.count)} 个文件${row.types.length?'，主要格式为 '+row.types.slice(0,3).map(([ext,count])=>`${ext}（${format(count)}）`).join('、'):''}。`;
  const line=(label,value)=>`<div class="prop"><span>${label}</span><b>${value}</b></div>`;
  panel.innerHTML=`<div class="panelhead"><b>目录详情</b><div>${tool('collapse','收起详情','close')}</div></div>
  <div class="panelbody">${folio(row.kind)}<div class="titleline"><h2>${esc(row.title)}</h2><button data-do="star" class="tool ${row.star?'gold':''}" title="${row.star?'取消收藏':'收藏'}">${icon('star',20,row.star)}</button></div>
  <div class="path"><span title="${esc(row.path)}">${esc(row.path)}</span>${tool('copyPath','复制绝对路径','copy')}</div>
  ${row.missing?`<p class="warn">上次扫描未找到此路径，仅保留历史信息。</p>${btn('reset','移除失效记录')}`:`<div class="actions">${btn('open','打开文件夹','open','primary')}${btn('edit','编辑','edit')}</div>`}
  ${row.missing?'':launchControls()+contextActions(row)}
  <section><h4>目录摘要</h4><p>${esc(summary)}</p>${row.tags?`<div class="tags">${row.tags.split(/[,，、\s]+/).filter(Boolean).map(tag=>`<span>${esc(tag)}</span>`).join('')}</div>`:''}
  ${row.errors?`<p class="warn">${row.errors} 处读取失败，统计可能不完整。</p>`:''}</section>
  <section>${line('所属项目',`<button class="textlink" data-do="group" ${row.missing?'disabled':''} title="关联同一项目下的其他目录">${esc(row.project)} ${icon('link',14)}</button>`)}
  ${line('项目目录',`${peers.length} 条`)}${line('当前阶段',`<span class="stage">${esc(row.stage)}</span>`)}${line(details[row.kind],esc(row.detail)||'未填写')}
  ${line('记录来源',`${sources[row.source]}${row.agent?' / '+esc(row.agent):''}${row.edited&&row.source==='ai'?'（已修订）':''}`)}${line('最近更新',date(row.modified,true))}${line('文件统计',`${format(row.count)} 个，${size(row.size)}`)}</section>
  ${row.recent.length?`<section><div class="titleline"><h4>最近文件</h4>${row.missing?'':btn('files','全部文件','list','textlink')}</div>${row.recent.map(file=>`<div class="recent" title="${esc(file)}">${icon('file',15)}<span>${esc(file)}</span></div>`).join('')}</section>`:''}
  </div>${row.missing?'':`<div class="panelbottom">${btn('archive','一键归档项目','archive','dark')}${tool('group','关联目录','link')}</div>`}`;
  $('.panelbody').scrollTop=0;
}
function render(keep=false){
  if(!db) return;
  applyAppearance(db.theme);
  const scroll=keep?$('#list')?.scrollTop:0;
  $('#workspace').textContent=db.root.split(/[\\/]/).pop(); $('#workspace').title=db.root;
  $('#scanTime').textContent=`上次扫描 ${date(db.scanned)}`;
  $('#crumb').textContent=pages[page==='projects'&&shelfOnly?'shelf':page==='projects'&&aiOnly?'ai':page]; $('#query').value=query;
  $('#stage').classList.toggle('history',page==='history'||page==='activity'||page==='registration');
  $('#stage').classList.toggle('activityMode',page==='activity');
  $('#stage').classList.toggle('resultMode',page==='results');
  nav();
  syncFrame();
  $('#stage').classList.toggle('projectMode',page==='projects');
  if(page==='projects'){renderProjects(scroll);return;}
  if(page==='activity'){renderActivity(scroll);return;}
  if(page==='results'){renderResults(scroll);return;}
  if(page==='registration'){registrationPage(scroll);return;}
  if(page==='history'){historyView();return;}
  const filters=[origin,phase,area].filter(Boolean).length;
  $('#main').innerHTML=`<div class="heading"><h1>${pages[page]}</h1><div>${db.warnings.length?btn('warnings',`${db.warnings.length} 条提醒`,'alert','secondary warn'):''}${btn('add','登记目录','plus','primary')}</div></div>
   ${page==='all'?hero():''}<div class="bar"><h3>目录列表 <small id="resultCount"></small></h3><div class="options">
   ${tool('ledger','导出筛选结果为 Excel','diagonal')}${btn('filter',`筛选${filters?' ('+filters+')':''}`,'filter',filters?'tinted':'secondary')}
   <label class="sort">${icon('sort',16)}<select id="sort" aria-label="排序">${options(sorts,sort)}</select>${icon('down',14)}</label>
   <div class="views">${tool('list','列表视图','list',grid?'':'aria-pressed="true"')}${tool('grid','卡片视图','grid',grid?'aria-pressed="true"':'')}</div></div></div>
   <div id="list"></div>`;
  table(); $('#list').scrollTop=scroll||0;
  studioBar();
}
function historyView(){
  const list=db.history.map((item,index)=>({...item,index})).filter(item=>`${item.file} ${item.project}`.toLowerCase().includes(query));
  $('#main').innerHTML=`<div class="heading"><h1>归档记录</h1>${btn('location','更改归档区','folder')}</div><p>默认位置：${esc(db.destination)}</p><div class="historylist">${list.map(item=>`<section><div class="titleline"><h3>${esc(item.project)}</h3><small>${date(item.created,true)}</small></div><p>${item.paths.length} 条记录　${format(item.count)} 个文件　${size(item.original)} 压缩至 ${size(item.size)}</p><p class="mono">${esc(item.file)}</p><div class="actions">${btn('showArchive','打开所在文件夹','open','secondary',`data-id="${item.index}"`)}${btn('verify','校验归档','shield','secondary',`data-id="${item.index}"`)}</div></section>`).join('')||'<div class="empty">暂无匹配的归档。选择目录后，可从详情面板创建归档。</div>'}</div>`;
  historyTools(list);
}
function closeModal(){
  $('#modal').classList.remove('welcome');
  $('#modal').removeAttribute('aria-labelledby');
  document.body.append($('#wait'),$('#toast')); $('#modal').close(); $('#modal').innerHTML='';
  if(catalogQueued)queueMicrotask(flushCatalogRefresh);
}
function dialog(title,body,confirm='',action='',wide=false){
  closeModal();
  const modal=$('#modal'); modal.className=wide?'wide':'';
  modal.innerHTML=`<div class="dialoghead"><h2>${title}</h2>${tool('close','关闭','close')}</div><div class="dialogbody">${body}</div>${confirm?`<div class="dialogfoot">${action==='close'?'':btn('close','取消')}${btn(action,confirm,'','primary')}</div>`:''}`;
  modal.showModal();
}
function field(title,key,value='',placeholder='',limit=100){
  return `<label>${title}<input id="${key}" value="${esc(value)}" placeholder="${esc(placeholder)}" maxlength="${limit}" ${key==='project'?'list="projects"':''}></label>`;
}
function selectField(title,key,items,value){
  return `<label>${title}<select id="${key}">${options(items,value)}</select></label>`;
}
const choices = list=>Object.fromEntries(list.map(item=>[item,item]));
function projectNames(){return `<datalist id="projects">${Object.keys(choices(live().map(row=>row.project))).map(name=>`<option value="${esc(name)}"></option>`).join('')}</datalist>`;}
function editForm(row){
  const entry=row||{kind:'work'};
  dialog(row?'编辑目录记录':'登记目录',`<div class="form"><label>工作区相对路径<div class="inline"><input id="relative" value="${esc(entry.path)}" placeholder="例如 work/physics-daily" ${row?'readonly':''}>${row?'':btn('browse','浏览','folder')}</div></label>
    <div class="two">${field('显示名称 / 译名','title',entry.title)}${field('所属项目','project',entry.project,'选择或新建项目',300)}</div>${projectNames()}
    <div class="two">${selectField('目录类型','kind',db.kinds,entry.kind)}${selectField('当前阶段','phase',choices(db.stages[entry.kind]),entry.stage)}</div>
    <label>目录摘要<textarea id="summary" maxlength="1200" rows="3" placeholder="记录用途、已完成的工作或交付范围">${esc(entry.summary)}</textarea></label>
    ${field(`<span id="detailTitle">${details[entry.kind]}</span>`,'detail',entry.detail,'',300)}${field('标签','tags',entry.tags,'用逗号或空格分隔',200)}
    <small>仅更新本地记录，不会重命名或移动文件。手动编辑的字段优先于 AI 登记。</small>${row?.edited?btn('reset','清除手动覆盖，恢复登记信息','','textlink'):''}</div>`,'保存记录','save',true);
}
function filterForm(){
  dialog('筛选目录',`<div class="form">${selectField('记录来源','origin',{'':'全部来源',...sources},origin)}${selectField('目录阶段','phase',{'':'全部阶段',...choices(Object.values(db.stages).flat())},phase)}${selectField('所在分区','area',{'':'全部分区',...choices(live().map(row=>row.path.split('/')[0]))},area)}${btn('clearFilters','清除筛选','','textlink')}</div>`,'应用筛选','apply');
}
function groupForm(archiving=false,restore=null){
  const row=current();
  const peers=live().filter(item=>archiving?belongs(item,row.project):item.project===row.project);
  const rest=live().filter(item=>item.project!==row.project).map(item=>({item,reasons:reasons(row,item)})).sort((left,right)=>right.reasons.length-left.reasons.length);
  const missing=db.rows.filter(item=>item.missing&&belongs(item,row.project));
  const warning=archiving&&missing.length?`<p class="warn">路径失效，无法打包：${missing.map(item=>esc(item.path)).join('、')}</p>`:'';
  function pick(item,suggest=[]){
    const checked=restore?restore.paths.includes(item.path):item.project===row.project&&(!archiving||item.archiveDefault!==false);
    const message=archiving&&item.archiveDefault===false?'过程目录 · 默认不打包':suggest.length?'建议关联 · '+suggest.join(' / '):archiving&&item.project!==row.project?'共享资源 · 手动勾选':'';
    return `<label class="pick" data-search="${esc([item.title,item.path,item.project].join(' ').toLowerCase())}"><input type="checkbox" value="${esc(item.path)}" ${checked?'checked':''} ${!archiving&&item.path===active?'disabled':''}>${mini(item)}<div><b>${esc(item.title)}</b><small>${esc(item.path)}</small>${message?`<small class="suggest">${esc(message)}</small>`:''}</div><span>${size(item.size)}</span></label>`;
  }
  const paths=peers.map(item=>pick(item)).join('')+(archiving?'':rest.map(({item,reasons})=>pick(item,reasons)).join(''));
  dialog(archiving?'项目归档':'关联项目目录',`<div class="form">${archiving?`<div class="destination"><b>${esc(row.project)}</b>${btn('group','修改关联','link','textlink')}</div><small>共享素材单独勾选。未选中的已登记子目录将从父目录中排除。</small>`:`${field('项目名称','project',row.project,'',300)}${projectNames()}<small>推荐项按名称、文件和时间排序，不会自动选中。勾选后改变其所属项目，取消已有项将其拆为独立项目。</small><input id="narrow" placeholder="搜索目录或项目">`}
  ${warning}<div class="picklist">${paths}</div>${archiving?`<div class="destination"><span>归档位置</span>${btn('location','更改位置','folder','textlink')}</div><div class="dirtext">${esc(db.destination)}</div>
  ${selectField('快照类型','mode',{full:'完整快照 · 独立 ZIP',delta:'增量快照 · 依赖同位置的上次归档'},restore?.increment?'delta':'full')}
  <label class="inline tick"><input type="checkbox" id="checkRefs" ${restore?.checkRefs===false?'':'checked'}>在本机解析代码、标记文件中的相对资源引用</label><small>不联网，不扫描正文中的凭据。资源另存至 resources/；原件不移动。</small>`:''}</div>`,archiving?'预览归档':'保存关联',archiving?'preview':'saveGroup',true);
}
async function fileList(offset=0,refresh=false){
  const term=refresh?'':$('#fileQuery').value;
  const result=await request('files',{path:active,query:term,offset,refresh},'正在读取文件列表…');
  const title=esc(current().title);
  const items=result.items.map(([modified,name,bytes])=>`<div class="inventory">${icon('file',16)}<div><b>${esc(name.split('/').pop())}</b><small>${esc(name)}<br>${date(modified,true)}　${size(bytes)}</small></div>${tool('peek','预览','eye',`data-path="${esc(name)}"`)}${tool('copyFile','复制路径','copy',`data-path="${esc(name)}"`)}${tool('openFile','打开所在文件夹','open',`data-path="${esc(name)}"`)}</div>`).join('');
  dialog('文件清单',`<div class="form"><b>${title}</b><div class="inline"><input id="fileQuery" value="${esc(term)}" placeholder="搜索文件名称、扩展名或子目录">${btn('findFiles','搜索','search')}</div><div class="inventorylist">${items||'<p>未找到匹配的文件。</p>'}</div><div class="destination"><small>共 ${format(result.count)} 个文件${result.errors?'，部分路径不可读':''}</small><div class="inline">${btn('pageFiles','上一页','','secondary',`data-id="${offset-50}" ${offset===0?'disabled':''}`)}${Math.floor(offset/50)+1} / ${Math.max(1,Math.ceil(result.count/50))}${btn('pageFiles','下一页','','secondary',`data-id="${offset+50}" ${offset+50>=result.count?'disabled':''}`)}</div></div></div>`,'完成','close',true);
}
async function preflight(extras=null){
  if(!extras)chosen={project:current().project,paths:checked(),checkRefs:$('#checkRefs').checked,increment:$('#mode').value==='delta',extras:[]};
  else chosen.extras=extras;
  preview=await request('plan',chosen,'检查归档范围、资源与基包…');
  const deps=preview.deps, candidates=Object.entries(deps.found||{});
  const refs=candidates.map(([path,source])=>`<label class="ref"><input type="checkbox" value="${esc(path)}" ${chosen.extras.includes(path)?'checked':''}><span>${esc(path)}<small>引用自 ${esc(source)}</small></span></label>`).join('');
  const note=(chosen.checkRefs||candidates.length)?`<details ${refs?'open':''}><summary>资源依赖 · 已解析 ${deps.scanned} 个文件，范围外 ${candidates.length} 项</summary>
    <small>仅检查前 600 个不超过 1 MB 的支持文件。跳过 ${deps.skipped} 项。未选的引用不会自动加入。</small>
    ${refs?`<div class="refList">${refs}</div>${btn('applyExtras','更新归档范围','refresh')}`:''}
    ${deps.missing?.length?`<p class="warn">未找到的相对引用（最多 40 条）：${esc(deps.missing.join('、'))}</p>`:''}</details>`:'';
  dialog('确认归档',`<div class="form"><h3>${esc(chosen.project)}</h3>
  <div class="summaryline"><b>快照 ${format(preview.count)} 个文件</b><b>本次写入 ${format(preview.written)} 个</b><b>${size(preview.required)}</b></div>
  <div class="dirtext">${esc(preview.destination)}　剩余 ${size(preview.free)}</div>
  ${preview.base?`<p>基包：${esc(preview.base.file)}。保留整条归档链，之后可合成独立包。</p><details><summary>不再纳入的文件（${preview.removed.length}）</summary><div class="sample mono">${preview.removed.map(esc).join('<br>')}</div></details>`:''}
  ${ArchReview.render(preview)}${note}<details open><summary>本次写入清单 · 快照含 ${preview.resources} 个资源</summary><input id="manifestFilter" placeholder="搜索写入清单"><div id="manifestSample" class="sample mono"></div><div class="destination" id="manifestNav"></div></details>
  <small>跳过 ${preview.skipped} 个排除项、链接或缓存入口。只按名称和路径排除敏感项，不检查正文。核对后再打包。</small>${btn('reselect','重新选择范围','','textlink')}</div>`,'确认打包','pack',true);
  showManifest(0);
  $('#manifestFilter').oninput=()=>showManifest(0);
  for(const input of document.querySelectorAll('.ref input'))input.onchange=()=>{$('[data-do="pack"]').disabled=true;notify('点击“更新归档范围”重新预览');};
}
function showManifest(offset){
  const word=$('#manifestFilter').value.toLowerCase();
  const rows=word?preview.sample.filter(item=>item.toLowerCase().includes(word)):preview.sample;
  $('#manifestSample').innerHTML=rows.slice(offset,offset+80).map(esc).join('<br>')||'没有匹配文件';
  $('#manifestSample').scrollTop=0;
  $('#manifestNav').innerHTML=`<small>${rows.length} 项</small><div>${offset?btn('manifestPage','上一页','','textlink',`data-id="${offset-80}"`):''}　${offset+80<rows.length?btn('manifestPage','下一页','','textlink',`data-id="${offset+80}"`):''}</div>`;
}
function aiForm(){
  const prompt=`优先通过栖卷 atlas-desk MCP 的 find_projects 和 register_work 登记。成功回执后不重复手写 JSON。MCP 不可用时，使用以下兼容规则。\n你正在工作区 ${db.root} 中处理任务。遵循已有工作区规则，完成后把同一项目分散的工程、工作、产物、资源目录一起登记。不要改动根目录配置，不要记录密钥、个人隐私或对话原文。\n在允许写入时，创建 work/atlas-registry/，新增一个唯一命名的 UTF-8 文件（时间戳-项目名.json），不要覆盖历史记录。写入 JSON 数组，每个目录一条。禁止绝对路径和 ..，同一项目所有条目沿用统一的 projectId 与 project 名称。projectId 使用稳定的英文、数字或短划线组合。\n每个项目在一条代表记录写 projectType（正式或临时）和 projectTags（1 至 6 个分类标签的字符串数组，每个最多 16 字）。长期维护或可复用交付通常为正式，一次性排查、短期试验或草稿通常为临时。优先沿用已有分类，信息不足可省略。目录标签 tags 另填。项目主分类填 mainCategory（中文分类或其标识），parentProjectId 使用已有实际项目或系列 ID，evidence 记录事实依据，未知归属可以省略。\n每个项目选一条代表记录，用 progress 写本次已完成内容和验证结果（最多 800 字），projectStage 填进行中、待验收、已完成、已暂停或受阻，nextStep 只写确定的下一步或阻塞原因（最多 300 字，无后续则为空字符串，不确定就省略）。同一批写入一个文件，避免重复进展，不要推测完成比例或替用户验收。\n必须登记可直接验收的产物。在相应条目填写 artifacts 数组，依次列出实际入口页面、成品文件及产物文件夹，每项填写相对于工作区的 path 和可读的 title，首项作为默认验收入口。更新时给出目前有效的完整清单。将 title 翻译为系统语言 ${db.lang}，不要改动磁盘目录名。只登记真实存在的相对路径，不要照抄样例。\nkind 可选 work（工作）、code（工程）、out（产物）、asset（资源）。stage 按类型选择：${JSON.stringify(db.stages)}。detail 分别记录下一步、启动方式、交付版本或素材来源。tags 用逗号分隔。agent 写你的名称。没有权限时安静跳过，不申请额外权限。\n示例：\n${JSON.stringify([{path:'projects/research',projectId:'research-2026',project:'研究报告',projectType:'正式',projectTags:['科研分析','数据处理'],kind:'code',title:'研究报告工程',lang:'zh',progress:'完成报告页面并核对图表。',projectStage:'待验收',nextStep:'核对结论和原始数据。'},{path:'deliverables/final-report',projectId:'research-2026',project:'研究报告',artifacts:[{title:'在线报告入口',path:'deliverables/final-report/index.html'},{title:'结项报告',path:'deliverables/final-report/report.pdf'}],title:db.lang==='zh'?'最终研究报告':'Final research report',lang:db.lang,kind:'out',stage:'待验收',summary:'报告已导出，等待校对。',detail:'v1.0',tags:'报告,研究',agent:'AI'}],null,2)}`;
  dialog('AI 登记助手',`<div class="form"><p>从栖卷启动 CLI 会自动附加登记规则。其他客户端可复制下方提示词。程序不会改写现有指令文件。</p><label>本次任务（可选）<textarea id="task" rows="2" placeholder="例如：整理本周课件，分别登记工程和交付目录"></textarea></label><label>预注入提示词<textarea class="mono" id="prompt" rows="10" readonly>${esc(prompt)}</textarea></label><small>登记文件留在 work/atlas-registry。重新扫描后自动合并，同一路径按字段采用最新登记，保留手动修改。未登记的目录仅标记为自动发现。</small></div>`,'复制提示词与任务','copyPrompt',true);
}
function settings(){
  dialog('工作区设置',`<div class="form"><div class="destination"><b>当前工作区</b>${btn('welcome','使用指引','help','textlink')}${btn('choose','切换','folder','textlink')}</div><div class="dirtext">${esc(db.root)}</div><div class="destination"><b>默认归档区</b>${btn('location','更改位置','folder','textlink')}</div><div class="dirtext">${esc(db.destination)}</div>
  <div class="destination"><b>自动更新目录</b><input type="checkbox" id="poll" ${db.preferences.poll?'checked':''}></div><small>每 15 秒检查 AI 登记，每 5 分钟复扫目录。编辑和归档时暂停。</small>
  <div class="destination"><b>启动 CLI 时自动附加登记规则</b><input type="checkbox" id="autoRegister" ${db.preferences.autoRegister?'checked':''}></div><small>按会话附加规则，串联同项目目录和验收产物。优先写入 work/atlas-registry。Codex 在中央区不可写时可按权限使用当前项目的 .atlas-registry。</small>
  <div class="destination"><b>启动 CLI 时接入栖卷 MCP</b><input type="checkbox" id="mcpRegister" ${db.preferences.mcpRegister?'checked':''}></div><small>只在栖卷启动的会话添加本地服务配置，现有全局客户端配置不受影响。</small>
  <div class="destination"><b>用 Claude 在后台整理未归类目录</b><input type="checkbox" id="backgroundAI" ${db.preferences.backgroundAI?'checked':''}></div><small>可选联网服务，需已配置 Claude Code 独立模式认证。提交相对路径、类型和扩展名，不读文件正文。每个工作区每天最多 3 批，每批 20 项，API 预算每批 0.25 美元。关闭后停止发起新请求。${esc(db.organizerStatus)}</small>
  <p>译名语言：${esc(db.lang)}。中文系统优先使用 AI 译名或离线词表，其他语言可通过 AI 登记。手动修改不影响原文件名。</p>
  <p>默认扫描 work、projects、project、tools、deliverables、docs、outputs、assets、resources 中的项目，以及其他普通顶层文件夹。跳过归档区、隔离区、凭据目录和隐藏项。自动发现不代表文件由 AI 创建。</p></div>`,'完成','close');
  settingsTools();
}
function go(section){
  stageChoice='';
  resetClassification();
  resetLibrary();
  if(section==='activity')resetActivity();
  aiOnly=section==='ai';
  shelfOnly=section==='shelf';
  if(aiOnly||shelfOnly)section='projects';
  if(section==='projects'){sort=layout.order;returnView=null;}
  page=section; projectTab='all'; origin=phase=area=query=''; active=section==='projects'?lastProjectPath():''; $('#stage').classList.remove('expanded'); render();if(section==='projects')rememberLibrary();
  if(section==='projects')$('.projectRow.selected')?.scrollIntoView({block:'nearest'});
}
function values(keys){return Object.fromEntries(keys.map(key=>[key,$('#'+key).value.trim()]));}
async function update(action,body,label,message){
  const view=await request(action,body,label);
  if(!view) return;
  db=view; closeModal();
  if(action==='choose'){restoreLayout(view);go('projects');}
  else if(action==='edit') {page='all';query=area=origin=phase=''; active=body.path.replaceAll('\\','/');render();$('.row.selected')?.scrollIntoView({block:'nearest'});}
  else render(true);
  if(message) notify(message);
}
async function act(button){
  const {do:action,path,id}=button.dataset;
  if(action.startsWith('welcome'))return welcomeAction(action,button);
  if(!db&&action!=='choose')return;
  if(await projectDeskAction(action,button))return;
  if(await registrationAction(action,button))return;
  if(await libraryAction(action,button))return;
  if(typeof resultsAction==='function'&&await resultsAction(action,button))return;
  if(await classificationAction(action,button))return;
  if(await shelfAction(action,button))return;
  if(await activityAction(action,button))return;
  if(await timelineAction(action,button))return;
  if(await workspaceAction(action,button))return;
  if(await projectAction(action,button))return;
  if(await studioAction(action,button))return;
  switch(action){
    case 'close':closeModal();break;
    case 'navigate':returnView=null;go(button.dataset.page);break;
    case 'choose':await update('choose',{},'选择工作区…','工作区已切换');break;
    case 'scan':await update('scan',{},'正在索引目录…','目录索引已更新');break;
    case 'select':active=path; table(); $('#stage').classList.add('expanded');break;
    case 'collapse':$('#stage').classList.remove('expanded');break;
    case 'open':await request('open',{path:active});break;
    case 'files':await fileList(0,true);break;
    case 'findFiles':await fileList();break;
    case 'pageFiles':await fileList(Number(id));break;
    case 'openFile':await request('open',{path});break;
    case 'copyFile':await request('copy',{text:db.root+'\\'+path.replaceAll('/','\\')});notify('已复制文件路径');break;
    case 'star':await update('star',{path:active});break;
    case 'add':editForm();break;
    case 'edit':editForm(current());break;
    case 'reset':await update('reset',{path:active},'刷新记录…','已清除本地覆盖，磁盘文件未变');break;
    case 'browse':{
      const picked=await request('folder');
      if(picked){
        const found=db.rows.find(item=>item.path===picked);
        if(found){active=picked; editForm(found);break;}
        $('#relative').value=picked;
        $('#title').value=$('#project').value=picked.split('/').pop();
        $('#kind').value=({projects:'code',tools:'code',deliverables:'out',docs:'out',outputs:'out',assets:'asset',resources:'asset'})[picked.split('/')[0]]||'work';
        $('#kind').dispatchEvent(new Event('change',{bubbles:true}));
      }break;
    }
    case 'save':await update('edit',{...values(['title','project','kind','summary','detail','tags']),path:$('#relative').value.trim(),stage:$('#phase').value},'保存记录…','目录记录已保存');break;
    case 'group':groupForm();break;
    case 'saveGroup':await update('group',{project:$('#project').value.trim(),paths:checked(),previous:current().project},'正在关联…','项目关联已更新');break;
    case 'filter':filterForm();break;
    case 'apply':origin=$('#origin').value;phase=$('#phase').value;area=$('#area').value;closeModal();render();break;
    case 'clearFilters':phase=area=origin='';closeModal();render();break;
    case 'clear':go('all');break;
    case 'grid':case 'list':grid=action==='grid';render();break;
    case 'copyPath':await request('copy',{text:db.root+'\\'+active.replaceAll('/','\\')});notify('完整路径已复制');break;
    case 'prompt':aiForm();break;
    case 'copyPrompt':await request('copy',{text:[$('#task').value.trim(),$('#prompt').value].filter(Boolean).join('\n\n')});closeModal();notify('已复制，请粘贴到 AI 客户端');break;
    case 'settings':settings();break;
    case 'location':{
      const view=await request('location');
      if(view){db=view;if($('.picklist'))$('.dirtext').textContent=db.destination;else if($('#modal').open)settings();else render();}break;
    }
    case 'archive':groupForm(true);break;
    case 'preview':await preflight();break;
    case 'pack':db=await request('archive',{...chosen,token:preview.token},'准备打包…');closeModal();go('history');notify('归档已保存并校验通过');break;
    case 'showArchive':await request('open',{index:Number(id)});break;
    case 'verify':notify(`${await request('verify',{index:Number(id)},'逐文件校验中…')} 个文件校验通过`);break;
    case 'warnings':dialog('扫描提醒',`<p>${db.warnings.map(esc).join('<br>')}</p>`);break;
  }
}
const checked=()=>Array.from(document.querySelectorAll('.pick input:checked'),input=>input.value);
document.addEventListener('click',event=>{
  const button=event.target.closest('[data-do]');
  if(button&&!locked()) act(button).catch(error=>notify(error.message,true));
});
document.addEventListener('input',event=>{
  const input=event.target;
  if(input.id==='query'&&db){query=input.value.trim().toLowerCase();$('#clearQuery').hidden=!input.value;$('#stage').classList.remove('expanded');if(page==='activity')renderActivity(0);else if(page==='results')renderResults(0);else if(page==='registration')registrationPage(0);else if(page==='history')historyView();else{if(page==='projects')projectList();else table();$('#list').scrollTop=0;}if(page==='projects')rememberLibrary();}
  if(input.id==='commandQuery')commandResults();
  if(input.id==='projectTagInput')refreshPalette();
  if(input.id==='narrow') document.querySelectorAll('.pick').forEach(item=>item.hidden=!item.dataset.search.includes(input.value.trim().toLowerCase()));
});
document.addEventListener('change',event=>{
  const input=event.target;
  if(input.id==='mainCategory'){mainCategory=input.value;seriesFilter='';libraryRefresh();}
  if(input.id==='savedView'&&input.value)applySavedView(input.value);
  if(input.id==='categoryFilter'){categoryFilter=input.value;applyClassificationFilter();}
  if(input.id==='projectPhase'){stageChoice=input.value;active='';render();}
  if(input.id==='activityRange'){activityRange=input.value;renderActivity(0);}
  if(input.id==='sort'){sort=input.value;if(page==='projects'){layout.order=sort;rememberLibrary();projectList();}else table();$('#list').scrollTop=0;}
  if(input.id==='kind'){$('#phase').innerHTML=options(choices(db.stages[input.value]));$('#detailTitle').textContent=details[input.value];}
  if(['poll','autoRegister','backgroundAI','mcpRegister'].includes(input.id)) preference(input).catch(error=>notify(error.message,true));
  if(input.id==='appearance')changeTheme(input.value).catch(error=>notify(error.message,true));
});
document.addEventListener('keydown',event=>{
  if(event.isComposing||event.keyCode===229||$('#modal.welcome[open]'))return;
  if(db&&!locked()&&event.ctrlKey&&event.key.toLowerCase()==='k'&&!$('#modal').open){event.preventDefault();showCommand();return;}
  if($('#commandQuery')&&event.key==='Enter'){event.preventDefault();$('#commandResults [data-do]')?.click();return;}
  if(db&&!locked()&&workspaceKeys(event))return;
  if(event.key==='Enter'&&event.target.id==='fileQuery')$('[data-do="findFiles"]').click();
  if($('#modal').open||locked())return;
  if(event.ctrlKey&&event.key.toLowerCase()==='k'){event.preventDefault();$('#query').select();}
  if(event.key==='Escape')$('#stage').classList.remove('expanded');
  if(event.key==='F5'){event.preventDefault();$('#refresh').click();}
});
$('#modal').addEventListener('cancel',event=>{event.preventDefault();if(!locked()&&(db||!$('#modal.welcome')))closeModal();});
document.querySelectorAll('[data-icon]').forEach(node=>node.outerHTML=icon(node.dataset.icon));
$('#main').innerHTML='<div class="empty"><img src="mark.svg" width="56" alt="栖卷"></div>';
new QWebChannel(qt.webChannelTransport,async connection=>{
  channel=connection.objects.atlas;
  channel.workspaceChanged.connect(scheduleCatalogRefresh);
  channel.status.connect(label=>$('#status').textContent=label);
  channel.finished.connect((ticket,text)=>{
    const {value,error}=JSON.parse(text), task=pending.get(ticket);
    pending.delete(ticket);if(!task.background)$('#wait').hidden=true;
    if(error)task.reject(new Error(error));else task.resolve(value);
    if(catalogQueued)queueMicrotask(flushCatalogRefresh);
  });
  try{
    try{db=await request('init',{},'正在读取工作区…');}
    catch(error){await showWelcome('无法打开上次的工作目录。'+error.message);return;}
    if(!db){await showWelcome();return;}
    restoreLayout(db);render();
    $('.projectRow.selected')?.scrollIntoView({block:'nearest'});
    if(forceRefresh)silentSync();
  }catch(error){notify(error.message,true);}
});
setInterval(silentSync,15000);
setInterval(refreshVisiblePreview,2200);
