let reader=null;

function markdownPreview(source){
  const inline=value=>esc(value).replace(/`([^`\n]+)`/g,'<code>$1</code>').replace(/\*\*([^*\n]+)\*\*/g,'<b>$1</b>');
  let block=false;
  const sections=source.split(/\r?\n/).map(line=>{
    if(/^```/.test(line)){block=!block;return block?'<pre>':'</pre>';}
    if(block)return esc(line)+'\n';
    const title=line.match(/^(#{1,6})\s+(.+)$/);
    if(title)return `<h${Math.min(4,title[1].length+1)}>${inline(title[2])}</h${Math.min(4,title[1].length+1)}>`;
    if(/^\s*[-*]\s/.test(line))return `<div class="mdPoint">${inline(line.replace(/^\s*[-*]\s+/,''))}</div>`;
    if(line.startsWith('|'))return `<div class="mdTable">${inline(line)}</div>`;
    return line?`<p>${inline(line)}</p>`:'';
  });
  return `<article class="mdText">${sections.join('')}${block?'</pre>':''}</article>`;
}

function showShortcuts(){
  const entries=[['搜索项目与成果','Ctrl K'],['查找项目内所有文件','Ctrl F'],['查看项目进展','Ctrl J'],['补记项目进展','Ctrl Shift J'],['选择项目','↑ ↓ ← →'],['预览首个重点文件','空格'],['切换预览文件','↑ ↓'],['翻页或切换工作表','← →'],['返回原项目与筛选','Alt ←'],['重新扫描','F5'],['关闭预览或清除搜索','Esc']];
  dialog('快捷操作',`<div class="keyHelp">${entries.map(([label,key])=>`<div><span>${label}</span><kbd>${key}</kbd></div>`).join('')}</div>`,'完成','close');
}

function fileGlyph(path){
  const ext=baseName(path).split('.').pop().toLowerCase();
  const type={
    pdf:['PDF','coral'],docx:['W','skyBlue'],doc:['W','skyBlue'],xlsx:['X','iris'],xls:['X','iris'],
    pptx:['P','amber'],ppt:['P','amber'],zip:['ZIP','violet'],exe:['EXE','skyBlue'],
    '7z':['7Z','violet'],html:['HTM','amber'],md:['MD','skyBlue']
  }[ext];
  const image=/^(png|jpg|jpeg|gif|webp|bmp|tiff)$/.test(ext);
  const [text,palette]=Array.isArray(type)?type:['',image?'rose':'iris'];
  return `<span class="fileGlyph ${palette}">${text||icon(image?'asset':'file',15)}</span>`;
}

function displayResults(result){
  const saved=$('#readerList');
  if(!saved)return;
  reader.result=result;
  saved.innerHTML=result.items.map(item=>`<button data-do="chooseFile" data-path="${esc(item.path)}" title="${esc(item.path)}" class="${item.path===reader.path?'picked':''}">
    ${fileGlyph(item.path)}<span><b>${esc(baseName(item.path))}</b><small>${roles[item.kind]} · ${size(item.size)} · ${date(item.modified)}</small></span></button>`).join('')||
    '<div class="empty">没有匹配文件</div>';
  saved.scrollTop=0;
  $('#readerPages').innerHTML=`<small>${result.total?result.offset+1:0}–${result.offset+result.items.length} / ${format(result.total)}</small><div>
    ${tool('moreFiles','上一批','back',`data-offset="${result.offset-60}" ${!result.offset?'disabled':''}`)}
    ${tool('moreFiles','下一批','right',`data-offset="${result.offset+60}" ${result.offset+60>=result.total?'disabled':''}`)}</div>`;
  $('#readerList .picked')?.scrollIntoView({block:'nearest'});
}

async function loadResults(offset=0){
  const term=$('#fileSearch').value.trim();
  const scope=$('#fileScope').value;
  const top=$('#fileOrder').value==='top';
  const result=await request('projectFiles',{path:active,query:term,scope,offset,top});
  displayResults(result);
  if(!result.items.some(item=>item.path===reader.path)){
    reader.path='';
    reader.file=null;
    $('#fileDetail').innerHTML=`<div class="empty">${icon('eye',36)}<h3>选择左侧文件预览</h3><p>按 ↑ ↓ 浏览文件</p></div>`;
  }
}

function previewContent(file,mini=false){
  const {path}=file;
  if(file.kind==='text'){
    if(path.toLowerCase().endsWith('.md'))return markdownPreview(file.text);
    return `<pre>${esc(file.text)||'没有可提取的文本'}</pre>`;
  }
  if(file.kind==='image'){
    const action=mini?'peek':'zoom';
    return `<button data-do="${action}" class="imagePeek" data-path="${esc(path)}" title="${mini?'放大预览':'切换缩放'}"><img alt="本地预览" src="${file.image}"></button>`;
  }
  if(file.kind==='table')return `<table>${file.cells.map(row=>`<tr>${row.map(cell=>`<td>${esc(cell)}</td>`).join('')}</tr>`).join('')}</table>`;
  return `<div class="empty">${icon('file',30)}<p>${esc(file.label)}</p>${btn('openFile','打开所在位置','open','secondary',`data-path="${esc(path)}"`)}</div>`;
}

async function refreshReader(){
  if(pollingPreview||!reader?.file?.stamp)return;
  const currentReader=reader, last=reader.file;
  const detail=$('#fileDetail');
  const relevant=()=>reader===currentReader&&reader.file===last&&detail.isConnected;
  pollingPreview=true;
  try{
    const file=await request('refreshPreview',{root:db.root,projectPath:reader.projectPath,
      expectedProject:reader.project,path:last.path,page:last.page,stamp:last.stamp});
    if(!relevant()||file.unchanged)return;
    const content=detail.querySelector('.pageContent');
    const top=content?.scrollTop||0, left=content?.scrollLeft||0;
    const zoom=!!content?.querySelector('.zoom');
    drawFile(detail,file);
    if(zoom)detail.querySelector('.imagePeek')?.classList.add('zoom');
    detail.querySelector('.pageContent').scrollTo(left,top);
  }catch(error){
    if(relevant()){
      detail.innerHTML=`<div class="empty">${esc(error.message)}<p>等待文件恢复…</p></div>`;
      last.stamp='retry';
    }
  }finally{
    pollingPreview=false;
  }
}

function drawFile(detail,file){
  const {path,page:number}=file;
  reader.file=file;
  const info=`<div class="fileTitle">${fileGlyph(path)}<div><b title="${esc(baseName(path))}">${esc(baseName(path))}</b><small title="${esc(path)}">${esc(path)}</small></div>
    ${openable(path)&&live().some(row=>(row.kind==='out'&&(path===row.path||path.startsWith(row.path+'/')))||row.artifacts?.some(item=>item.path===path))?btn('openArtifact','打开原件','diagonal','secondary',`data-path="${esc(path)}"`):''}
    ${tool('copyFile','复制路径','copy',`data-path="${esc(path)}"`)}
    ${tool('openFile','打开所在位置','open',`data-path="${esc(path)}"`)}</div>`;
  const body=previewContent(file);
  detail.innerHTML=info+`<div class="pageContent">${body}</div><div class="pageStatus"><small>${file.kind==='other'?'':esc(file.label)+' · '}${size(file.size)} · ${date(file.modified,true)}</small>
    ${file.pages>1?`<div>${tool('previewPage','上一页','back',`data-page="${number-1}" ${number===0?'disabled':''}`)}
    <span>${file.page+1} / ${file.pages}</span>${tool('previewPage','下一页','right',`data-page="${number+1}" ${number+1>=file.pages?'disabled':''}`)}</div>`:''}</div>`;
}

async function showFile(path,number=0){
  const detail=$('#fileDetail');
  reader.path=path;
  reader.file=null;
  detail.innerHTML='<div class="empty">正在读取本地文件…</div>';
  for(const row of document.querySelectorAll('#readerList button'))row.classList.toggle('picked',row.dataset.path===path);
  $('#readerList .picked')?.scrollIntoView({block:'nearest'});
  try{
    const file=await request('peek',{path,page:number,projectPath:reader.projectPath,expectedProject:reader.project});
    drawFile(detail,file);
  }catch(error){
    detail.innerHTML=`<div class="empty">${esc(error.message)}<p>请重新扫描以更新文件列表。</p></div>`;
  }
}

async function openReader(path=''){
  const item=projectGroups().find(group=>group.rows.some(row=>row.path===active));
  if(!item)return;
  reader={path,result:null,file:null,projectPath:item.lead.path,project:item.key};
  const members=item.rows.map(row=>row.kind);
  const scope=Object.fromEntries(Object.entries(roles).filter(([kind])=>members.includes(kind)));
  dialog('项目文件',`<div class="readerPane"><div class="readerTools">
    <div class="inline"><input id="fileSearch" aria-label="搜索项目内全部文件" placeholder="查找文件或子路径" maxlength="250">${tool('findProjectFile','搜索 · Enter','search')}</div>
    <div class="inline"><select aria-label="目录类型" id="fileScope">${options({all:'全部位置',...scope},'all')}</select>
    <select aria-label="文件排序" id="fileOrder">${options({top:'成品优先',time:'最近修改'},'top')}</select></div></div>
    <div id="readerList"><div class="empty">读取文件索引…</div></div><div id="readerPages"></div></div><div id="fileDetail"><div class="empty">正在打开项目文件…</div></div>`);
  $('#modal').className='reader';
  $('#modal .dialoghead h2').textContent=item.title+' · 项目文件';
  if(!path)$('#fileSearch').focus();
  await loadResults();
  if(path)await showFile(path);
}

async function readerAction(action,button){
  const {path,page,offset}=button.dataset;
  if(action==='peek'||action==='allProjectFiles')await openReader(path);
  else if(action==='chooseFile')await showFile(path);
  else if(action==='moreFiles')await loadResults(Number(offset));
  else if(action==='findProjectFile')await loadResults();
  else if(action==='previewPage')await showFile(reader.path,Number(page));
  else if(action==='zoom')button.classList.toggle('zoom');
}

document.addEventListener('change',event=>{
  if(['fileScope','fileOrder'].includes(event.target.id)&&!locked())loadResults().catch(error=>notify(error.message,true));
});

function workspaceKeys(event){
  const done=()=>{event.preventDefault();return true;};
  const input=event.target.matches('input,textarea,select');
  if($('#modal').open){
    if(!$('#readerList'))return false;
    if(event.target.id==='fileSearch'&&event.key==='Enter'){$('[data-do="findProjectFile"]').click();return done();}
    if(event.target.matches('select'))return false;
    const move={ArrowUp:-1,ArrowDown:1}[event.key];
    if(move){
      const files=[...document.querySelectorAll('#readerList button')];
      const index=files.findIndex(row=>row.dataset.path===reader.path);
      const next=files[Math.min(files.length-1,Math.max(0,index+move))];
      if(next)next.click();
      return done();
    }
    if(!input&&['ArrowLeft','ArrowRight'].includes(event.key)){
      const symbol=event.key==='ArrowLeft'?'上一页':'下一页';
      $('#fileDetail button[title="'+symbol+'"]')?.click();
      return done();
    }
    return false;
  }
  if(event.key==='?'&&!input){showShortcuts();return done();}
  if(event.altKey&&event.key==='ArrowLeft'&&returnView){backToProject();return done();}
  if(event.key==='Escape'){
    if($('#stage').classList.contains('expanded')&&matchMedia('(max-width:1175px)').matches){
      $('#stage').classList.remove('expanded');return done();
    }
    if(query){$('#clearQuery').click();return done();}
    if(returnView){backToProject();return done();}
  }
  if(page!=='projects')return false;
  if(event.ctrlKey&&event.key.toLowerCase()==='j'&&current()){openTimeline(current().project,event.shiftKey);return done();}
  if(event.ctrlKey&&event.key.toLowerCase()==='f'&&current()){openReader().catch(error=>notify(error.message,true));return done();}
  if(!projectsShown.length||event.ctrlKey||event.altKey||event.metaKey||input&&event.target.id!=='query')return false;
  const fromSearch=event.target.id==='query';
  const selected=projectsShown.findIndex(item=>item.lead.path===active);
  if(fromSearch&&event.key==='Enter'){chooseProject(Math.max(0,selected),true,true);return done();}
  if(!fromSearch&&event.code==='Space'&&(event.target.matches('.projectRow')||event.target===document.body)){
    const group=projectsShown[selected];
    if(!group)return false;
    if(group.archived){chooseProject(selected,true,true);return done();}
    const file=desk?.item.key===group.key&&desk.file;
    openReader(file?.path||group.artifacts.find(entry=>entry.isFile)?.path||group.files[0]?.path).catch(error=>notify(error.message,true));
    return done();
  }
  if((fromSearch&&!['ArrowUp','ArrowDown'].includes(event.key))||!['ArrowLeft','ArrowRight','ArrowUp','ArrowDown'].includes(event.key))return false;
  if(!fromSearch&&!event.target.matches('.projectRow,.seriesButton,body'))return false;
  const buttons=[...document.querySelectorAll('#list .projectRow, #list .seriesButton')];
  const currentButton=event.target.closest('.projectRow,.seriesButton')||$('#list .chosen button');
  const index=buttons.indexOf(currentButton);
  const columns=fromSearch?1:getComputedStyle($('#list')).gridTemplateColumns.split(' ').length;
  const shift={ArrowLeft:-1,ArrowRight:1,ArrowUp:-columns,ArrowDown:columns}[event.key];
  const target=buttons[Math.min(buttons.length-1,Math.max(0,index+shift))];
  if(target?.matches('.projectRow'))chooseProject(Number(target.dataset.index),false,!fromSearch);
  else if(target&&!fromSearch)target.focus();
  return done();
}

document.addEventListener('pointerdown',event=>{
  if(event.target===$('#stage')&&$('#stage').classList.contains('expanded'))$('#stage').classList.remove('expanded');
});
