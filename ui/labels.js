// All fields refer to the merged project, including archive-only projects.
let natureFilter='', categoryFilter='';
function resetClassification(){
  natureFilter=categoryFilter='';
}
function attachLabels(item){
  const labels=db.projectLabels?.[item.key];
  if(!labels)return;
  item.labels=labels;
  item.info+=' '+[labels.projectType+'项目',...labels.projectTags.map(tag=>'#'+tag)].join(' ').toLowerCase();
}
function classMatches(item){
  return (!natureFilter||item.labels?.projectType===natureFilter)&&
         (!categoryFilter||item.labels?.projectTags.includes(categoryFilter));
}
function labelCounts(groups){
  const counts=new Map();
  for(const group of groups){
    for(const tag of group.labels?.projectTags||[])counts.set(tag,(counts.get(tag)||0)+1);
  }
  return [...counts].sort((a,b)=>b[1]-a[1]||a[0].localeCompare(b[0],'zh-CN'));
}
function classificationBar(groups){
  if(!db.projectLabels)return '';
  const pool=groups.filter(item=>matchesProject(item,projectTab)&&stageMatches(item));
  const inTag=pool.filter(item=>!categoryFilter||item.labels?.projectTags.includes(categoryFilter));
  const inType=pool.filter(item=>!natureFilter||item.labels?.projectType===natureFilter);
  const counts=labelCounts(inType);
  if(categoryFilter&&!counts.some(([tag])=>tag===categoryFilter))counts.push([categoryFilter,0]);
  const types=['','正式','临时'].map(type=>{
    const n=type?inTag.filter(item=>item.labels?.projectType===type).length:inTag.length;
    return btn('filterNature',`${type?type+'项目':'不限'}<small>${n}</small>`,'','',`data-nature="${type}" aria-pressed="${natureFilter===type}"`);
  }).join('');
  const chips=counts.slice(0,4).map(([tag,n])=>btn('filterCategory',`<i>#</i>${esc(tag)}`,'','tagShortcut',
      `data-tag="${esc(tag)}" title="${esc(tag)} · ${n} 个项目" aria-pressed="${categoryFilter===tag}"`)).join('');
  return `<div class="classBar" aria-label="项目分类">
    <div class="natureSwitch" role="group" aria-label="按项目性质筛选" title="统计当前分组与标签，未计入关键词">${types}</div>
    <div class="tagShortcuts">${chips}</div>
    <label class="sort classSelect ${categoryFilter?'selected':''}"><span>#</span>
      <select id="categoryFilter" aria-label="按项目分类标签筛选"><option value="">全部分类</option>${counts.map(([tag,n])=>`<option value="${esc(tag)}" ${categoryFilter===tag?'selected':''}>${esc(tag)} · ${n}</option>`).join('')}</select>${icon('down',14)}</label>
    ${natureFilter||categoryFilter?tool('clearClassification','清除性质和分类筛选','close'):''}</div>`;
}
function typeClass(name){return name==='临时'?'transient':'permanent';}
function projectStamp(item){
  const info=item.labels;
  if(!info)return stageBadge(item.progress.stage);
  const subject=info.projectTags.find(t=>['物理','化学','生物'].includes(t));
  const tag=info.projectTags.find(t=>t===categoryFilter)||(info.projectTags[0]==='教学资料'&&subject?subject:info.projectTags[0]);
  const hint=esc(info.projectType+'项目 · '+info.projectTags.join(' / '));
  return `<span class="projectStamp" title="${hint}">
    <span class="stampLine"><span class="labelType ${typeClass(info.projectType)}">${info.projectType}</span><span class="leadTag">${esc(tag)}</span></span>
    ${stageBadge(item.progress.stage)}</span>`;
}
function labelInspector(item){
  if(!item.labels)return '';
  const {projectType:type,projectTags:tags,sources}=item.labels;
  const hint=sources.projectType+' · 点击转为'+(type==='正式'?'临时':'正式')+'项目';
  return `<div class="labelInspector" aria-label="项目性质与分类">
    ${btn('switchNature',esc(type)+'项目 <span>⇄</span>','','labelType '+typeClass(type),`title="${esc(hint)}" aria-label="${esc(hint)}"`)}
    ${tags.map(tag=>btn('filterCategory',esc(tag),'','labelTag',`data-tag="${esc(tag)}" title="按此标签筛选 · ${esc(sources.projectTags)}" aria-pressed="${categoryFilter===tag}"`)).join('')}
    ${tool('editClassification','编辑项目性质和标签','edit')}
  </div>`;
}
function labelProject(){
  const key=$('#inspector').dataset.key;
  return projectsShown.find(item=>item.key===key);
}
function openClassification(project){
  const {projectType:type,projectTags:tags,sources}=project.labels;
  const choices=[...new Set([...tags,...labelCounts(projectGroups()).map(([tag])=>tag)])];
  const edited=Object.values(sources).includes('手动设置');
  dialog('项目性质与分类',`<div class="form labelEditor" data-project="${esc(project.key)}">
    <b>${esc(project.title)}</b>
    <div class="labelChoices" role="group" aria-label="项目性质">${['正式','临时'].map((name,i)=>
      btn('pickNature',`<strong>${name}项目</strong><small>${i?'单次任务、短期试验或草稿':'长期维护或可复用的交付'}</small>`,'','',
        `data-nature="${name}" aria-pressed="${name===type}"`)).join('')}</div>
    <label>分类标签<input id="projectTagInput" value="${esc(tags.join('，'))}" maxlength="180" placeholder="输入或点选标签，用逗号分隔"></label>
    <div class="labelPalette">${choices.map(tag=>btn('pickTag',esc(tag),'','labelTag',`data-tag="${esc(tag)}" aria-pressed="${tags.includes(tag)}"`)).join('')}</div>
    <small>最多 6 个标签，每个最多 16 字。临时项目保留全部文件和归档功能。<br>性质来自${esc(sources.projectType)}，标签来自${esc(sources.projectTags)}。手动设置只保存在本机。</small>
    ${edited?btn('resetClassification','恢复自动分类','refresh','textlink'):''}</div>`,'保存','saveClassification',true);
}
function editedTags(){
  const unique=new Map();
  for(const raw of $('#projectTagInput').value.split(/[,，、;；\n]+/)){
    const tag=raw.trim().replace(/^#+/,'').trim().replace(/\s+/g,' ');
    if(tag&&!unique.has(tag.toLowerCase()))unique.set(tag.toLowerCase(),tag);
  }
  return [...unique.values()];
}
function refreshPalette(){
  const picked=editedTags().map(tag=>tag.toLowerCase());
  for(const button of document.querySelectorAll('.labelPalette button'))button.setAttribute('aria-pressed',picked.includes(button.dataset.tag.toLowerCase()));
}
function applyClassificationFilter(){
  $('#stage').classList.remove('expanded');seriesFilter="";libraryRefresh();
  $('.projectRow.selected')?.scrollIntoView({block:'nearest'});
}
async function setLabels(item,fields,message){
  await update('projectLabels',{project:item.key,key:item.labels.key,...fields},'',message);
  if(!projectsShown.some(group=>group.key===item.key))$('#stage').classList.remove('expanded');
}
async function classificationAction(action,button){
  const {tag,nature}=button.dataset;
  switch(action){
    case 'filterNature':natureFilter=nature;applyClassificationFilter();break;
    case 'filterCategory':categoryFilter=categoryFilter===tag?'':tag;applyClassificationFilter();break;
    case 'clearClassification':resetClassification();applyClassificationFilter();break;
    case 'switchNature':{
      const item=labelProject(),projectType=item.labels.projectType==='正式'?'临时':'正式';
      await setLabels(item,{projectType},'已转为'+projectType+'项目');break;
    }
    case 'editClassification':openClassification(labelProject());break;
    case 'pickNature':
      for(const b of document.querySelectorAll('.labelChoices button'))b.setAttribute('aria-pressed',b===button);
      break;
    case 'pickTag':{
      const tags=editedTags(),idx=tags.findIndex(name=>name.toLowerCase()===tag.toLowerCase());
      if(idx>=0)tags.splice(idx,1);
      else if(tags.length>=6){notify('最多选择 6 个标签',true);break;}
      else tags.push(tag);
      $('#projectTagInput').value=tags.join('，');refreshPalette();break;
    }
    case 'resetClassification':case 'saveClassification':{
      const item=labelProject();
      if(!item||item.key!==$('.labelEditor').dataset.project)throw new Error('项目已变化，请重新选择');
      if(action==='resetClassification'){
        await setLabels(item,{projectType:null,projectTags:null},'已恢复自动分类');break;
      }
      const fields={},type=$('.labelChoices [aria-pressed=true]').dataset.nature,tags=editedTags();
      if(type!==item.labels.projectType)fields.projectType=type;
      if(JSON.stringify(tags)!==JSON.stringify(item.labels.projectTags))fields.projectTags=tags;
      if(!Object.keys(fields).length){closeModal();break;}
      await setLabels(item,fields,'项目分类已更新');break;
    }
    default:return false;
  }
  return true;
}
