let stageChoice='',activityRange='all',activityFilter='all',activityLimit=60;
const activityKinds={ai:'AI 登记',note:'手记',files:'文件变更',final:'定稿',archive:'归档'};
const activitySymbols={ai:'spark',note:'edit',files:'layers',final:'check',archive:'archive'};
const phaseTones={'进行中':'active','待验收':'review','已完成':'done','已暂停':'paused','受阻':'blocked'};

function displayProgress(text){
  return String(text||'').replace(/([。！？])；/g,'$1');
}
function progressOf(key){
  return db.progress&&Object.hasOwn(db.progress,key)?db.progress[key]:{events:[],stage:'',nextStep:'',updated:0,latest:'',lastMeaningful:0,summary:''};
}
function resetActivity(){
  activityRange='all';activityFilter='all';activityLimit=60;
}
function stageBadge(stage){
  if(!Object.hasOwn(phaseTones,stage))return '';
  return `<span class="phaseChip phase-${phaseTones[stage]}"><i></i>${esc(stage)}</span>`;
}
function stageMatches(item){
  if(!stageChoice)return true;
  if(stageChoice==='archived')return !!item.holdings?.length;
  if(stageChoice==='next')return !!item.progress.nextStep;
  return item.progress.stage===stageChoice;
}
function projectStagePicker(){
  return `<label class="sort phasePicker ${stageChoice?'filtered':''}" title="按项目阶段筛选">
    <select id="projectPhase" aria-label="项目阶段">${options({'':'全部阶段',...choices(Object.keys(phaseTones)),next:'有下一步',...(db.shelf?.length?{archived:'含归档'}:{})},stageChoice)}</select>${icon('down',14)}</label>`;
}
function projectProgress(item){
  const {progress:p}=item;
  const recent=p.events.find(e=>e.meaningful!==false&&e.time===(p.lastMeaningful??p.updated));
  const key=`data-project="${esc(item.key)}"`;
  const next=p.nextStep;
  const desc=displayProgress(p.summary??recent?.text);
  return `<div class="progressPanel">
    <div class="progressTop">
      ${btn('timeline',`项目进展 <small>${p.events.length||''}</small>${icon('right',14)}`,'clock','progressTitle',key)}
      ${btn('addProgress','记一笔','plus','textlink',key)}
    </div>
    ${desc?`<button class="progressLast" data-do="timeline" ${key} title="${esc(desc)}">
      <span>${esc(highlightTime(recent))}</span>${highlight(desc)}</button>`:recent?
      `<button class="progressLast" data-do="timeline" ${key}>${esc(highlightTime(recent))} · 查看时间线</button>`:
      '<small>AI 登记、文件变更和归档会自动记在这里。</small>'}
    ${next?`<button class="progressNext" data-do="timeline" ${key} title="${esc(next)}"><b>${p.stage==='受阻'?'待解决':'下一步'}</b>${highlight(next)}</button>`:''}
  </div>`;
}
function highlightTime(event){
  return event?[event.agent||activityKinds[event.type],date(event.time)].filter(Boolean).join(' · '):'';
}
function progressHandoff(p){
  const keyEvents=p.events.filter(e=>e.meaningful!==false&&(e.type==='ai'||e.type==='note')).slice(0,3);
  return [p.stage?'当前阶段  '+p.stage:'',p.nextStep?'下一步  '+p.nextStep:'',
    ...keyEvents.map(e=>`${date(e.time,true)} · ${e.agent||activityKinds[e.type]}  ${displayProgress(e.text)}`)].filter(Boolean);
}
function localDay(seconds){
  const d=new Date(seconds*1000);
  return new Date(d.getFullYear(),d.getMonth(),d.getDate()).getTime()/1000;
}
function activityDays(){
  const today=new Date();
  return Array.from({length:7},(_,i)=>new Date(today.getFullYear(),today.getMonth(),today.getDate()+i-6).getTime()/1000);
}
function activityRecords(groups,all=false){
  const words=query.toLowerCase().replaceAll('\\','/').split(/\s+/).filter(Boolean);
  const start=new Date();start.setHours(0,0,0,0);
  if(activityRange==='week')start.setDate(start.getDate()-6);
  if(activityRange==='month')start.setDate(start.getDate()-29);
  const entries=[];
  for(const item of groups){
    const identity=[item.key,item.title,...item.rows.map(row=>row.path)].join(' ');
    for(const raw of item.progress.events){
      if(raw.meaningful===false)continue;
      const entry=raw.meaningfulText?{...raw,text:raw.meaningfulText}:raw;
      if(!all){
        if(activityFilter!=='all'&&entry.type!==activityFilter)continue;
        if(activityRange!=='all'&&entry.time<start.getTime()/1000)continue;
        if(words.length){
          const haystack=[identity,entry.text,entry.stage,entry.nextStep,entry.agent,activityKinds[entry.type],
            ...entry.artifacts,...entry.paths].join(' ').toLowerCase();
          if(!words.every(word=>haystack.includes(word)))continue;
        }
      }
      entries.push({entry,item});
    }
  }
  return entries.sort((a,b)=>b.entry.time-a.entry.time);
}
function matchingActivityProjects(){
  return [...new Set(activityRecords(projectGroups()).map(record=>record.item))];
}
function activityDate(seconds){
  const time=new Date(seconds*1000),today=localDay(Date.now()/1000);
  const since=Math.round((today-localDay(seconds))/86400);
  const label=since===0?'今天':since===1?'昨天':'周'+'日一二三四五六'[time.getDay()];
  return `${time.getFullYear()===new Date().getFullYear()?'':time.getFullYear()+' 年 '}${time.getMonth()+1} 月 ${time.getDate()} 日　${label}`;
}
function activityEntry({entry:e,item}){
  const data=`data-project="${esc(item.key)}"`;
  const origin=e.agent&&e.agent!==activityKinds[e.type]?e.agent:'';
  const amount=e.type==='ai'&&e.artifacts.length?`${e.artifacts.length} 项产物`:'';
  return `<article class="activityEntry">
    <time title="${date(e.time,true)}">${date(e.time,true).slice(-5)}</time>
    <span class="activityDot source-${e.type}">${icon(activitySymbols[e.type]||'clock',16)}</span>
    <div class="eventBody">
      <div class="eventTop">
        <button data-do="visitProject" ${data} title="查看项目 · ${esc(item.title)}">${highlight(item.title)}</button>
        ${stageBadge(e.stage)}
        <span class="eventSource">${esc([origin,activityKinds[e.type]].filter(Boolean).join(' · '))}</span>
      </div>
      <button data-do="timeline" ${data} class="eventDescription" title="查看项目进展">${highlight(displayProgress(e.text))}</button>
      ${e.nextStep?`<p><b>${e.stage==='受阻'?'待解决':'下一步'}</b>${highlight(e.nextStep)}</p>`:''}
      <div class="eventMeta">
        ${btn('timeline','时间线','clock','textlink',data)}
        ${btn('visitProject','查看项目','right','textlink',data)}
        ${amount?`<span>${esc(amount)}</span>`:''}
      </div>
    </div></article>`;
}
function activityAside(groups,all){
  const days=activityDays();
  const totals=days.map(day=>new Set(all.filter(r=>localDay(r.entry.time)===day).map(r=>JSON.stringify([r.item.key,r.entry.time]))).size);
  const max=Math.max(1,...totals);
  const focus=groups.filter(item=>item.progress.nextStep||['受阻','待验收'].includes(item.progress.stage))
    .sort((a,b)=>(b.progress.stage==='受阻')-(a.progress.stage==='受阻')||(b.progress.lastMeaningful??0)-(a.progress.lastMeaningful??0));
  const recent=groups.filter(item=>item.progress.lastMeaningful&&!focus.includes(item)).sort((a,b)=>b.progress.lastMeaningful-a.progress.lastMeaningful);
  const projectLink=(item,subtitle)=>`<button data-do="visitProject" data-project="${esc(item.key)}" class="focusProject" title="${esc(subtitle)}">
    <span><b>${esc(item.title)}</b>${stageBadge(item.progress.stage)}</span><small>${esc(subtitle)}</small></button>`;
  return `<aside class="activityAside">
    <section class="weekPlot">
      <div class="weekHeading"><span>近 7 天动态</span>${btn('weekActivity','查看','right','textlink')}</div>
      <div class="weekTotal"><b>${format(totals.reduce((sum,count)=>sum+count,0))}</b> 条记录</div>
      <div class="weekBars">${days.map((day,index)=>`<span title="${activityDate(day)} · ${totals[index]} 条"><i style="height:${totals[index]?Math.max(5,totals[index]/max*48):2}px" class="${totals[index]?'filled':''}"></i>${index===6?'今':'日一二三四五六'[new Date(day*1000).getDay()]}</span>`).join('')}</div>
    </section>
    ${focus.length?`<section><h3>接下来 <small>${focus.length}</small></h3>
      ${focus.slice(0,6).map(item=>projectLink(item,item.progress.nextStep||(item.progress.stage==='受阻'?'查看受阻原因':'查看待验收产物'))).join('')}
      ${focus.length>6?`<details><summary>其余 ${focus.length-6} 个项目</summary>${focus.slice(6).map(item=>projectLink(item,item.progress.nextStep||item.progress.stage)).join('')}</details>`:''}</section>`:''}
    ${recent.length?`<section><h3>最近进展</h3>${recent.slice(0,4).map(item=>projectLink(item,item.progress.summary)).join('')}</section>`:''}
  </aside>`;
}

function renderActivity(scroll=0){
  const groups=projectGroups(),all=activityRecords(groups,true),records=activityRecords(groups);
  const count=new Set(records.map(r=>r.item.key)).size;
  const filters={all:'全部',...activityKinds};
  let last=null;
  const feed=records.slice(0,activityLimit).map(record=>{
    const day=localDay(record.entry.time);
    const label=last===day?'':`<h3 class="activityDate">${activityDate(day)}</h3>`;
    last=day;
    return label+activityEntry(record);
  }).join('');
  $('#stage').classList.remove('searching');
  $('#inspector').innerHTML='';
  $('#query').placeholder='搜索项目、进展、下一步或来源…';
  $('#main').innerHTML=`<div class="activityHeading">
    <div><h1>项目动态</h1><p aria-live="polite">${count} 个项目 · ${format(records.length)} 条记录</p></div>
    <div><label class="sort"><select id="activityRange" aria-label="时间范围">${options({all:'全部时间',today:'今天',week:'近 7 天',month:'近 30 天'},activityRange)}</select>${icon('down',14)}</label>
      ${btn('activityBrief','生成周报','copy','primary','')}</div>
    </div>
    <div class="activityFilters projectTabs">${Object.entries(filters).map(([id,label])=>btn('activityFilter',label,'',activityFilter===id?'current':'',`data-filter="${id}" aria-pressed="${activityFilter===id}"`)).join('')}</div>
    <div id="list" class="activityScroll"><div class="activityLayout">
      <section class="activityFeed" aria-label="按日期排列的项目动态">${feed||`<div class="empty">${icon('clock',34)}
        <h3>${all.length?'没有符合条件的动态':'等待第一条项目进展'}</h3>
        <p>${all.length?'换个关键词，或重置时间与来源筛选。':'AI 登记、文件变更、定稿和归档会自动出现在这里。'}</p>
        ${all.length?btn('resetActivity','清除筛选'):btn('navigate','查看项目','projects','secondary','data-page="projects"')}</div>`}
      ${activityLimit<records.length?btn('moreActivity','加载更多','down','secondary moreActivity'):''}
      </section>
      ${activityAside(groups,all)}
    </div></div>`;
  $('#list').scrollTop=scroll;
}
function activityBrief(){
  const days=activityDays();
  const groups=projectGroups();
  const records=activityRecords(groups,true).filter(({entry})=>entry.time>=days[0]&&entry.time<=Date.now()/1000);
  const categories=new Map();
  for(const {entry,item} of records){
    const category=db.portfolio?.projects?.[item.key]?.category||'未分类';
    if(!categories.has(category))categories.set(category,new Map());
    const projects=categories.get(category);
    if(!projects.has(item.key))projects.set(item.key,{item,batches:new Map()});
    const batches=projects.get(item.key).batches;
    if(!batches.has(entry.time))batches.set(entry.time,[]);
    batches.get(entry.time).push(entry);
  }
  const lines=['项目进展周报　'+days.filter((_,i)=>i===0||i===6).map(day=>date(day,true).slice(0,10)).join(' 至 '),
    new Set(records.map(r=>r.item.key)).size+' 个项目'];
  for(const [category,projects] of categories){
    lines.push('','【'+category+'】');
    for(const {item,batches} of projects.values()){
      lines.push(item.title+(item.progress.stage?' · '+item.progress.stage:''));
      for(const [stamp,events] of batches){
        const descriptions=[...new Set(events.map(e=>displayProgress(e.text)))];
        lines.push('- '+date(stamp,true)+'　'+descriptions.join('；'));
      }
      if(item.progress.nextStep)lines.push('  下一步　'+item.progress.nextStep);
    }
  }
  if(!records.length)lines.push('本周暂无有效进展。');
  const pending=groups.filter(item=>item.progress.nextStep||['待验收','受阻'].includes(item.progress.stage));
  if(pending.length){
    lines.push('','继续工作与待验收');
    const categorized=new Map();
    for(const item of pending){
      const category=db.portfolio?.projects?.[item.key]?.category||'未分类';
      if(!categorized.has(category))categorized.set(category,[]);
      categorized.get(category).push(item);
    }
    for(const [category,items] of categorized){
      lines.push('【'+category+'】');
      for(const item of items)lines.push('- '+item.title+'　'+[item.progress.stage,item.progress.nextStep].filter(Boolean).join(' · '));
    }
  }
  dialog('项目进展周报',`<div class="form"><small>汇总近 7 天有效进展，按项目类别归组，复制前可以编辑。</small>
    <textarea id="activityBriefText" rows="16" aria-label="项目周报内容">${esc(lines.join('\n'))}</textarea></div>`,'复制周报','copyActivityBrief',true);
}
async function activityAction(action,button){
  switch(action){
    case 'timeline':case 'addProgress':{
      const key=button.dataset.project??current()?.project;
      if(key)openTimeline(key,action==='addProgress');
      break;
    }
    case 'visitProject':{
      const item=projectGroups().find(group=>group.key===button.dataset.project);
      if(!item){notify('未找到此项目，请重新扫描。',true);break;}
      go('projects');
      const index=projectsShown.findIndex(group=>group.key===item.key);
      if(index>=0)chooseProject(index,true,true);
      break;
    }
    case 'activityFilter':activityFilter=button.dataset.filter;activityLimit=60;renderActivity();break;
    case 'weekActivity':resetActivity();activityRange='week';query='';render();break;
    case 'resetActivity':resetActivity();query='';render();break;
    case 'moreActivity':activityLimit+=60;renderActivity($('#list').scrollTop);break;
    case 'activityBrief':activityBrief();break;
    case 'copyActivityBrief':
      await request('copy',{text:$('#activityBriefText').value});
      closeModal();notify('进展周报已复制');break;
    default:return false;
  }
  return true;
}
