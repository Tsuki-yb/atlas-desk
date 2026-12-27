let workspaceTarget='.';
let launchAreas=[];
const fullLocation=key=>key==='.'?db.root:db.root+'\\'+key.replaceAll('/','\\');

function displayTarget(){
  const button=$('#cliPlace');
  button.title='选择 CLI 启动位置 · '+fullLocation(workspaceTarget);
  button.querySelector('span').textContent=workspaceTarget==='.'?'根目录':baseName(workspaceTarget);
  for(const action of document.querySelectorAll('[data-do="launchGlobal"]')){
    action.title='在 '+fullLocation(workspaceTarget)+' 启动 '+action.textContent.trim();
  }
}

async function launchPicker(parent){
  const children=await request('locations',{path:parent});
  const area=parent==='.'?'':parent.split('/')[0];
  if(parent==='.')launchAreas=children.map(row=>row.path);
  const label={work:'工作目录',projects:'工程目录',project:'工程目录'};
  const crumb=parent==='.'?[]:parent.split('/');
  const trail=crumb.map((name,index)=>`${icon('right',14)}${btn('pickInside',esc(name),'','textlink',`data-path="${esc(crumb.slice(0,index+1).join('/'))}"`)}`).join('');
  const rows=children.map(entry=>{
    const key=esc(entry.path), name=baseName(entry.path);
    const title=label[entry.path]||entry.title||name;
    return `<div class="placeRow" data-find="${esc((entry.path+' '+title).toLowerCase())}">
      <button data-do="setPlace" data-path="${key}" title="选择 ${esc(fullLocation(entry.path))}">
        ${icon(entry.path===workspaceTarget?'check':'folder')}<span><b>${esc(title)}</b><small>${key}</small></span>
      </button>${btn('pickInside','进入','right','textlink',`data-path="${key}" title="浏览此目录的下一级"`)}</div>`;
  }).join('');
  dialog('选择 CLI 启动位置',`<div class="launchPicker">
    <div class="placeTabs">${btn('setPlace','工作区根目录','cube','secondary','data-path="."')}
      ${launchAreas.map(key=>btn('pickInside',key,'',key===area?'tinted':'secondary',`data-path="${key}"`)).join('')}</div>
    <div class="placeTrail">${btn('pickInside',esc(baseName(db.root.replaceAll('\\','/'))),'','textlink','data-path="."')}${trail}</div>
    ${parent!=='.'?btn('setPlace','使用当前目录','check','secondary',`data-path="${esc(parent)}"`):''}
    <input id="placeFilter" placeholder="筛选这一层的名称或路径" autocomplete="off">
    <div class="placeRows">${rows}<div class="noPlace" ${children.length?'hidden':''}>没有匹配的子目录</div></div>
    <small>点击名称选定启动位置，点“进入”浏览更深的子目录。此选择只影响顶栏的两个启动按钮。</small>
  </div>`,'','',true);
  $('#placeFilter').focus();
  $('#placeFilter').oninput=event=>{
    const words=event.target.value.trim().toLowerCase().replaceAll('\\','/').split(/\s+/);
    for(const row of document.querySelectorAll('.placeRow'))row.hidden=!words.every(word=>row.dataset.find.includes(word));
    $('.noPlace').hidden=!!$('.placeRow:not([hidden])');
  };
  $('#placeFilter').onkeydown=event=>{
    if(!event.isComposing&&event.key==='Enter')$('.placeRow:not([hidden]) button')?.click();
  };
}

function openable(path){
  return db.openTypes?.includes(baseName(path).split('.').pop().toLowerCase());
}

function projectArtifacts(rows,files){
  const ordered=[...rows].sort((a,b)=>Number(b.kind==='out')-Number(a.kind==='out'));
  const outputs=new Map();
  for(const row of ordered){
    for(const entry of row.artifacts||[]){
      if(!outputs.has(entry.path))outputs.set(entry.path,{...entry,declared:true});
    }
  }
  for(const row of ordered){
    if(row.kind!=='out')continue;
    if(row.final?.name&&!outputs.has(row.final.name)){
      const path=row.final.name;
      outputs.set(path,{path,title:baseName(path),isFile:true,canOpen:openable(path),final:true});
    }
  }
  if(!outputs.size){
    for(const file of files.filter(file=>file.row.kind==='out').slice(0,4)){
      outputs.set(file.path,{path:file.path,title:baseName(file.path),isFile:true,canOpen:openable(file.path)});
    }
    if(!outputs.size)for(const row of rows.filter(row=>row.kind==='out')){
      outputs.set(row.path,{path:row.path,title:row.title,isFile:row.isFile,canOpen:!row.isFile||openable(row.path)});
    }
  }
  return [...outputs.values()];
}

function artifactLine(entry){
  const {path,title,isFile,canOpen}=entry;
  const data=`data-path="${esc(path)}"`;
  const action=isFile?'peek':'openArtifact';
  return `<div class="deliveryLine">
    <button data-do="${action}" ${data} title="${isFile?'预览':'打开文件夹'} · ${esc(path)}">
      ${isFile?fileGlyph(path):icon('folder',20)}
      <span><b>${highlight(title)}</b><small>${esc(title===baseName(path)?path:baseName(path))}</small></span>
    </button>
    ${isFile&&canOpen?btn('openArtifact','打开','','textlink',data+` title="使用系统默认应用打开 ${esc(path)}"`):''}
    ${tool('openFile',isFile?'打开产物所在文件夹':'打开产物目录','open',data)}
  </div>`;
}

function acceptancePanel(item){
  const entries=item.artifacts;
  if(!entries.length)return `<section><div class="titleline"><h4>项目文件</h4>${btn('allProjectFiles','全部文件','right','textlink')}</div>
    ${item.files.slice(0,3).map(file=>`<button class="projectFile" data-do="peek" data-path="${esc(file.path)}" title="预览 · ${esc(file.path)}">${fileGlyph(file.path)}<span>${highlight(baseName(file.path))}</span><small>${file.size===null?'':size(file.size)}</small></button>`).join('')||'<small>暂无可展示的重点文件</small>'}</section>`;
  const first=entries[0],primary=first.canOpen?first:null;
  const folder=first.isFile?first.path.split('/').slice(0,-1).join('/'):first.path;
  const badge=entries.some(entry=>entry.declared)?'AI 登记':entries.some(entry=>entry.final)?'已定稿':'自动发现';
  const sameFolder=primary&&!primary.isFile&&primary.path===folder;
  return `<section class="acceptance"><div class="titleline"><h4>产物验收 <small>${badge}</small></h4>${btn('allProjectFiles','全部文件','right','textlink')}</div>
    <div class="acceptButtons">
      ${primary&&!sameFolder?btn('openArtifact',primary.isFile?'打开产物':'打开产物目录','diagonal','tinted',`data-path="${esc(primary.path)}" title="打开 ${esc(primary.path)}"`):''}
      ${btn('openFile','产物文件夹','folder','secondary',`data-path="${esc(first.path)}" title="打开 ${esc(folder)}"`)}
    </div>
    ${entries.slice(0,3).map(artifactLine).join('')}
    ${entries.length>3?`<details><summary>更多验收项 · ${entries.length-3}</summary>${entries.slice(3).map(artifactLine).join('')}</details>`:''}
  </section>`;
}

async function workspaceAction(action,button){
  const {path,engine}=button.dataset;
  switch(action){
    case 'launchGlobal':{
      const label=await request('launch',{client:engine,path:workspaceTarget,scope:'workspace'});
      notify('已启动 '+label);break;
    }
    case 'cliPlace':await launchPicker('.');break;
    case 'pickInside':await launchPicker(path);break;
    case 'setPlace':workspaceTarget=path;displayTarget();closeModal();break;
    case 'openArtifact':await request('openArtifact',{path});break;
    default:return false;
  }
  return true;
}
