// Results are derived from the current catalog view. Archive keys stay opaque.
let resultsFilter='all', resultsSelected='', resultsRoot='',resultFormat='',resultCategory='';
const resultStatus={historical:'历史成果',pending:'待验收',accepted:'已验收',later:'稍后处理'};

function resultAttrs(item,version){
  return `data-result="${esc(item.key)}"${version?` data-version="${esc(version.key)}"`:''}`;
}

function resultVersion(item,version){
  const attrs=resultAttrs(item,version);
  return `<div class="resultVersion">
    <div class="resultVersionText"><b>${esc(version.title)} ${version.primary?'<span class="badge">主产物</span>':''}</b>
      <small title="${esc(version.display)}">${esc(version.display)}</small>
      <small>${esc(version.format)} · ${version.archived?esc(version.base)+' 盘归档':'AI 登记'} · ${date(version.modified)}</small></div>
    <div class="resultButtons">${btn('resultOpen',version.canOpen?'打开原件':'打开位置','open','secondary',attrs)}
    ${version.isFile&&!version.archived?btn('resultPreview','预览','eye','secondary',attrs):''}
    ${version.primary?'':btn('resultPrimary','设为主产物','','secondary',attrs)}</div>
  </div>`;
}

function resultDetails(item){
  const attrs=resultAttrs(item);
  return `<article class="resultDetails"><div class="resultDetailTop"><h3>${esc(item.title)}</h3>
    <span class="badge">${esc(resultStatus[item.status]||item.status)}</span></div>
    <small>${esc(item.project)} · ${item.versionCount} 个版本 / 位置 · ${esc(item.formats.join(' / '))}</small>
    ${item.versions.map(version=>resultVersion(item,version)).join('')}
    <div class="resultButtons">
      ${item.status!=='accepted'?btn('resultAccept','验收','','primary',attrs):''}
      ${item.status==='pending'?btn('resultLater','稍后','','secondary',attrs):''}
      ${item.status!=='pending'?btn('resultRestore','移至待验收','','secondary',attrs):''}
    </div></article>`;
}

// Project detail integration: pass the existing project group (item.key).
// A result object can also be passed to render its full version details.
function projectPendingCount(name){
  return (db.results?.projects?.[name]||[]).filter(x=>x.status==='pending').length;
}
function resultInspector(item){
  if(!item)return '';
  if(Array.isArray(item.versions))return resultDetails(item);
  const items=db.results?.projects?.[item.key]||[];
  if(!items.length)return item.archived?'':acceptancePanel(item);
  const preference=db.results.projectPrimary?.[item.key];
  const main=items.find(x=>x.key===preference)||items.find(x=>x.primary.canOpen&&!x.primary.archived)||items[0];
  const rest=items.filter(x=>x!==main);
  const attrs=resultAttrs(main,main.primary);
  const primary=main.primary;
  return `<section class="resultProject projectMainResult"><div class="titleline"><h4>主产物</h4>${projectPendingCount(item.key)?`<small>${projectPendingCount(item.key)} 项待验收</small>`:''}</div>
    <div class="primaryResult"><span>${primary.isFile?fileGlyph(primary.path):icon('folder',22)}</span><div><b>${esc(main.title)}</b><small>${esc(main.formats.join(' / '))} · ${main.versionCount} 个版本 / 位置</small></div></div>
    <div class="resultButtons">
      ${btn('resultOpen',primary.canOpen?'打开产物':'打开位置','diagonal','primary',attrs)}
      ${primary.isFile&&!primary.archived?btn('resultPreview','预览','eye','secondary',attrs):''}
      ${main.status==='pending'?btn('resultAccept','验收','check','secondary',resultAttrs(main)):''}</div>
    <details><summary>主产物版本及位置</summary>${resultDetails(main)}</details>
    ${rest.length?`<details><summary>更多成果 <small>${rest.length} 项</small></summary>${rest.map(result=>`<details><summary>${esc(result.title)} <small>${result.versionCount} 个版本 / 位置</small></summary>${resultDetails(result)}${btn('resultProjectPrimary','设为项目主产物','star','textlink',resultAttrs(result))}</details>`).join('')}</details>`:''}
    </section>`;
}

function renderResults(scroll=null){
  if(resultsRoot!==db.root){resultsRoot=db.root;resultsFilter='all';resultsSelected='';resultFormat=resultCategory='';}
  const results=db.results||{all:[],pending:[]};
  const words=query.trim().toLowerCase().replaceAll('\\','/').split(/\s+/);
  const items=results.all.filter(item=>(resultsFilter==='all'||(resultsFilter==='inbox'?item.status==='pending':item.status===resultsFilter))&&(!resultFormat||item.formats.includes(resultFormat))&&(!resultCategory||db.portfolio?.projects?.[item.project]?.category===resultCategory)&&
    words.every(word=>[item.title,item.project,...item.formats,...item.versions.flatMap(v=>[v.title,v.path,v.display])].join(' ').toLowerCase().replaceAll('\\','/').includes(word)));
  const selected=items.find(item=>item.key===resultsSelected)||items[0];
  resultsSelected=selected?.key||'';
  const tabs=[['all','全部成果',results.all.length],['inbox','待验收',results.pending.length],
    ['later','稍后处理',results.all.filter(i=>i.status==='later').length],
    ['accepted','已验收',results.all.filter(i=>i.status==='accepted').length]];
  const formats=Object.fromEntries([['','全部格式'],...[...new Set(results.all.flatMap(r=>r.formats))].sort().map(f=>[f,f])]);
  const categories=Object.fromEntries([['','全部业务'],...(db.portfolio?.categories||[]).map(c=>[c.id,c.title])]);
  const top=scroll??$('#list')?.scrollTop??0;
  $('#main').innerHTML=`<div class="heading"><h1>成果库</h1></div>
    <div class="bar resultTabs">${tabs.map(([key,label,count])=>btn('resultFilter',label+' '+count,'',resultsFilter===key?'current':'secondary',`data-filter="${key}" aria-pressed="${resultsFilter===key}"`)).join('')}<label class="sort"><select id="resultFormat" aria-label="成果格式">${options(formats,resultFormat)}</select>${icon('down',14)}</label><label class="sort"><select id="resultCategory" aria-label="成果业务分类">${options(categories,resultCategory)}</select>${icon('down',14)}</label></div>
    <div id="list" class="resultList">${items.map(item=>`<article class="resultCard ${item.key===resultsSelected?'chosen':''}">
      <button class="resultSelect" data-do="resultSelect" ${resultAttrs(item)} aria-pressed="${item.key===resultsSelected}">
        <strong>${esc(item.title)}</strong><small>${esc(item.project)} · ${esc(item.formats.join(' / '))}</small>
        <span>${esc(resultStatus[item.status])} · ${item.versionCount} 个版本 / 位置${item.hasArchive?' · 有归档':''}</span>
      </button>${btn('resultOpen','打开主产物','open','secondary',resultAttrs(item,item.primary))}
    </article>`).join('')||'<div class="empty"><h3>暂无匹配成果</h3></div>'}</div>`;
  $('#inspector').innerHTML=selected?`<div class="panelhead"><b>成果详情</b>${tool('collapse','收起详情','close')}</div><div class="panelbody">${resultDetails(selected)}</div>`:'<div class="empty">选择成果查看详情</div>';
  $('#list').scrollTop=top;
}

async function resultsAction(action,button){
  if(action==='resultFilter'){resultsFilter=button.dataset.filter;resultsSelected='';renderResults();return true;}
  if(action==='resultSelect'){resultsSelected=button.dataset.result;renderResults();$('#stage').classList.add('expanded');return true;}
  const actions={resultAccept:'accept',resultLater:'later',resultRestore:'restore',resultPrimary:'primary',resultProjectPrimary:'projectPrimary'};
  if(!['resultOpen','resultPreview'].includes(action)&&!Object.hasOwn(actions,action))return false;
  const item=db.results?.all.find(item=>item.key===button.dataset.result);
  if(!item)throw new Error('成果已变更，请重新扫描。');
  const version=item.versions.find(v=>v.key===button.dataset.version);
  if(action==='resultPreview'){
    if(!version||version.archived||!version.isFile)throw new Error('请选择有效的本地成果');
    const group=projectGroups().find(p=>p.key===item.project);
    if(!group||group.archived)throw new Error('该成果的项目位置已失效');
    active=group.lead.path;
    await readerAction('peek',{dataset:{path:version.path}});return true;
  }
  if(action==='resultOpen'){
    if(!version)throw new Error('产物位置已变更，请重新扫描。');
    if(version.archived)await request('openShelf',{key:version.key,folder:!version.canOpen});
    else await request(version.canOpen?'openArtifact':'open',{path:version.path});
  }else await update('reviewResult',{key:item.key,action:actions[action],versionKey:button.dataset.version});
  return true;
}
document.addEventListener('change',event=>{
  if(event.target.id==='resultFormat'){resultFormat=event.target.value;resultsSelected='';renderResults(0);}
  if(event.target.id==='resultCategory'){resultCategory=event.target.value;resultsSelected='';renderResults(0);}
});
