let desk = null;
let catalogTimer;
let catalogQueued=false;
let composingQuery=false;
let previewTimer;
let pollingPreview = false;

// Coalesce bursts from an editor's atomic save or a multi-file MCP registration.
function scheduleCatalogRefresh(){
  if(!db?.preferences.poll || catalogTimer)return;
  catalogTimer=setTimeout(()=>{
    catalogTimer=null;
    if(!db?.preferences.poll)return;
    catalogQueued=true;
    flushCatalogRefresh();
  },650);
}

function flushCatalogRefresh(){
  if(!catalogQueued||!db?.preferences.poll||locked()||syncing||composingQuery||$('#modal').open||document.hidden)return;
  catalogQueued=false;
  silentSync();
}

function resetProjectDesk(){
  clearTimeout(previewTimer);
  desk=null;
}

function projectDigest(item){
  const p=item.progress;
  const latest=p.events.find(e=>e.meaningful!==false&&(e.type==='ai'||e.type==='note')&&e.text);
  return displayProgress(latest?.text||p.summary||p.latest||item.summary);
}

function projectDeskState(item){
  const continuing=desk?.root===db.root&&desk.item.key===item.key;
  if(!continuing){
    resetProjectDesk();
    desk={root:db.root,item,tab:'overview',choice:'',stamp:'',file:null,files:[],serial:0};
  }
  desk.redraw=desk.item!==item;
  desk.item=item;
  const panel=$('#inspector');
  const same=continuing && panel.dataset.key===item.key && !!panel.querySelector('.deskBody');
  desk.openDetails=same?[...panel.querySelectorAll('details')].map(el=>el.open):null;
  desk.launch=same?$('#launchPath')?.value:null;
  desk.previous=same?$('#projectPreview'):null;
  return desk;
}

function deskStage(stage){
  const label=stage||'设置阶段';
  const values=stage?Object.keys(phaseTones):['',...Object.keys(phaseTones)];
  return `<label class="deskStage" title="更改阶段并写入项目进展">
    ${stageBadge(stage)||`<span class="phaseChip">${esc(label)}</span>`}${icon('down',12)}
    <select id="deskStage" aria-label="项目阶段">${values.map(value=>
      `<option value="${esc(value)}" ${value===stage?'selected':''}>${esc(value||label)}</option>`).join('')}</select></label>`;
}

function mountProjectDesk(state){
  if(state.openDetails){
    $('#inspector').querySelectorAll('details').forEach((el,i)=>{
      if(i<state.openDetails.length)el.open=state.openDetails[i];
    });
  }
  if(state.launch&&[...($('#launchPath')?.options||[])].some(option=>option.value===state.launch)){
    $('#launchPath').value=state.launch;
  }
  if(state.previous){
    $('#projectPreview').replaceWith(state.previous);
    state.previous=null;
  }
  if(!$('#projectPreview').children.length)paintDeskPreview(state);
  switchDeskTab(state.tab);
}

function switchDeskTab(tab){
  desk.tab=tab;
  for(const view of document.querySelectorAll('[data-desk]'))view.hidden=view.dataset.desk!==tab;
  for(const button of document.querySelectorAll('[data-do="deskTab"]')){
    button.setAttribute('aria-pressed',String(button.dataset.tab===tab));
  }
  if(tab==='overview')schedulePreview();
}

function schedulePreview(){
  clearTimeout(previewTimer);
  previewTimer=setTimeout(()=>refreshVisiblePreview(true),140);
}

function previewVisible(state){
  return state && desk===state && page==='projects' && state.root===db.root &&
    state.tab==='overview' && !$('#modal').open && !!$('#projectPreview')?.getClientRects().length;
}

function previewOptions(state){
  const titles=new Map(state.item.artifacts.map(a=>[a.path,a.title]));
  const options=state.files.map(file=>{
    const name=titles.get(file.path)||baseName(file.path);
    return `<option value="${esc(file.path)}" title="${esc(file.path)}" ${file.path===state.choice?'selected':''}>${esc(name)} · ${esc(file.path)}</option>`;
  });
  return `<option value="">自动 · 最新成果优先</option>`+options.join('');
}

function paintDeskPreview(state){
  const panel=$('#projectPreview');
  const file=state.file;
  const auto=db.preferences.poll;
  const label=state.error?'刷新失败':auto?'实时预览':'文件预览';
  const head=`<div class="deskPreviewHead"><span class="${auto&&!state.error?'watching':''}">${label}</span>
    ${btn('allProjectFiles','全部文件','search','textlink')}${tool('deskRefresh','刷新预览','refresh')}</div>`;
  const oldPage=panel.querySelector('.deskPage');
  const sameFile=oldPage&&panel.dataset.path===file?.path;
  const oldTop=sameFile?oldPage.scrollTop:0;
  const oldLeft=sameFile?oldPage.scrollLeft:0;
  const pickerFocused=document.activeElement?.id==='deskFile';
  panel.dataset.path=file?.path||'';
  if(!file){
    const message=state.error||(!state.ready?'正在读取项目文件…':'暂无可预览文件');
    panel.innerHTML=head+`<div class="deskEmpty">${icon('file',25)}<span>${esc(message)}</span></div>`;
    return;
  }
  const path=file.path, attrs=`data-path="${esc(path)}"`;
  const title=state.item.artifacts.find(a=>a.path===path)?.title||baseName(path);
  const rows=state.item.rows;
  const canOpen=openable(path)&&rows.some(row=>row.artifacts?.some(a=>a.path===path)||
    (row.kind==='out'&&(row.path===path||path.startsWith(row.path+'/'))));
  const result=db.results?.projects?.[state.item.key]?.find(r=>!r.primary.archived&&r.primary.path===path);
  const opening=canOpen?btn('openArtifact','打开原件','diagonal','textlink',attrs):'';
  const accept=result?.status==='pending'?btn('resultAccept','验收','check','textlink',resultAttrs(result)):'';
  panel.innerHTML=head+`<div class="deskPreview">
    <label class="deskPicker" title="${esc(path)}">${fileGlyph(path)}<span><b>${esc(title)}</b>
      <small>${state.choice?'已选文件':'自动跟随'} · ${size(file.size)} · ${date(file.modified)}</small></span>${icon('down',14)}
      <select id="deskFile" aria-label="切换预览文件">${previewOptions(state)}</select></label>
    <div class="deskPage pageContent" tabindex="0" aria-label="文件内容">${previewContent(file,true)}</div>
    <div class="deskFileActions">${btn('peek','放大','eye','textlink',attrs)}${opening}${accept}
      ${tool('openFile','打开文件所在位置','folder',attrs)}</div></div>`;
  panel.querySelector('.deskPage').scrollTo(oldLeft,oldTop);
  if(pickerFocused)$('#deskFile').focus({preventScroll:true});
}

async function refreshVisiblePreview(immediate=false){
  if(!db||document.hidden||(!immediate&&!db.preferences.poll))return;
  if(pollingPreview){if(immediate)schedulePreview();return;}
  if(locked()){
    if(immediate)schedulePreview();
    return;
  }
  if($('#modal').open){
    if($('#fileDetail')&&reader?.file&&db.preferences.poll)await refreshReader();
    return;
  }
  const state=desk;
  if(!previewVisible(state))return;
  const serial=state.serial;
  pollingPreview=true;
  try{
    const data=await request('projectPulse',{
      root:state.root,expectedProject:state.item.key,projectPath:state.item.lead.path,
      paths:state.item.rows.map(row=>row.path),path:state.choice,stamp:state.stamp
    });
    if(!previewVisible(state)||serial!==state.serial)return;
    const filesChanged=JSON.stringify(state.files)!==JSON.stringify(data.files);
    state.files=data.files;
    if(state.choice&&state.choice!==data.path)state.choice='';
    state.ready=true;
    state.stamp=data.stamp;
    if(!data.unchanged)state.file=data.preview;
    if(!data.unchanged||state.error||state.redraw||!$('#projectPreview').children.length){
      state.error='';
      state.redraw=false;
      paintDeskPreview(state);
    }else if(filesChanged&&$('#deskFile')){
      $('#deskFile').innerHTML=previewOptions(state);
    }
  }catch(error){
    if(!previewVisible(state)||serial!==state.serial)return;
    state.error=error.message;
    state.file=null;
    state.stamp='';
    paintDeskPreview(state);
  }finally{
    pollingPreview=false;
    if(desk!==state||serial!==state.serial)schedulePreview();
  }
}

async function projectDeskAction(action,button){
  if(action==='deskTab'){
    switchDeskTab(button.dataset.tab);
    return true;
  }
  if(action==='deskRefresh'){
    desk.stamp='';
    desk.serial++;
    schedulePreview();
    return true;
  }
  return false;
}

document.addEventListener('change',async event=>{
  const input=event.target;
  if(!desk||page!=='projects')return;
  if(input.id==='deskFile'){
    desk.choice=input.value;
    desk.serial++;
    desk.stamp='';
    schedulePreview();
  }
  if(input.id==='deskStage'){
    const item=desk.item, stage=input.value;
    if(!stage||stage===item.progress.stage)return;
    try{
      await update('saveProgress',{
        path:item.lead.path,text:'项目阶段改为'+stage,stage,
        expectedRoot:desk.root,expectedProject:item.key,expectedProjectId:item.lead.projectId||''
      },'',`已更新为${stage}`);
    }catch(error){
      input.value=item.progress.stage||'';
      notify(error.message,true);
    }
  }
});

document.addEventListener('compositionstart',event=>{
  if(event.target.id==='query')composingQuery=true;
});
document.addEventListener('compositionend',event=>{
  if(event.target.id==='query'){
    composingQuery=false;
    scheduleCatalogRefresh();
  }
});
document.addEventListener('visibilitychange',()=>{
  if(!document.hidden){
    scheduleCatalogRefresh();
    if(db?.preferences.poll)schedulePreview();
  }
});
window.addEventListener('resize',()=>{
  if(desk&&!desk.ready)schedulePreview();
});
