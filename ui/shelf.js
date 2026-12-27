const shelfBase=base=>base==='S'?'外部归档':'本地归档';
// Archived locations are references. Never pass these through the workspace path API.
let shelfOnly=false;
const itemHolds=(item,base)=>!!item.holdings?.some(entry=>entry.base===base);
function lastProjectPath(){
  return live().find(row=>row.project===layout.last)?.path||(db.shelf||[]).find(ref=>ref.project===layout.last)?.key||'';
}
function mergeHoldings(items){
  if(!db.shelf?.length)return;
  const byName=new Map(items.map(item=>[item.key,item])), identities=new Map();
  for(const item of items)for(const row of item.rows){
    if(row.projectId)identities.set(row.projectId,item);
  }
  for(const ref of db.shelf){
    let group=identities.get(ref.projectId)||byName.get(ref.project);
    if(!group){
      const key=ref.project;
      group={key,title:key,lead:{path:ref.key,kind:'asset'},archived:true,rows:[],files:[],artifacts:[],
        kinds:[],count:0,size:0,output:false,modified:0,summary:ref.summary||ref.title,
        star:db.projectStars.includes(key),progress:{events:[],stage:'',updated:0,latest:'',nextStep:''},
        info:(key+' 已归档 归档项目').toLowerCase()};
      items.push(group);
      byName.set(key,group);
    }
    if(ref.projectId)identities.set(ref.projectId,group);
    (group.holdings??=[]).push(ref);
    if(group.archived)group.modified=Math.max(group.modified,Number(ref.modified)||0);
    group.output=group.output||ref.artifacts.length>0;
    group.info+=' '+[shelfBase(ref.base),ref.title,ref.summary,ref.display,ref.project,ref.projectId,...ref.artifacts.flatMap(a=>[a.title,a.display])].join(' ').toLowerCase().replaceAll('\\','/');
  }
}
function shelfStatistics(groups){
  return [['all','归档项目',groups.length],['sDrive','外部归档',groups.filter(item=>itemHolds(item,'S')).length],
    ['eDrive','本地归档',groups.filter(item=>itemHolds(item,'E')).length],['linked','有在用目录',groups.filter(item=>!item.archived).length]];
}
function holdingBadge(item){
  if(!item.holdings?.length)return '';
  const title=[...new Set(item.holdings.map(entry=>shelfBase(entry.base)))].sort().join(' / ');
  return `<span class="badge holdingBadge" title="${esc(title)}">${item.archived?esc(title):'有归档'}</span>`;
}
function shelfAttrs(entry){
  return `data-path="${esc(entry.key)}" title="${esc(entry.display)}"`;
}
function holdingSection(item,expand=false){
  const refs=item.holdings||[];
  if(!refs.length)return '';
  const list=refs.map(entry=>{
    const links=entry.artifacts.map(file=>{
      const attrs=shelfAttrs(file);
      const name=`<span><b>${highlight(file.title)}</b><small>${esc(baseName(file.path))}</small></span>`;
      return `<div class="holdingFile">
        ${btn(file.canOpen?'openHeldFile':'openHolding',name,file.canOpen?'diagonal':'folder','shelfAsset',attrs)}
        ${tool('openHolding','打开所在目录','open',`data-path="${esc(file.key)}"`)}
      </div>`;
    }).join('');
    return `<article class="holdingRecord">
      <div class="holdingTop">
        ${btn('openHolding',`<span><b>${highlight(entry.title)}</b><small>${esc(entry.display)}</small></span>`,'folder','shelfLocation',shelfAttrs(entry))}
        ${tool('copyShelf','复制归档路径','copy',`data-path="${esc(entry.key)}"`)}
      </div>
      ${entry.summary&&entry.summary!==item.summary?`<p>${esc(entry.summary)}</p>`:''}
      ${links}
    </article>`;
  }).join('');
  return `<section class="holdingGroup"><details ${expand?'open':''}>
    <summary>归档位置 <small>${refs.length} 处 · 只读</small></summary>${list}
  </details></section>`;
}
function archiveInspector(panel,item){
  const first=item.holdings[0];
  const total=new Set(item.holdings.flatMap(entry=>entry.artifacts.map(file=>file.key))).size;
  const drives=[...new Set(item.holdings.map(entry=>shelfBase(entry.base)))].join(' / ');
  panel.dataset.key=item.key;
  panel.innerHTML=`<div class="panelhead"><b>归档项目</b>${tool('collapse','收起详情','close')}</div>
    <div class="panelbody"><div class="titleline"><h2>${highlight(item.title)}</h2>
      <button class="tool ${item.star?'gold':''}" aria-label="收藏项目" title="收藏项目" data-do="projectStar">${icon('star',19,item.star)}</button></div>
      <div class="metaLine"><span class="badge holdingBadge">已归档</span>${esc(drives)} · ${item.holdings.length} 个位置 · ${total} 个产物入口</div>
      ${labelInspector(item)}
      ${portfolioInspector(item)}
      <p class="projectSummary">${esc(item.summary)}</p>
      <small class="shelfNotice">只读索引保留原盘路径。文件夹按钮打开所在位置，箭头打开原件。</small>
      ${typeof resultInspector==='function'?resultInspector(item):''}
      ${holdingSection(item,false)}
    </div>
    <div class="panelbottom">${btn('openHolding','打开归档位置','folder','dark',shelfAttrs(first))}
      ${tool('copyShelf','复制归档路径','copy',`data-path="${esc(first.key)}"`)}
    </div>`;
}
async function shelfAction(action,button){
  if(!['openHolding','openHeldFile','copyShelf'].includes(action))return false;
  const key=button.dataset.path;
  if(action==='copyShelf'){
    const ref=(db.shelf||[]).find(source=>source.key===key);
    if(!ref)throw new Error('归档位置已变更，请重新扫描。');
    await request('copy',{text:ref.display});
    notify('已复制归档位置');
  }else await request('openShelf',{key,folder:action==='openHolding'});
  return true;
}
