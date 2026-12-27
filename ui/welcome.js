let welcomeState;

function paintRoots(){
  const {options, selected, current, suggested}=welcomeState;
  $('#welcomeList').innerHTML=options.length ? options.map((entry,i)=>{
    const parts=entry.path.split(/[\\/]/);
    const tag=entry.path===current?'当前':entry.manual?'自选':entry.path===suggested?'推荐':'';
    const proof=[entry.registry?'已有 AI 登记':'',...(entry.parts||[]).slice(0,4)].filter(Boolean).join('  ·  ');
    return `<button type="button" data-do="welcomeSelect" data-index="${i}" class="rootOption" aria-pressed="${i===selected}" title="${esc(entry.path)}">
      ${icon('folder',21)}<span><b>${esc(parts.at(-1))}${tag?`<em>${tag}</em>`:''}</b><span>${esc(entry.path)}</span>
      <small>${esc(proof||(entry.empty?'空文件夹':entry.path===current?'正在使用':'按子文件夹识别项目'))}</small></span>
      <i>${i===selected?icon('check',14):''}</i></button>`;
  }).join('') : `<div class="rootEmpty">${icon('folder',26)}<b>未发现常用的工作目录</b><span>请选择项目所在的上级文件夹，或新建一个空文件夹。</span></div>`;
  const item=options[selected];
  $('#createRow').hidden=!item?.empty;
  $('#newAreas').checked=false;
  $('#welcomeEnter').disabled=!item;
  $('#welcomeEnter span').textContent=item&&item.path===current?'返回工作区':'进入工作区';
  $('#welcomeMessage').textContent=item?.empty?'可以保持为空，以后再添加项目。':item&&!item.parts?.includes('work')&&item.path!==current?'可以直接浏览。使用根目录 AI 登记时需有 work 文件夹。':'首次索引在本机完成，不会移动项目文件。';
  $('#welcomeMessage').classList.remove('problem');
  const row=$('.rootOption[aria-pressed=true]');
  if(row)row.scrollIntoView({block:'nearest'});
}

async function showWelcome(message=''){
  closeModal();
  const modal=$('#modal');
  modal.className='welcome';
  modal.setAttribute('aria-labelledby','welcomeHeading');
  modal.innerHTML=`<div class="firstGrid">
    <section class="firstIntro">
      <div class="welcomeLogo"><img src="mark.svg" width="38" height="38" alt="">栖卷 <span>ATLAS DESK</span></div>
      <h1>从一个目录，<br>看清所有项目。</h1>
      <div class="welcomeTips">
        <div>${icon('layers',21)}<span><b>按项目汇总</b>AI 登记会把分散的工程、工作稿和产物串起来。</span></div>
        <div>${icon('eye',21)}<span><b>打开项目，直接验收</b>在项目详情查看进展、预览产物和定位文件。</span></div>
        <div>${icon('terminal',21)}<span><b>接着上次的工作</b>按 Ctrl K 搜索项目，或从项目启动 Codex 和 Claude Code。</span></div>
      </div>
    </section>
    <section class="firstPicker">
      <header><span id="packageMode">ATLAS DESK　/　4.8</span>${db?btn('close','返回','back','welcomeLink'):''}</header>
      <h2 id="welcomeHeading">选择工作目录</h2>
      <p>选择项目所在的上级文件夹。<br>栖卷能识别 <strong>work</strong>、<strong>projects</strong> 和 <strong>deliverables</strong> 等目录。</p>
      <div class="welcomeBar"><b>可用目录</b>${btn('welcomeAgain','重新识别','refresh','welcomeLink')}</div>
      <div id="welcomeList" role="group" aria-label="候选工作目录"><div class="rootEmpty">正在识别常用位置…</div></div>
      <label id="createRow" hidden><input type="checkbox" id="newAreas">创建 work、projects 和 deliverables 三个目录</label>
      <div id="welcomeMessage" role="status"></div>
      <div class="welcomeActions">${btn('welcomeBrowse','浏览文件夹','folder','welcomeBrowse')}
        <button type="button" data-do="welcomeEnter" id="welcomeEnter" disabled><span>进入工作区</span>${icon('right',17)}</button></div>
      <footer>${icon('shield',15)}<span id="welcomeData">下次启动时自动打开上次使用的工作区。</span></footer>
    </section>
  </div>`;
  modal.showModal();
  let info={candidates:[],current:db?.root||''};
  try{info=await request('welcome');}
  catch(error){message=error.message;}
  const options=info.candidates;
  const suggested=options[0]?.path||'';
  if(info.current&&!options.some(row=>row.path===info.current))options.unshift({path:info.current});
  welcomeState={current:info.current,options,suggested,selected:options.length?Math.max(0,options.findIndex(row=>row.path===info.current)):-1};
  if(info.portable){
    $('#packageMode').textContent='便携版　/　4.8';
    $('#welcomeData').textContent='索引与偏好保存在程序旁的 Data 文件夹，下次直接进入。';
  }
  $('#welcomeData').title=info.storage||'';
  paintRoots();
  if(message)welcomeError(message);
  else if(info.disconnected)welcomeError('上次的工作目录不可用。请连接磁盘后重新识别，或选择其他目录。');
  $(options.length?'#welcomeEnter':'.welcomeBrowse').focus({preventScroll:true});
}
function welcomeError(message){
  $('#welcomeMessage').textContent=message;
  $('#welcomeMessage').classList.add('problem');
}
async function welcomeAction(action,button){
  if(action==='welcome'||action==='welcomeAgain'){await showWelcome();return;}
  const state=welcomeState;
  try{
    if(action==='welcomeSelect'){
      state.selected=Number(button.dataset.index);
      paintRoots();
      $('.rootOption[aria-pressed=true]').focus({preventScroll:true});
    }else if(action==='welcomeBrowse'){
      const path=await request('pickWorkspace');
      if(!path)return;
      const entry=await request('describeWorkspace',{path});
      state.options=state.options.filter(item=>item.path!==entry.path);
      state.options.unshift({...entry,manual:true});
      state.selected=0;
      paintRoots();
      $('#welcomeEnter').focus({preventScroll:true});
    }else if(action==='welcomeEnter'){
      const item=state.options[state.selected];
      if(!item)return;
      if(item.path===state.current){closeModal();return;}
      const view=await request('startWorkspace',{path:item.path,create:item.empty&&$('#newAreas').checked},'正在建立本地索引…');
      if(!view)throw new Error('请选择一个可读取的工作目录。');
      db=view;closeModal();restoreLayout(view);go('projects');
    }
  }catch(error){
    if($('#modal').open)welcomeError(error.message);else notify(error.message,true);
  }
}
