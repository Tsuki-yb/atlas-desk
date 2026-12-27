let projectTab = 'all', aiOnly = false, deferred = false;
const locked = () => Array.from(pending.values()).some(task=>!task.background);

async function preference(input){
  input.disabled=true;
  try{
    db=await request('preference',{key:input.id,enabled:input.checked});
    render(true);
  }catch(error){
    input.checked=!input.checked;
    throw error;
  }finally{input.disabled=false;}
}

let syncing=false;
async function silentSync(){
  if(!db||locked()||syncing||composingQuery||$('#modal').open)return;
  syncing=true;
  try{
    const view=await request('refresh',{deferred,force:forceRefresh});
    if(!view||view.root!==db.root)return;
    forceRefresh=false;
    deferred=locked()||composingQuery||$('#modal').open;
    if(deferred){
      catalogQueued=true;
      return;
    }
    const offset=$('.panelbody')?.scrollTop||0;
    const before=active;
    const focus=document.activeElement;
    const raw=$('#query').value;
    const selection=focus===$('#query')?[focus.selectionStart,focus.selectionEnd]:null;
    const action=focus.closest('#inspector')?focus.dataset.do:'';
    const prior=page==='projects'?labelProject():null;
    db=view;
    if(prior&&!prior.archived){
      const id=prior.lead.projectId;
      const next=live().find(row=>id?row.projectId===id:row.project===prior.key);
      if(next)active=next.path;
    }
    render(true);
    if(raw.trim().toLowerCase()===query)$('#query').value=raw;
    if(selection)$('#query').setSelectionRange(...selection);
    if((before===active||prior?.key&&labelProject()?.key===prior.key)&&$('.panelbody')){
      $('.panelbody').scrollTop=offset;
      if(focus.matches('.projectRow'))$('.projectRow.selected')?.focus({preventScroll:true});
      else if(focus.id&&!focus.isConnected)document.getElementById(focus.id)?.focus({preventScroll:true});
      else if(action&&!focus.isConnected){
        const buttons=[...$('#inspector').querySelectorAll('[data-do]')];
        buttons.find(b=>b.dataset.do===action&&b.dataset.tab===focus.dataset.tab&&b.offsetWidth)?.focus({preventScroll:true});
      }
    }
  }catch(error){
    $('#scanTime').textContent='自动更新暂停 · 将重试';
    $('#scanTime').title=error.message;
  }finally{
    syncing=false;
    flushCatalogRefresh();
  }
}

function independent(rows){
  const keys=new Set(rows.map(row=>row.path));
  return rows.filter(row=>{
    const parts=row.path.split('/');
    while(parts.length>1){parts.pop();if(keys.has(parts.join('/')))return false;}
    return true;
  });
}

const layout={mode:'gallery',folded:false,compact:false,last:'',order:'new',savedViews:[],library:{},managementExpanded:false};
let returnView=null,forceRefresh=false,projectsShown=[];
function restoreLayout(view){
  workspaceTarget='.';
  shelfOnly=false;
  resetClassification();
  stageChoice='';
  resetActivity();
  if(!view)return;
  const saved=view.layout||{};
  returnView=null;aiOnly=false;projectTab='all';query='';grid=false;
  layout.mode=saved.mode==='list'?'list':'gallery';
  layout.folded=saved.folded===true;layout.compact=saved.compact===true;
  layout.last=typeof saved.last==='string'?saved.last:'';
  layout.order=Object.hasOwn(sorts,saved.order)?saved.order:'new';
  layout.savedViews=Array.isArray(saved.savedViews)?saved.savedViews.slice(0,12):[];
  layout.library=saved.library||{};
  managementExpanded=!!saved.managementExpanded;
  resetLibrary();
  sort=layout.order;
  restoreLibrary(layout.library);
  active=lastProjectPath();
  forceRefresh=!!view.cached;
}

function remember(){
  channel.remember(JSON.stringify({...layout,root:db.root}));
}

function syncFrame(){
  displayTarget();
  document.body.classList.toggle('rail',layout.folded);
  document.body.classList.toggle('detailOpen',!!returnView&&page!=='projects');
  $('#toggleRail').title=layout.folded?'展开导航':'收起导航';
  $('#backProject').hidden=!returnView || page==='projects';
  $('#workspaceName').textContent=$('#workspace').textContent;
  $('#themeToggle').title=document.documentElement.dataset.theme==='dark'?'切换到浅色':'切换到深色';
  $('#themeToggle').innerHTML=icon(document.documentElement.dataset.theme==='dark'?'sun':'moon');
  $('#query').placeholder=page==='projects'?'搜索项目、路径、标签或产物…':page==='activity'?'搜索项目、进展、下一步或来源…':page==='history'?'查找归档包或项目…':'搜索名称、目录或标签…';
  $('#query').value=query;$('#clearQuery').hidden=!query;
  $('#scanTime').textContent=(forceRefresh?'正在更新':db.preferences.poll?'自动更新':'本地索引')+' · '+date(db.scanned).replace('今天 ','');
}

function projectGroups(){
  const groups=new Map();
  for(const row of live()){
    if(!groups.has(row.project))groups.set(row.project,[]);
    groups.get(row.project).push(row);
  }
  const priority=['code','work','out','asset'];
  const result=Array.from(groups,([key,rows])=>{
    rows.sort((left,right)=>right.modified-left.modified);
    const latest=rows[0], lead=priority.map(kind=>rows.find(row=>row.kind===kind)).find(Boolean);
    const main=rows.find(row=>row.path===key);
    const translated=db.lang==='zh'&&!/[\u3400-\u9fff]/.test(key)&&/[\u3400-\u9fff]/.test(lead.title);
    const title=main?.title||(translated?lead.title:key);
    const primary=independent(rows);
    const bytes=primary.reduce((sum,row)=>sum+row.size,0);
    const count=primary.reduce((sum,row)=>sum+row.count,0);
    const kinds=priority.filter(kind=>rows.some(row=>row.kind===kind));
    const output=rows.find(row=>row.kind==='out')||rows.find(row=>row.artifacts?.length);
    const highlights=rows.flatMap(row=>(row.highlights||row.recent.filter(name=>!/(^|\/)_internal\/|\.(dll|pyd|pyc|log)$/i.test(name)).map(name=>[name,null,row.modified,1])).map(
      ([file,size,modified,score])=>({row,file,path:row.isFile?row.path:row.path+'/'+file,size,modified,score})))
      .sort((a,b)=>Number(b.row.kind==='out')-Number(a.row.kind==='out')||b.score-a.score||b.modified-a.modified);
    const files=Array.from(new Map(highlights.map(item=>[item.path,item])).values());
    const formats=[...new Set(rows.flatMap(row=>row.types.slice(0,3).map(pair=>pair[0])))].slice(0,3);
    const artifacts=projectArtifacts(rows,files);
    const progress=progressOf(key);
    const summary=rows.find(row=>row.kind==='code'&&row.summary)?.summary||rows.find(row=>row.summary)?.summary||rows.find(row=>row.overview)?.overview||
      (files.length?'近期文件 · '+baseName(files[0].path):formats.length?formats.join('、')+' 等 '+format(count)+' 个文件':latest.path);
    const info=rows.flatMap(row=>[row.path,row.project,row.title,row.summary,row.overview,row.tags,row.detail,row.agent,...row.recent])
      .concat(files.map(file=>file.path)).concat(artifacts.map(entry=>entry.path+" "+entry.title)).concat([title,progress.stage,progress.latest,progress.nextStep],progress.events.map(entry=>[entry.text,entry.nextStep,entry.agent].join(' '))).join(' ').toLowerCase();
    return {key,rows,lead,title,summary,progress,modified:Math.max(latest.modified,progress.updated),size:bytes,count,kinds,output,artifacts,info,files,star:db.projectStars.includes(key)};
  });
  mergeHoldings(result);
  result.forEach(item=>{attachLabels(item);groupInfo(item);if(!item.archived)item.modified=meaningfulTime(item);});
  return result;
}
const isRecent=group=>!group.archived&&meaningfulTime(group)>=Date.now()/1000-604800;
const baseName=path=>path.split('/').pop();
function matchesProject(group,tab){
  if(tab==='all')return true;
  if(tab==='star')return group.star;
  if(tab==='week')return isRecent(group);
  if(tab==='out')return !!group.output;
  if(tab==='sDrive'||tab==='eDrive')return itemHolds(group,tab==='sDrive'?'S':'E');
  if(tab==='linked')return !!group.holdings?.length&&!group.archived;
  if(tab==='ai')return group.holdings?.length||group.rows.some(row=>row.source==='ai');
  return group.kinds.includes(tab);
}
function scopedProjects(){
  const groups=projectGroups();
  return shelfOnly?groups.filter(item=>item.holdings?.length):aiOnly?groups.filter(group=>matchesProject(group,'ai')):groups;
}
function visibleProjects(groups=scopedProjects()){
  const compare={new:(left,right)=>Number(!!left.archived)-Number(!!right.archived)||right.modified-left.modified||left.title.localeCompare(right.title,'zh-CN'),old:(left,right)=>Number(!left.modified)-Number(!right.modified)||left.modified-right.modified,
    big:(left,right)=>right.size-left.size,count:(left,right)=>right.count-left.count,name:(left,right)=>left.title.localeCompare(right.title,'zh-CN')};
  const words=query.trim().toLowerCase().replaceAll('\\','/').split(/\s+/);
  return groups.filter(group=>matchesProject(group,projectTab)&&stageMatches(group)&&classMatches(group)&&libraryMatches(group)&&words.every(word=>group.info.includes(word))).sort(compare[sort]);
}

function renderProjects(scroll){
  const groups=scopedProjects();
  $('#main').innerHTML=libraryToolbar(groups)+`<div id="list" class="projects libraryGrid ${layout.mode}" aria-label="项目列表"></div>`;
  projectList(groups);
  $('#list').scrollTop=scroll||0;
}

function tone(item){
  const title=item.title+' '+item.key;
  if(/物理|physics|力学|动量|电学|电路|运动|牛顿/.test(title))return ['atom','skyBlue'];
  if(/化学|chem|生物|细胞|实验|水解/.test(title))return ['flask','iris'];
  if(/电影|视觉|设计|插画|美术|图片|图像|素材/i.test(title))return ['asset','rose'];
  if(/试卷|考试|试题|练习|习题|题库|讲义|课程|复习|教案|笔记|exam/i.test(title))return ['book','amber'];
  if(/工具|助手|平台|管理|Atlas|系统/i.test(title))return ['cube','violet'];
  if(/演示|汇报|报告|PPT|论文/i.test(title))return ['trend','coral'];
  return {code:['code','violet'],asset:['asset','rose'],work:['work','skyBlue'],out:['out','iris']}[item.lead.kind];
}

function projectMark(item){
  const [glyph,palette]=tone(item);
  return `<span class="projectMark ${palette}" aria-hidden="true"><i></i><i></i><b>${icon(glyph,21)}</b></span>`;
}

function highlight(text){
  const terms=query.trim().split(/\s+/).filter(Boolean).slice(0,8);
  if(!terms.length)return esc(text);
  const pattern=terms.map(term=>term.replace(/[.*+?^${}()|[\]\\]/g,'\\$&')).join('|');
  return text.split(new RegExp('('+pattern+')','ig')).map((part,index)=>index%2?`<mark>${esc(part)}</mark>`:esc(part)).join('');
}

function card(item,index,selected){
  const key=esc(item.lead.path), title=item.title;
  const [glyph,palette]=tone(item);
  const summary=projectDigest(item);
  const stage=item.archived?'已归档':item.progress.stage||'';
  const dateLabel=meaningfulTime(item)?date(meaningfulTime(item)).replace('今天 ',''):'';
  return `<article class="projectCard slimCard ${selected?'chosen':''}">
    <button data-do="project" data-index="${index}" data-path="${key}" class="projectRow ${selected?'selected':''}" aria-pressed="${selected}" tabindex="${selected?0:-1}">
      <span class="slimIcon ${palette}">${icon(glyph,20)}</span>
      <span class="projectText"><strong title="${esc(title)}">${highlight(title)}</strong><span title="${esc(summary)}">${highlight(summary)}</span></span>
      <span class="slimMeta"><small title="${esc(primaryCategory(item))}">${item.labels?.projectType==='临时'?'临时 · ':''}${esc(dateLabel||primaryCategory(item))}</small>${stage?stageBadge(stage)||`<span class="slimStatus">${esc(stage)}</span>`:''}</span>
    </button><div class="cardTools">
      ${tool(item.archived?'openHolding':'openFile','打开项目位置','open',`data-path="${key}"`)}
      <button data-do="cardStar" data-path="${key}" class="tool ${item.star?'gold':''}" aria-pressed="${item.star}" title="收藏项目">${icon('star',15,item.star)}</button></div>
  </article>`;
}

function projectList(groups=scopedProjects()){
  const results=projectsShown=visibleProjects(groups);
  const selected=results.find(item=>item.lead.path===active||item.rows.some(row=>row.path===active))||results[0];
  active=selected?.lead.path||'';
  $('#matches').textContent=results.length+' 项';
  const list=$('#list'), top=list.scrollTop;
  $('#stage').classList.toggle('searching',!!query);
  const fresh=!groups.length&&!db.rows.length&&!query&&!aiOnly&&!shelfOnly&&projectTab==='all';
  list.innerHTML=fresh?`<div class="empty firstProject">${icon('folder',38)}<h3>开始第一个项目</h3>
    <p>在工作区里为项目新建文件夹，或从顶栏启动 AI。<br>添加文件后按 F5 刷新，项目就会出现在这里。</p>
    <div class="inline">${btn('openFile','打开工作目录','folder','primary')}${btn('welcome','使用指引','help')}</div></div>`:libraryCards(results,selected)||
    `<div class="empty">${icon(projectTab==='star'?'star':'search',38)}<h3>${projectTab==='star'&&!query&&!natureFilter&&!categoryFilter&&!stageChoice?'还没有收藏项目':aiOnly&&projectTab==='all'&&!query&&!natureFilter&&!categoryFilter&&!stageChoice?'还没有 AI 登记项目':'没有匹配的项目'}</h3><p>${projectTab==='star'&&!query&&!natureFilter&&!categoryFilter&&!stageChoice?'点击项目卡上的星标，常用项目会收在这里。':aiOnly&&projectTab==='all'&&!query&&!natureFilter&&!categoryFilter&&!stageChoice?'通过顶栏启动 AI，完成任务后将在这里显示已登记的项目。':'试试较短的名称，或者清除当前筛选。'}</p>${btn('resetProjectTab','清除全部筛选')}</div>`;
  list.scrollTop=top;
  projectInspector(selected);
}

function chooseProject(index,expand=true,focus=false){
  const item=projectsShown[index];
  if(!item)return;
  let button=$('.projectRow[data-index="'+index+'"]');
  if(!button){const parent=parentSeries(item);if(parent){mainCategory=primaryCategory(item);seriesFilter=parent.key;active=item.lead.path;libraryRefresh();button=$('.projectRow.selected');}if(!button)return;}
  $('#list .seriesCard.chosen')?.classList.remove('chosen');
  const previous=$('.projectRow.selected');
  if(previous){
    previous.classList.remove('selected');previous.setAttribute('aria-pressed','false');previous.tabIndex=-1;
    previous.parentElement.classList.remove('chosen');
  }
  button.classList.add('selected');button.setAttribute('aria-pressed','true');button.tabIndex=0;
  button.parentElement.classList.add('chosen');
  active=item.lead.path;
  if(layout.last!==item.key){layout.last=item.key;rememberLibrary();}
  projectInspector(item);
  if(focus)button.focus({preventScroll:true});
  button.scrollIntoView({block:'nearest'});
  if(expand)$('#stage').classList.add('expanded');
}

function launchControls(item=null){
  const last=item&&db.clientSessions?.projects?.[item.key];
  return `${last&&last.resumeMode!=='unavailable'?btn('continueAI',last.client==='claude'?'继续 Claude Code':'继续 Codex','play','primary continueAI',`title="${esc(last.cwd)} · ${last.resumeMode==='exact'?'恢复会话':'打开会话选择器'}"`):''}<div class="launchers">${btn('launch','Codex','terminal','primary','data-client="codex" title="在所示目录启动 Codex"')}${btn('launch','Claude Code','rays','secondary','data-client="claude" title="在所示目录启动 Claude Code"')}</div>`;
}

function projectInspector(item){
  const panel=$('#inspector');
  if(!item||item.archived)resetProjectDesk();
  if(!item){delete panel.dataset.key;panel.innerHTML='<div class="empty">选择项目查看详情</div>';$('#stage').classList.remove('expanded');return;}
  if(item.archived){archiveInspector(panel,item);return;}
  const {lead,rows}=item;
  const state=projectDeskState(item);
  panel.dataset.key=item.key;
  const shared=live().filter(row=>row.project!==item.key&&row.shared?.includes(item.key));
  const progress=item.progress;
  const snapshot=db.history.find(entry=>entry.project===item.key);
  const details=[...rows,...shared].map(row=>`<div class="member"><button data-do="jump" data-path="${esc(row.path)}">
    <span class="badge ${row.kind}">${row.project===item.key?roles[row.kind]:'共享'}</span><span title="${esc(row.path)}"><b>${esc(row.title)}</b><small>${esc(row.path)}</small></span></button>${tool('openFile','打开所在文件夹','open',`data-path="${esc(row.path)}"`)}</div>`);
  const launchPath=lead.isFile?lead.path.split('/').slice(0,-1).join('/')||'.':lead.path;
  const results=db.results?.projects?.[item.key]||[];
  const pendingCount=projectPendingCount(item.key);
  const recent=meaningfulTime(item);
  const key=`data-project="${esc(item.key)}"`;
  const heading=recent?date(recent):'';
  const last=db.clientSessions?.projects?.[item.key];
  const resume=last&&last.resumeMode!=='unavailable';
  panel.innerHTML=`<div class="panelhead deskHead"><b>项目详情</b><div>${btn('handoff','接续卡','spark','textlink')}${tool('collapse','收起详情','close')}</div></div>
    <div class="panelbody deskBody"><div class="titleline"><h2>${highlight(item.title)}</h2>
      <button class="tool ${item.star?'gold':''}" aria-label="收藏项目" title="${item.star?'取消收藏':'收藏项目'}" data-do="projectStar">${icon('star',19,item.star)}</button></div>
    <div class="metaLine">${deskStage(progress.stage)}<span>${esc(primaryCategory(item))}</span>${heading?`<time title="最近更新 · ${date(recent,true)}">${heading}</time>`:''}</div>
    <div class="deskTabs" aria-label="项目详情视图">
      ${[['overview','概览'],['results','成果'+(results.length?' '+results.length:'')],['manage','管理']].map(([id,label])=>
        btn('deskTab',label+(id==='results'&&pendingCount?`<i title="${pendingCount} 项待验收"></i>`:''),'','',`data-tab="${id}" aria-pressed="${state.tab===id}"`)).join('')}
    </div>
    <div data-desk="overview">
      <div id="projectPreview"></div>
      <div class="deskProgress">
        <div>${btn('timeline','最近进展'+icon('right',13),'clock','deskLink',key)}${btn('addProgress','记一笔','plus','textlink',key)}</div>
        <p>${esc(projectDigest(item))}</p>
        ${progress.nextStep?`<p class="deskNext"><b>${progress.stage==='受阻'?'待解决':'下一步'}</b>${esc(progress.nextStep)}</p>`:''}
      </div>
      ${shelfOnly?holdingSection(item,true):''}
    </div>
    <div data-desk="results">
      ${resultInspector(item)}
      ${results.length?btn('allProjectFiles','查看项目全部文件','search','textlink deskFiles'):''}
      ${shelfOnly?'':holdingSection(item)}
    </div>
    <div data-desk="manage">
      ${labelInspector(item)}
      ${portfolioInspector(item)}
      <p class="projectSummary">${esc(item.summary)}</p>
      <section><details class="memberFolders" open>
        <summary>关联目录 <small>${details.length} 个位置 · ${format(item.count)} 个文件</small></summary>
        ${details.join('')}<div class="inline">${btn('group','编辑关联','link','textlink')}</div></details></section>
      <section><h4>AI 工作与启动目录</h4>
    <div class="cliLocation" title="选择启动目录，也可以复制或打开路径">${icon('folder',16)}
    ${rows.length>1?`<select id="launchPath" aria-label="CLI 启动位置">${rows.map(row=>`<option value="${esc(row.path)}" ${row===lead?'selected':''}>${esc(row.path)}</option>`).join('')}</select>`:`<span title="${esc(launchPath)}">${esc(launchPath)}</span>`}
    ${tool('copyLaunch','复制当前启动路径','copy')}${tool('openLaunch','打开启动目录','open')}</div>
      ${launchControls(item)}</section>
      ${snapshot?`<section>${btn('navigate','最近归档 · '+date(snapshot.created),'archive','textlink','data-page="history"')}</section>`:''}
    </div>
    </div><div class="panelbottom deskActions">
      ${resume?btn('continueAI',last.client==='claude'?'继续 Claude':'继续 Codex','play','primary',`title="${esc(last.cwd)}"`):btn('launch','Codex','terminal','primary','data-client="codex" title="在项目中启动 Codex"')}
      ${tool('openLaunch','打开项目目录','folder')}
      ${btn('quickArchive','归档','archive','secondary')}
      ${tool('archive','选择范围、位置和快照类型','gear')}</div>`;
  mountProjectDesk(state);
}

function backToProject(){
  if(!returnView)return;
  ({active,query,projectTab,aiOnly,shelfOnly,stageChoice,natureFilter,categoryFilter,mainCategory,seriesFilter,lifeFilter,sort}=returnView);
  const top=returnView.top;
  page='projects';returnView=null;$('#stage').classList.remove('expanded');
  render();$('#list').scrollTop=top;
  $('.projectRow.selected')?.focus({preventScroll:true});
}

async function projectAction(action,button){
  const {path,client,tab,index,mode}=button.dataset;
  const target=$('#launchPath')?.value||active;
  switch(action){
    case 'launch':notify('已启动 '+await request('launch',{client,path:target}));db.clientSessions=await request('clientSessions');render(true);break;
    case 'continueAI':{const item=labelProject();if(item&&!item.archived){notify('已启动 '+await request('launch',{path:item.lead.path,resume:true}));db.clientSessions=await request('clientSessions');render(true);}break;}
    case 'openLaunch':await request('open',{path:target});break;
    case 'copyLaunch':{
      const row=db.rows.find(item=>item.path===target);
      const location=row.isFile?target.split('/').slice(0,-1).join('/'):target;
      await request('copy',{text:[db.root,location].filter(Boolean).join('\\').replaceAll('/','\\')});
      notify('启动路径已复制');break;
    }
    case 'project':chooseProject(Number(index));break;
    case 'aiRecords':go('all');origin='ai';render();break;
    case 'tab':projectTab=tab;if(tab==='all')stageChoice='';active='';$('#stage').classList.remove('expanded');libraryRefresh();break;
    case 'resetProjectTab':go(shelfOnly?'shelf':aiOnly?'ai':'projects');break;
    case 'cardStar':case 'projectStar':await update('projectStar',{path:path||active});break;
    case 'projectView':layout.mode=mode;libraryRefresh();$('.projectRow.selected')?.scrollIntoView({block:'nearest'});break;
    case 'toggleRail':layout.folded=!layout.folded;remember();syncFrame();$('.projectRow.selected')?.scrollIntoView({block:'nearest'});break;
    case 'compact':layout.compact=!layout.compact;remember();render(true);break;
    case 'theme':await changeTheme(document.documentElement.dataset.theme==='dark'?'light':'dark');syncFrame();break;
    case 'clearQuery':$('#query').value='';$('#query').dispatchEvent(new Event('input',{bubbles:true}));$('#query').focus();break;
    case 'backProject':backToProject();break;
    case 'shortcuts':showShortcuts();break;
    case 'jump':
      if(page==='projects')returnView={active,query,projectTab,aiOnly,shelfOnly,stageChoice,natureFilter,categoryFilter,mainCategory,seriesFilter,lifeFilter,sort,top:$('#list').scrollTop};
      return false;
    case 'quickArchive':groupForm(true);await preflight();break;
    case 'peek':case 'allProjectFiles':case 'chooseFile':case 'previewPage':case 'scope':case 'moreFiles':case 'findProjectFile':case 'zoom':
      await readerAction(action,button);break;
    default:return false;
  }
  return true;
}
