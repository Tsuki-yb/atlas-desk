// Project library: virtual groups retain the identity of each member.
let mainCategory='', seriesFilter='', lifeFilter='';
let managementExpanded=false;

function resetLibrary(){
  mainCategory=seriesFilter=lifeFilter='';
  quickPool=[];
}
function portfolioInfo(item){
  return db.portfolio?.projects?.[item.key]||{};
}
function primaryCategory(item){
  const id=portfolioInfo(item).category;
  return db.portfolio?.categories?.find(item=>item.id===id)?.title||id||item.labels?.projectTags?.[0]||'待归类';
}
function parentSeries(item){
  const info=portfolioInfo(item);
  return info.parentId?{key:info.parentId,title:info.parentTitle||info.parentId}:null;
}
function groupInfo(item){
  const info=portfolioInfo(item);
  const evidence=Array.isArray(info.evidence)?info.evidence:[];
  item.info+=' '+[primaryCategory(item),info.parentTitle,...evidence.map(x=>typeof x==='string'?x:x.detail||x.title||'')].join(' ').toLowerCase();
}
function meaningfulTime(item){
  if(item.archived)return Number(item.modified)||0;
  return Number(item.progress.lastMeaningful??item.progress.meaningfulUpdated??item.progress.updated)||0;
}
const lifecycleNames={active:'活跃',review:'待验收',done:'已完成',idle:'长期未更新',archived:'含归档'};
function lifecycleMatches(item,life=lifeFilter){
  const stage=item.progress.stage||'';
  if(life==='active')return !item.archived&&!['已完成','已暂停'].includes(stage)&&(stage==='进行中'||stage==='受阻'||isRecent(item));
  if(life==='review')return stage==='待验收'||(typeof projectPendingCount==='function'&&projectPendingCount(item.key)>0);
  if(life==='done')return stage==='已完成'||item.archived;
  if(life==='idle'){
    const stamp=meaningfulTime(item);
    return !item.archived&&!['已完成','已暂停'].includes(stage)&&stamp>0&&stamp<Date.now()/1000-30*86400;
  }
  if(life==='archived')return !!item.holdings?.length;
  return true;
}
function inLibraryGroup(item){
  return (!mainCategory||primaryCategory(item)===mainCategory)&&(!seriesFilter||parentSeries(item)?.key===seriesFilter);
}
function libraryMatches(item){
  return inLibraryGroup(item)&&lifecycleMatches(item);
}
// Use the same fields as the filter dialog, sidebar, saved views and back navigation.
const quickNames={all:'全部',week:'最近活跃',review:'待验收',blocked:'受阻',star:'收藏'};
let quickPool=[];
function currentQuick(){
  if(shelfOnly||aiOnly)return '';
  const keys=[];
  if(projectTab==='week'||projectTab==='star')keys.push(projectTab);
  if(lifeFilter==='review')keys.push('review');
  if(stageChoice==='受阻')keys.push('blocked');
  // Explicit combinations in the dialog keep their individual removable filters.
  return keys.length>1?'':keys[0]||'all';
}
function quickSelection(key){
  const choice={
    projectTab:['week','star'].includes(projectTab)?'all':projectTab,
    lifeFilter:lifeFilter==='review'?'':lifeFilter,
    stageChoice:stageChoice==='受阻'?'':stageChoice
  };
  if(key==='week'||key==='star')choice.projectTab=key;
  if(key==='review')choice.lifeFilter='review';
  if(key==='blocked')choice.stageChoice='受阻';
  return choice;
}
function searchWords(value){
  return value.trim().toLowerCase().replaceAll('\\','/').split(/\s+/).filter(Boolean);
}
function quickBar(groups,selected){
  if(shelfOnly||aiOnly){quickPool=[];return '';}
  const keys=Object.keys(quickNames);
  const choices=Object.fromEntries(keys.map(key=>[key,quickSelection(key)]));
  // Typing refreshes only the list. Keep the search text and eligible choices for this toolbar.
  quickPool=groups.filter(item=>classMatches(item)&&inLibraryGroup(item)).map(item=>({
    info:item.info,
    keys:keys.filter(key=>{
      const choice=choices[key];
      return matchesProject(item,choice.projectTab)&&lifecycleMatches(item,choice.lifeFilter)&&
        (!choice.stageChoice||(choice.stageChoice==='受阻'?item.progress.stage==='受阻':stageMatches(item)));
    })
  }));
  return `<div class="libQuick" role="group" aria-label="快捷筛选">${keys.map(key=>
    btn('quickFilter',quickNames[key]+'<small></small>','','',`data-quick="${key}" aria-pressed="${selected===key}"`)
  ).join('')}</div>`;
}
function updateQuickCounts(){
  const bar=$('.libQuick');
  if(!bar)return;
  const words=searchWords(query);
  const counts=Object.fromEntries(Object.keys(quickNames).map(key=>[key,0]));
  for(const item of quickPool){
    if(!words.every(word=>item.info.includes(word)))continue;
    for(const key of item.keys)counts[key]++;
  }
  for(const button of bar.children)button.querySelector('small').textContent=counts[button.dataset.quick];
  const clear=$('.libPath [data-do="clearLibrary"]');
  if(clear)clear.hidden=!(mainCategory||natureFilter||seriesFilter||categoryFilter||lifeFilter||stageChoice||projectTab!=='all'||query);
}
function viewSelection(){
  return {projectTab,aiOnly,shelfOnly,stageChoice,natureFilter,categoryFilter,mainCategory,seriesFilter,lifeFilter,sort,query,mode:layout.mode};
}
function restoreLibrary(saved){
  cleanLibraryFilters();
  if(!saved||typeof saved!=='object')return;
  shelfOnly=saved.shelfOnly===true;
  aiOnly=!shelfOnly&&saved.aiOnly===true;
  for(const [key,value] of Object.entries(saved)){
    if(typeof value!=='string')continue;
    switch(key){
      case 'projectTab':projectTab=value;break;
      case 'stageChoice':stageChoice=value;break;
      case 'natureFilter':natureFilter=['正式','临时'].includes(value)?value:'';break;
      case 'categoryFilter':categoryFilter=value;break;
      case 'mainCategory':mainCategory=value;break;
      case 'seriesFilter':seriesFilter=value;break;
      case 'lifeFilter':lifeFilter=Object.hasOwn(lifecycleNames,value)?value:'';break;
      case 'sort':if(Object.hasOwn(sorts,value))sort=value;break;
      case 'query':query=value;break;
      case 'mode':layout.mode=value==='gallery'?'gallery':'list';break;
    }
  }
}
function rememberLibrary(){
  if(page==='projects')layout.library=viewSelection();
  remember();
}
function libraryRefresh(scroll=false){
  render(scroll);
  rememberLibrary();
}
function cleanLibraryFilters(){
  projectTab='all';stageChoice='';resetClassification();resetLibrary();query='';
}
function categoryOptions(groups){
  const counts=new Map();
  for(const item of groups)counts.set(primaryCategory(item),(counts.get(primaryCategory(item))||0)+1);
  if(mainCategory&&!counts.has(mainCategory))counts.set(mainCategory,0);
  return Object.fromEntries([['','全部业务'],...[...counts].sort((a,b)=>b[1]-a[1]).map(([k,n])=>[k,k+' · '+n])]);
}
function libraryToolbar(groups){
  const parent=seriesFilter&&groups.find(g=>parentSeries(g)?.key===seriesFilter);
  if(!shelfOnly&&seriesFilter){
    if(!parent)seriesFilter='';
    else mainCategory=primaryCategory(parent);
  }
  const cats=categoryOptions(groups);
  const quick=currentQuick();
  const title=shelfOnly?'归档库':aiOnly?'AI 已登记':'项目总览';
  const tab=projectTab!=='all'&&quick!==projectTab;
  const life=lifeFilter&&quick!=='review';
  const stage=stageChoice&&quick!=='blocked';
  const advanced=[life,categoryFilter,stage,tab].filter(Boolean).length;
  const currentViews=(layout.savedViews||[]).filter(v=>v&&v.id&&v.name&&v.selection);
  const scope=shelfOnly?{all:'全部归档',sDrive:'外部归档',eDrive:'本地归档',linked:'含在用位置',star:'收藏'}:{all:'全部项目',week:'最近活跃',out:'有产物',code:'有工程',star:'收藏'};
  return `<div class="libraryHead">
    <div><h1>${title}</h1></div>
    <div class="libraryHeadActions">${db.warnings?.length?tool('warnings',db.warnings.length+' 条登记提醒','alert'):''}${tool('saveView','保存当前视图','star')}${tool('changes','索引变更','clock')}${tool('growth','空间趋势','trend')}</div></div>
    <div class="libToolbar">
      <div class="libControl left"><label class="sort"><select id="mainCategory" aria-label="主要业务分类">${options(cats,mainCategory)}</select>${icon('down',14)}</label>
        <div class="libSegment">${[['','全部'],['正式','正式'],['临时','临时']].map(([v,n])=>btn('filterNature',n,'','',`data-nature="${v}" aria-pressed="${natureFilter===v}"`)).join('')}</div></div>
      <div class="libControl right">
        ${btn('libraryFilters','筛选'+(advanced?' '+advanced:''),'filter',advanced?'tinted':'secondary')}
        <label class="sort libSort">${icon('sort',15)}<select id="sort" aria-label="项目排序">${options(sorts,sort)}</select>${icon('down',14)}</label>
        <div class="views">${['gallery','list'].map(mode=>tool('projectView',mode==='gallery'?'卡片视图':'紧凑列表',mode==='gallery'?'grid':'list',`data-mode="${mode}" aria-pressed="${layout.mode===mode}"`)).join('')}</div>
      </div>
    </div>
    <div class="libContext">
     ${quickBar(groups,quick)}
     <div class="libPath">${parent?`${btn('backSeries','全部系列','back','textlink')}<b title="${esc(parentSeries(parent).title)}">${esc(parentSeries(parent).title)}</b>`:''}
     ${tab?btn('clearTab',esc(scope[projectTab]||projectTab)+' ×','','miniFilter'):''}
     ${life?btn('clearLife',esc(lifecycleNames[lifeFilter])+' ×','','miniFilter'):''}
     ${categoryFilter?btn('filterCategory','#'+esc(categoryFilter)+' ×','','miniFilter',`data-tag="${esc(categoryFilter)}"`):''}
     ${stage?btn('clearStage',esc(stageChoice)+' ×','','miniFilter'):''}
     ${(!shelfOnly&&!aiOnly||mainCategory||natureFilter||seriesFilter||advanced||query)?btn('clearLibrary','清除筛选','','textlink'):''}
     </div>
     <small id="matches" aria-live="polite"></small>
     ${currentViews.length?`<label class="sort viewsSelect"><select id="savedView" aria-label="常用视图"><option value="">常用视图</option>${currentViews.map(v=>`<option value="${esc(v.id)}">${esc(v.name)}</option>`).join('')}</select>${icon('down',14)}</label>`:''}
    </div>`;
}
function filterLibrary(){
  const groups=scopedProjects();
  const tabs=shelfOnly?{all:'全部归档',sDrive:'外部归档',eDrive:'本地归档',linked:'含在用位置',star:'收藏'}:{all:'全部项目',week:'最近活跃',code:'有工程',out:'有产物',star:'收藏'};
  const tags=Object.fromEntries([['','全部标签'],...labelCounts(groups).map(([tag,n])=>[tag,tag+' · '+n])]);
  const stages={'':'全部阶段','进行中':'进行中','待验收':'待验收','已完成':'已完成','已暂停':'已暂停','受阻':'受阻',next:'有下一步'};
  dialog('筛选项目',`<div class="form libraryFilterForm">
    <label>业务分类<select id="lCategory">${options(categoryOptions(groups),mainCategory)}</select></label>
    <label>项目性质<select id="lNature">${options({'':'不限','正式':'正式项目','临时':'临时项目'},natureFilter)}</select></label>
    <label>生命周期<select id="lLife">${options({'':'不限',...lifecycleNames},lifeFilter)}</select></label>
    <label>项目阶段<select id="lStage">${options(stages,stageChoice)}</select></label>
    <label>辅助标签<select id="lTag">${options(tags,categoryFilter)}</select></label>
    <label>范围<select id="lScope">${options(tabs,projectTab)}</select></label>
    ${btn('clearLibrary','清除筛选','','textlink')}</div>`,'应用','applyLibraryFilters',true);
}
function seriesCard(key,title,items,selected){
  const count=items.length;
  const chosen=items.includes(selected);
  const preview=chosen?[selected,items.find(x=>x!==selected)]:items.slice(0,2);
  const detail=preview.map(x=>x.title).join('、');
  return `<article class="seriesCard ${chosen?'chosen':''}">
    <button data-do="browseSeries" data-series="${esc(key)}" data-category="${esc(primaryCategory(items[0]))}" title="${esc(title)}" class="seriesButton">
      <span class="seriesSymbol">${icon('layers',22)}</span><div class="seriesCaption"><strong>${highlight(title)}</strong><small>${count} 个子项目</small><span title="${esc(detail)}">${esc(detail)}</span></div>${icon('right',15)}
    </button></article>`;
}
function libraryCards(results,selected){
  updateQuickCounts();
  const flat=query||seriesFilter||!db.portfolio||(!shelfOnly&&(
    projectTab==='week'||projectTab==='star'||lifeFilter==='review'||stageChoice==='受阻'
  ));
  if(flat)return results.map((item,index)=>card(item,index,item===selected)).join('');
  // The first matching project establishes each group's place in the selected sort order.
  const categories=new Map();
  results.forEach((item,index)=>{
    const category=primaryCategory(item);
    if(!categories.has(category))categories.set(category,{count:0,groups:new Map()});
    const group=categories.get(category);
    group.count++;
    const parent=parentSeries(item);
    const key=parent?.key||item;
    if(!group.groups.has(key))group.groups.set(key,{parent,index,items:[]});
    group.groups.get(key).items.push(item);
  });
  let html='';
  for(const [category,group] of categories){
    if(!mainCategory)html+=`<div class="categoryHead"><button data-do="chooseBusiness" data-category="${esc(category)}"><b>${esc(category)}</b><small>${group.count} 项</small>${icon('right',12)}</button></div>`;
    for(const {parent,index,items} of group.groups.values()){
      html+=items.length>1?seriesCard(parent.key,parent.title,items,selected):card(items[0],index,items[0]===selected);
    }
  }
  return html;
}
function portfolioInspector(item){
  const info=portfolioInfo(item);
  if(!db.portfolio)return '';
  const parent=parentSeries(item);
  let prefix=esc(primaryCategory(item));
  if(parent)prefix+=' / '+esc(parent.title);
  const evidence=Array.isArray(info.evidence)?info.evidence:[];
  const relations=Array.isArray(info.relations)?info.relations:[];
  return `<section class="portfolioPanel">
    <div class="portfolioLine"><span>${icon('layers',14)} ${prefix}</span>${tool('editPortfolio','修改业务归类或父项目','edit')}</div>
    <details><summary>项目关联与来源 <small>${relations.length?relations.length+' 项':esc(info.source||'')}</small></summary>
     ${parent?btn('browseSeries',esc(parent.title),'layers','textlink',`data-series="${esc(parent.key)}" data-category="${esc(primaryCategory(item))}"`):''}
     ${relations.map(r=>`<div class="relationRow">${r.title||r.project||r.name?btn('visitRelated',esc(r.title||r.project||r.name),'link','textlink',`data-project="${esc(r.title||r.project||r.name)}"`):esc(r.title||r.label||'关联')}<small>${esc(r.evidence?.[0]?.detail||r.type||r.reason||r.kind||'')}</small></div>`).join('')}
     ${evidence.map(e=>`<p class="sourceLine">${esc(typeof e==='string'?e:e.detail||e.title||e.reason||e.path||'')}</p>`).join('')||'<small>依据项目登记、目录与归档记录归类。</small>'}
    </details></section>`;
}
function editPortfolio(item){
  const info=portfolioInfo(item);
  const categories=db.portfolio?.categories||[];
  const parents=db.portfolio?.parents||[];
  const catOptions=Object.fromEntries(categories.map(c=>[c.id,c.title]));
  const parentOptions=id=>Object.fromEntries([['','独立项目'],...parents.filter(p=>p.category===id&&p.id!==info.key).map(p=>[p.id,p.title])]);
  dialog('业务归类与关联',`<div class="form">
    <b>${esc(item.title)}</b>
    <label>主分类<select id="editBusiness">${options(catOptions,info.category)}</select></label>
    <label>所属系列或父项目<select id="editSeries">${options(parentOptions(info.category),info.parentId||'')}</select></label>
    <small>设置应用于项目的全部在用和归档位置。</small>
    ${btn('resetPortfolio','恢复自动归类','refresh','textlink')}</div>`,'保存','savePortfolio',true);
  $('#editBusiness').onchange=()=>{$('#editSeries').innerHTML=options(parentOptions($('#editBusiness').value),'');};
}
function showSavedViews(){
  const views=layout.savedViews||[];
  dialog('常用视图',`<div class="form">
   <label>保存当前筛选为<input id="newViewName" maxlength="32" placeholder="例如：物理正式项目"></label>
   ${views.map(view=>`<div class="destination"><b>${esc(view.name)}</b>${tool('removeSavedView','移除此常用视图','close',`data-id="${esc(view.id)}"`)}</div>`).join('')}
   </div>`,'保存','confirmSavedView');
}
function showLibrary(selection,item){
  // Set the destination before rendering so a collapsed group never substitutes for the target.
  page='projects';returnView=null;origin=phase=area='';sort=layout.order;
  restoreLibrary(selection);
  active=item?.lead.path||lastProjectPath();
  if(item)layout.last=item.key;
  $('#stage').classList.remove('expanded');
  libraryRefresh();
}
function applySavedView(id){
  const view=(layout.savedViews||[]).find(x=>x.id===id);
  if(!view)return;
  showLibrary(view.selection);
  $('#list .chosen')?.scrollIntoView({block:'nearest'});
}
function showCommand(){
  dialog('项目与成果搜索',`<div class="commandPane"><div class="commandInput">${icon('search')}<input id="commandQuery" aria-label="搜索项目或成果" placeholder="项目名称、文件、关键词" autocomplete="off"></div><div id="commandResults"></div></div>`);
  $('.commandPane').addEventListener('keydown',event=>{
    if(event.isComposing||event.keyCode===229)return;
    // Let a focused result handle Enter itself, before the global first-hit shortcut.
    if(event.key==='Enter'&&event.target.matches('button'))event.stopPropagation();
    if(!['ArrowDown','ArrowUp'].includes(event.key))return;
    const rows=Array.from(document.querySelectorAll('#commandResults .commandHit'));
    const index=rows.indexOf(event.target);
    const target=event.key==='ArrowDown'?rows[index+1]:rows[index-1]||$('#commandQuery');
    if(target){event.preventDefault();target.focus();}
  });
  commandResults();$('#commandQuery').focus();
}
function commandResults(){
  const input=$('#commandQuery'), list=$('#commandResults');
  if(!input||!list)return;
  const words=searchWords(input.value);
  const matches=text=>{
    const normalized=text.toLowerCase().replaceAll('\\','/');
    return words.every(w=>normalized.includes(w));
  };
  const groups=projectGroups();
  const term=input.value.trim().toLowerCase();
  const exact=item=>item.key.toLowerCase()===term||item.title.toLowerCase()===term;
  const projects=groups.filter(item=>matches(item.info)).sort((a,b)=>Number(exact(b))-Number(exact(a))||meaningfulTime(b)-meaningfulTime(a));
  const result=[];
  for(const item of projects.slice(0,16)){
    const path=[primaryCategory(item),parentSeries(item)?.title].filter(Boolean).join(' / ');
    result.push(`<div class="commandRow"><button data-do="commandProject" data-project="${esc(item.key)}" class="commandHit"><span class="seriesSymbol">${icon('folder',16)}</span><span><b>${esc(item.title)}</b><small>${esc(path)}</small></span>${icon('right',12)}</button>
      ${!item.archived?tool('commandContinue','继续项目','terminal',`data-project="${esc(item.key)}"`):''}</div>`);
  }
  if(words.length){
    let n=0;
    for(const item of groups){
      const entries=[...item.artifacts.map(x=>({...x,base:''})),...(item.holdings||[]).flatMap(r=>r.artifacts.map(x=>({...x,base:r.base})))];
      for(const a of entries){
        if(n>=18)break;
        if(!matches([a.title,a.path,a.display,item.title].join(' ')))continue;
        const key=a.base?a.key:a.path;
        const action=a.base?'commandShelf':'commandArtifact';
        result.push(`<button class="commandHit" data-do="${action}" data-project="${esc(item.key)}" data-path="${esc(key)}" data-folder="${!a.canOpen}">${fileGlyph(a.path)}<span><b>${esc(a.title)}</b><small>${esc(item.title)} · ${a.base?shelfBase(a.base):'产物'}</small></span>${icon('diagonal',14)}</button>`);
        n++;
      }
      if(n>=18)break;
    }
  }
  list.innerHTML=result.join('')||'<div class="empty">没有匹配的项目或成果</div>';
  list.scrollTop=0;
}
function openProjectByName(name){
  const groups=projectGroups();
  const item=groups.find(x=>x.key===name);
  if(!item){notify('未找到此项目，请重新扫描。',true);return;}
  const parent=parentSeries(item);
  const grouped=parent&&groups.some(x=>x!==item&&parentSeries(x)?.key===parent.key);
  showLibrary(grouped?{mainCategory:primaryCategory(item),seriesFilter:parent.key}:{},item);
  const index=projectsShown.findIndex(x=>x.key===item.key);
  if(index<0)return;
  chooseProject(index,true,true);
  return projectsShown[index];
}
async function libraryAction(action,button){
  const data=button.dataset;
  switch(action){
    case 'toggleManagement':managementExpanded=!managementExpanded;nav();layout.managementExpanded=managementExpanded;remember();break;
    case 'libraryFilters':filterLibrary();break;
    case 'filterNature':case 'filterCategory':
      if(!seriesFilter||shelfOnly||aiOnly)return false;
      if(action==='filterNature')natureFilter=data.nature;
      else categoryFilter=categoryFilter===data.tag?'':data.tag;
      $('#stage').classList.remove('expanded');libraryRefresh();break;
    case 'quickFilter':{
      if(shelfOnly||aiOnly||!Object.hasOwn(quickNames,data.quick))break;
      const key=currentQuick()===data.quick?'all':data.quick;
      ({projectTab,lifeFilter,stageChoice}=quickSelection(key));
      $('#stage').classList.remove('expanded');
      libraryRefresh();
      $(`.libQuick [data-quick="${data.quick}"]`)?.focus({preventScroll:true});
      break;
    }
    case 'applyLibraryFilters':{
      if(shelfOnly||mainCategory!==$('#lCategory').value)seriesFilter='';
      mainCategory=$('#lCategory').value;natureFilter=$('#lNature').value;lifeFilter=$('#lLife').value;
      stageChoice=$('#lStage').value;categoryFilter=$('#lTag').value;projectTab=$('#lScope').value;
      closeModal();libraryRefresh();break;
    }
    case 'clearLibrary':cleanLibraryFilters();closeModal();libraryRefresh();break;
    case 'clearTab':projectTab='all';libraryRefresh();break;
    case 'clearLife':lifeFilter='';libraryRefresh();break;
    case 'clearStage':stageChoice='';libraryRefresh();break;
    case 'chooseBusiness':mainCategory=data.category;seriesFilter='';libraryRefresh();break;
    case 'browseSeries':
      mainCategory=data.category||'';seriesFilter=data.series;libraryRefresh();
      $('.projectRow.selected')?.scrollIntoView({block:'nearest'});break;
    case 'backSeries':
      seriesFilter='';libraryRefresh();
      $('#list .chosen')?.scrollIntoView({block:'nearest'});break;
    case 'tempLibrary':showLibrary({natureFilter:'临时'});break;
    case 'favoriteLibrary':showLibrary({projectTab:'star'});break;
    case 'editPortfolio':{const item=labelProject();if(item)editPortfolio(item);break;}
    case 'savePortfolio':case 'resetPortfolio':{
      const item=labelProject();if(!item)return true;
      const category=action==='resetPortfolio'?null:$('#editBusiness').value;
      const parentId=action==='resetPortfolio'?null:$('#editSeries').value;
      await update('projectPortfolio',{project:item.key,key:portfolioInfo(item).key,category,parentId,reset:action==='resetPortfolio'},'保存项目归类…','已更新项目归类');break;}
    case 'visitProject':case 'visitRelated':case 'commandProject':
      closeModal();openProjectByName(data.project);break;
    case 'saveView':showSavedViews();break;
    case 'confirmSavedView':{
      const name=$('#newViewName').value.trim();if(!name){notify('请输入视图名称',true);break;}
      const views=layout.savedViews||[];
      if(views.length>=12&&!views.some(x=>x.name===name)){notify('最多保存 12 个视图',true);break;}
      layout.savedViews=[...views.filter(x=>x.name!==name),{id:String(Date.now()),name,selection:viewSelection()}];
      rememberLibrary();closeModal();render(true);break;}
    case 'removeSavedView':layout.savedViews=(layout.savedViews||[]).filter(x=>x.id!==data.id);remember();showSavedViews();break;
    case 'command':showCommand();break;
    case 'commandContinue':{
      closeModal();const p=openProjectByName(data.project);
      if(p&&!p.archived)await request('launch',{client:db.clientSessions?.projects?.[p.key]?.client||'codex',path:p.lead.path,resume:!!db.clientSessions?.projects?.[p.key]});
      break;}
    case 'commandArtifact':{
      closeModal();const p=openProjectByName(data.project);
      const target=p?.artifacts.find(a=>a.path===data.path);
      if(!target)break;
      if(target.isFile)await readerAction('peek',{dataset:{path:data.path}});
      else await request('openArtifact',{path:data.path});break;}
    case 'commandShelf':closeModal();await request('openShelf',{key:data.path,folder:data.folder==='true'});break;
    default:return false;
  }
  return true;
}
