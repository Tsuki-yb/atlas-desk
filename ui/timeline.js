// The dialog owns its filters and draft. Closing it leaves no project data in storage.
const timelineUI=(()=>{
  const stages=['进行中','待验收','已完成','已暂停','受阻'];
  const sources={
    all:['全部','list'],ai:['AI 登记','spark'],note:['手记','edit'],
    files:['文件变更','folder'],archive:['归档','archive'],final:['定稿','check']
  };
  const project=key=>projectGroups().find(item=>item.key===key);
  const stamp=time=>time?date(time,true):'时间未知';
  const stageTag=stage=>'<span class="tlStage" data-stage="'+esc(stage)+'">'+esc(stage||'未标明阶段')+'</span>';
  const normalize=value=>String(value||'').replaceAll('\\','/').toLowerCase();
  const fields=()=>['progressText','progressStage','progressNext'].map(id=>$('#'+id).value);
  let state;

  // Resolve the closest catalog entry. A nested directory can belong to a different project.
  function membership(item){
    const rows=new Map(db.rows.map(row=>[normalize(row.path),row]));
    const declared=new Set((item.artifacts||[]).map(entry=>normalize(entry.path)));
    return path=>{
      if(typeof path!=='string'||!path||/[\\:\x00-\x1f]/.test(path))return false;
      const parts=normalize(path).split('/');
      if(parts.some(part=>!part||part.startsWith('.')||/[. ]$/.test(part)))return false;
      for(let i=parts.length;i>0;i--){
        const row=rows.get(parts.slice(0,i).join('/'));
        if(row)return !row.missing&&row.project===item.key&&(i===parts.length||!row.isFile);
      }
      return declared.has(normalize(path));
    };
  }

  function links(entry,belongs){
    const artifacts=new Set(entry.artifacts.filter(belongs));
    const paths=[...new Set(entry.paths.filter(path=>!artifacts.has(path)&&belongs(path)))];
    const files=[...artifacts].map(path=>{
      const canOpen=state.openable.has(path);
      const title=(canOpen?'打开当前产物':'打开所在位置')+' · '+path;
      return btn(canOpen?'timelineArtifact':'openFile','<span>'+esc(baseName(path))+'</span>',canOpen?'diagonal':'folder','tlLink',
        'data-path="'+esc(path)+'" title="'+esc(title)+'"');
    }).join('');
    const folders=paths.map(path=>btn('openFile','<span>'+esc(path)+'</span>','folder','tlLink',
      'data-path="'+esc(path)+'" title="打开所在位置 · '+esc(path)+'"')).join('');
    return (files?'<div class="tlLinks">'+files+'</div>':'')+
      (folders?'<details class="tlLocations"><summary>关联位置 · '+paths.length+'</summary><div class="tlLinks">'+folders+'</div></details>':'');
  }

  function eventLine(entry,belongs){
    const [label,symbol]=sources[entry.type];
    const id='data-id="'+esc(entry.id)+'"';
    const controls=entry.type==='note'?'<div class="tlManage">'+
      btn('timelineEdit','编辑','','tlPlain',id)+btn('timelineDelete','删除','','tlPlain tlDanger',id)+'</div>':'';
    return `<li class="tlEvent" data-type="${esc(entry.type)}">
      <span class="tlDot">${icon(symbol,16)}</span>
      <div class="tlMeta"><b>${esc(label)}</b>${entry.agent?'<span>'+esc(entry.agent)+'</span>':''}
        ${entry.stage?stageTag(entry.stage):''}<time>${esc(stamp(entry.time))}</time>${controls}</div>
      <p>${esc(displayProgress(entry.text))}</p>
      ${entry.nextStep?'<p class="tlFollow"><b>下一步</b>'+esc(entry.nextStep)+'</p>':''}
      ${links(entry,belongs)}
    </li>`;
  }

  function showEvents(){
    const {events,filter,belongs}=state;
    const words=normalize($('#timelineSearch').value.trim()).split(/\s+/);
    const matches=events.filter(({entry,search})=>(filter==='all'||entry.type===filter)&&words.every(word=>search.includes(word)));
    for(const button of document.querySelectorAll('.timelinePane [data-filter]')){
      button.setAttribute('aria-pressed',String(button.dataset.filter===filter));
    }
    $('#timelineCount').textContent=matches.length+' 条';
    const list=$('#timelineList');
    list.innerHTML=matches.length?matches.map(match=>eventLine(match.entry,belongs)).join(''):
      '<li class="tlEmpty">'+icon(events.length?'search':'clock',30)+
      (events.length?'<b>没有匹配的记录</b>'+btn('timelineReset','清除筛选','','secondary'):
      '<b>还没有进展记录</b><span>可以补记已完成的工作和下一步安排。</span>')+'</li>';
    list.scrollTop=0;
  }

  function open(key,compose){
    const item=project(key);
    if(!item){notify('当前项目已不在工作区内。',true);return;}
    const {progress}=item;
    const events=progress.events.map(entry=>({entry,search:normalize([sources[entry.type][0],entry.agent,
      entry.stage,entry.text,entry.nextStep,stamp(entry.time),...entry.paths,...entry.artifacts].join(' '))}));
    // Keep the original path even if a refresh changes the project's lead.
    const target={path:item.lead.path,expectedRoot:db.root,expectedProject:key,expectedProjectId:item.lead.projectId||''};
    state={key,target,events,filter:'all',belongs:membership(item),next:progress.nextStep,
      openable:new Set(item.artifacts.filter(artifact=>artifact.canOpen).map(artifact=>artifact.path))};
    const filters=Object.entries(sources).map(([type,[label]])=>
      btn('timelineFilter',label,'','tlFilter','data-filter="'+type+'"')).join('');
    dialog(icon('clock',19)+' 项目进展',`<div class="timelinePane">
      <div class="tlSummary">
        <div class="tlHeading"><h3>${esc(item.title||key)}</h3>${stageTag(progress.stage)}
          ${btn('timelineNew','补记进展','plus','primary')}</div>
        ${item.title!==key?'<small>'+esc(key)+'</small>':''}
        <div class="tlNext">${icon('right',15)}<b>下一步</b><p>${esc(progress.nextStep||(progress.stage==='已完成'?'项目已完成':'暂未安排'))}</p></div>
      </div>
      <div class="tlHistory">
        <div class="tlToolbar">
          <div class="tlFilters" role="group" aria-label="按来源筛选">${filters}</div>
          <label class="tlSearch">${icon('search',16)}<input id="timelineSearch" type="search" aria-label="搜索进展" placeholder="搜索内容、来源或路径" maxlength="180"></label>
        </div>
        <div class="tlCounter">进展记录 <span id="timelineCount" aria-live="polite"></span></div>
        <ol id="timelineList" tabindex="0" aria-label="进展记录，最近的在前"></ol>
      </div>
      <div class="tlEditor form" hidden></div>
    </div>`);
    const modal=$('#modal');
    modal.classList.add('timelineDialog');
    modal.querySelector('[data-do="close"]').dataset.do='timelineClose';
    $('#timelineSearch').oninput=showEvents;
    $('.timelinePane').onkeydown=event=>{
      if(event.isComposing||event.keyCode===229||!event.ctrlKey)return;
      if(event.key==='Enter'&&state.draft&&!$('.tlConfirm')){
        event.preventDefault();
        $('.timelinePane [data-do="saveProgress"]').click();
      }else if(event.key.toLowerCase()==='f'&&!state.draft){
        event.preventDefault();
        $('#timelineSearch').select();
      }
    };
    showEvents();
    if(compose)edit();
    else $('#timelineSearch').focus();
  }

  function edit(entry){
    $('.timelinePane .tlConfirm')?.remove();
    const editor=$('.tlEditor');
    state.returnFocus=document.activeElement;
    $('.tlHistory').hidden=true;
    $('.timelinePane [data-do="timelineNew"]').hidden=true;
    editor.hidden=false;
    editor.innerHTML=`<h3>${entry?'编辑个人记录':'补记进展'}</h3>
      <label><span>已完成事项 <small id="timelineLength"></small></span>
        <textarea id="progressText" maxlength="800" rows="5" required placeholder="记录本次完成的工作、结果或待确认的问题"></textarea></label>
      <div class="tlFields">
        <label>项目阶段<select id="progressStage"><option value="">沿用原阶段</option>${stages.map(stage=>'<option>'+stage+'</option>').join('')}</select></label>
        <label>下一步<textarea id="progressNext" maxlength="300" rows="2" placeholder="选填，留空清除原安排"></textarea></label>
      </div>
      <div class="tlActions"><small>仅保存在本机 · Ctrl + Enter 保存</small>
        ${btn('timelineBack','取消')}${btn('saveProgress','保存进展','check','primary')}</div>`;
    $('#progressText').value=entry?.text||'';
    $('#progressStage').value=entry?.stage||'';
    $('#progressNext').value=entry?entry.nextStep:state.next;
    state.draft={id:entry?.id||'',initial:fields()};
    let nextValue=$('#progressNext').value;
    editor.oninput=()=>{
      const done=$('#progressStage').value==='已完成';
      const next=$('#progressNext');
      if(done!==next.disabled){
        if(done)nextValue=next.value;
        next.value=done?'':nextValue;
        next.placeholder=done?'完成后清空下一步':'选填，留空清除原安排';
        next.disabled=done;
      }
      $('#timelineLength').textContent=$('#progressText').value.length+' / 800';
      $('#progressText').setCustomValidity('');
      $('#progressNext').setCustomValidity('');
    };
    editor.oninput();
    $('#progressText').focus();
  }

  function back(close){
    if(close){state=null;closeModal();return;}
    state.draft=null;
    $('.tlEditor').hidden=true;
    $('.tlEditor').replaceChildren();
    $('.tlHistory').hidden=false;
    const add=$('.timelinePane [data-do="timelineNew"]');
    add.hidden=false;
    (state.returnFocus?.closest('.tlHistory')?state.returnFocus:add).focus({preventScroll:true});
  }

  function confirmChange(parent,message,action,label,id=''){
    const panel=document.createElement('div');
    panel.className='tlConfirm';
    panel.setAttribute('role','alert');
    panel.innerHTML='<span>'+message+'</span>'+btn('timelineKeep','取消')+
      btn(action,label,'','secondary tlDanger','data-id="'+esc(id)+'"');
    parent.append(panel);
    panel.querySelector('button').focus();
  }

  function leave(close){
    const panel=$('.timelinePane .tlConfirm');
    if(panel){panel.querySelector('button').click();return;}
    if(state.draft&&fields().some((value,index)=>value!==state.draft.initial[index])){
      state.closeAfterDiscard=close;
      confirmChange($('.tlEditor'),'放弃尚未保存的修改？','timelineDiscard','放弃修改');
    }else back(close||!state.draft);
  }

  // The app also handles native dialog cancellation. Intercept only this dialog.
  document.addEventListener('cancel',event=>{
    if(event.target.id!=='modal'||!$('.timelinePane'))return;
    event.preventDefault();
    event.stopPropagation();
    if(state&&!locked()&&!state.busy)leave(true);
  },true);

  async function change(action,id){
    const {target}=state;
    const item=project(state.key);
    const row=item?.rows.find(row=>row.path===target.path);
    if(db.root!==target.expectedRoot||!row||row.missing||(row.projectId||'')!==target.expectedProjectId||
       (id&&!item.progress.events.some(entry=>entry.type==='note'&&entry.id===id))){
      notify('工作区、项目或个人记录已更新，未修改进展。'+(state.draft?'草稿已保留，请先复制内容。':'请重新打开时间线。'),true);
      return;
    }
    const payload={...target,id};
    if(action==='saveProgress'){
      const [text,stage,next]=fields();
      const nextStep=stage==='已完成'?'':next.trim();
      if(!text.trim()||text.length>800||nextStep.length>300){
        const field=nextStep.length>300?$('#progressNext'):$('#progressText');
        field.setCustomValidity(!text.trim()?'请填写已完成事项。':'内容超出字数限制。');
        field.reportValidity();return;
      }
      Object.assign(payload,{text:text.trim(),stage,nextStep});
    }
    const current=state;
    current.busy=true;
    try{
      db=await request(action,payload,action==='saveProgress'?'正在保存进展…':'正在删除记录…');
    }catch(error){
      notify(error.message+(current.draft?' 草稿已保留，请先复制内容。':''),true);
      return;
    }finally{current.busy=false;}
    render(true);
    open(current.key,false);
    notify(action==='saveProgress'?'进展已保存':'个人记录已删除');
  }

  async function handle(action,button){
    if(!button.closest?.('.timelineDialog')||!$('.timelinePane'))return false;
    if(!state||state.busy)return true;
    const {id,path,filter}=button.dataset;
    const note=id&&state.events.find(({entry})=>entry.type==='note'&&entry.id===id)?.entry;
    switch(action){
      case 'timelineNew':edit();break;
      case 'timelineEdit':if(note)edit(note);break;
      case 'timelineBack':leave(false);break;
      case 'timelineClose':leave(true);break;
      case 'timelineDiscard':back(state.closeAfterDiscard);break;
      case 'timelineFilter':state.filter=filter;showEvents();break;
      case 'timelineReset':state.filter='all';$('#timelineSearch').value='';showEvents();$('#timelineSearch').focus();break;
      case 'timelineDelete':
        if(note){
          $('.tlConfirm')?.remove();
          confirmChange(button.closest('.tlEvent'),'删除这条个人记录？','removeProgress','确认删除',id);
        }
        break;
      case 'timelineKeep':
        button.closest('.tlConfirm').remove();
        (state.draft?$('#progressText'):$('.timelinePane [data-do="timelineNew"]')).focus();
        break;
      case 'saveProgress':if(state.draft)await change(action,state.draft.id);break;
      case 'removeProgress':if(note)await change(action,id);break;
      case 'timelineArtifact':{
        const item=project(state.key);
        if(!item||!membership(item)(path)||!item.artifacts.some(artifact=>artifact.path===path&&artifact.canOpen)){
          notify('产物已更新，请重新打开时间线。',true);break;
        }
        await request('openArtifact',{path});break;
      }
      case 'openFile':{
        // Let the app's openFile action reveal the location only after a fresh ownership check.
        const item=project(state.key);
        if(item&&membership(item)(path))return false;
        notify('该位置已不属于当前项目。',true);break;
      }
      default:return false;
    }
    return true;
  }
  return {open,handle};
})();

function openTimeline(key,compose=false){
  timelineUI.open(key,compose);
}

async function timelineAction(action,button){
  return timelineUI.handle(action,button);
}
