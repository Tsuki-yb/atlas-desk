// Registration receipts and MCP access are part of the local catalog.
let registrationFilter = 'all';
let registrationRoot = '';

function registrationPage(scroll=0){
  const info=db.registration||{batches:[],mcp:{}};
  if(registrationRoot!==db.root){registrationRoot=db.root;registrationFilter='all';}
  const opened=new Set([...document.querySelectorAll('.regBatch[open]')].map(b=>b.dataset.file));
  const batches=info.batches||[], mcp=info.mcp||{};
  const counts={all:batches.length,MCP:batches.filter(b=>b.method==='MCP').length,
    JSON:batches.filter(b=>b.method==='JSON').length,'盘点':batches.filter(b=>b.method==='盘点').length,
    warning:batches.filter(b=>b.warningCount).length};
  const word=query.trim().toLowerCase();
  const items=batches.filter(b=>(registrationFilter==='all'||(registrationFilter==='warning'?b.warningCount:b.method===registrationFilter))&&
    (!word||[b.file,...b.projects,...b.paths,...b.warnings].join(' ').toLowerCase().includes(word)));
  const label=mcp.available?(mcp.enabled?(mcp.writeEnabled?'会话内自动接入':'会话内只读接入'):'已暂停接入'):'需要配置本地服务';
  $('#main').innerHTML=`<div class="registrationHead">
    <div><h1>登记中心</h1><p>查看 AI 提交、归属与登记提醒</p></div>
    <div>${btn('registrationHelp','使用说明','help','secondary')}${btn('scan','重新扫描','refresh','secondary')}</div></div>
    <section class="registrationMcp">
      <div class="regConnection"><div class="regMcpIcon">${icon('link',22)}</div><div><b>Atlas Desk MCP</b><small>${esc(label)}</small></div></div>
      <div class="regMcpOptions"><label title="通过栖卷启动的新会话使用本地 MCP"><input type="checkbox" id="mcpRegister" ${mcp.enabled?'checked':''}>自动接入</label>
      ${btn('registrationConfig','连接配置','copy','secondary',mcp.available?'':'disabled')}
      ${btn('prompt','兼容登记规则','file','textlink')}</div>
    </section>
    <div class="regOverview"><span><b>${format(batches.length)}</b> 近期批次</span><span><b>${format(counts.MCP)}</b> MCP 批次</span><span><b>${format(counts.warning)}</b> 含提醒</span></div>
    <div class="regFilters">${[['all','全部'],['MCP','MCP'],['JSON','JSON'],['盘点','历史盘点'],['warning','有提醒']].map(([key,title])=>
      btn('registrationFilter',title+' '+counts[key],'',registrationFilter===key?'current':'secondary',`data-filter="${key}" aria-pressed="${registrationFilter===key}"`)).join('')}</div>
    <div id="list" class="regList">${items.length?items.map(b=>registrationCard(b,opened.has(b.relative))).join(''):'<div class="empty">没有匹配的登记批次</div>'}</div>`;
  $('#list').scrollTop=scroll;
}
function registrationCard(b,open=false){
  const state=b.warningCount?'含提醒':'已登记';
  const names=b.projects.length?b.projects.join('、'):'登记文件';
  return `<details class="regBatch" data-file="${esc(b.relative)}" ${open?'open':''}><summary><span class="regBadge ${b.method==='MCP'?'regMcpBadge':''}">${esc(b.method)}</span>
    <span class="regTitle"><b>${esc(names)}</b><small>${esc(b.file)}</small></span>
    <span class="regCounts">${b.accepted}/${b.records} 条 · ${b.artifacts} 项成果</span>
    <span class="regState ${b.warningCount?'warn':''}">${state}</span>
    <time>${b.time?date(b.time,true):''}</time>${icon('down',14)}</summary>
    <div class="regBody">
      <div class="regBatchActions">${b.projects.map(p=>btn('regProject',esc(p),'folder','secondary',`data-project="${esc(p)}"`)).join('')}
      ${btn('regCopyPath','复制登记位置','copy','textlink',`data-relative="${esc(b.relative)}"`)}</div>
      ${b.agents.length?`<small>登记者 ${esc(b.agents.join('、'))}</small>`:''}
      <div class="regPaths">${b.paths.map(path=>`<div>${icon('folder',14)}<span>${esc(path)}</span></div>`).join('')}</div>
      ${b.warnings.length?`<div class="regWarnings"><b>登记提醒</b>${b.warnings.map(w=>`<p>${esc(w)}</p>`).join('')}</div>`:''}
    </div></details>`;
}
function registrationHelp(){
  const tools=[
    ['find_projects','先查已有项目与稳定 ID'],['get_project / find_artifacts','查看位置、成果、历史归档与进展'],
    ['preview_registration','预检身份、路径与产物归属'],['register_work','提交一次完整登记，自动合并原成果'],
    ['register_progress','为既有项目补充进展'],['get_receipt','核对批次是否已提交'],['workspace_info','查看分类、系列及写入状态']
  ];
  dialog('栖卷 MCP',`<div class="form"><p>在栖卷启用自动接入后，从软件启动的 Codex 和 Claude Code 会加载本地服务。AI 完成一次任务可通过 register_work 提交多个位置和成果。</p>
    ${tools.map(([name,desc])=>`<div class="regTool"><code>${name}</code><span>${desc}</span></div>`).join('')}
    <p>每次成功提交产生一个批次及回执。重试时沿用 task_key，原已登记产物默认保留。旧客户端可继续使用 JSON 登记。</p></div>`,'完成','close',true);
}
function registrationConfig(){
  const spec=db.registration?.mcp?.spec;
  if(!spec){notify('本地 MCP 服务未配置。',true);return;}
  const codex=`[mcp_servers.atlas-desk]\ncommand = ${JSON.stringify(spec.command)}\nargs = ${JSON.stringify(spec.args)}\nstartup_timeout_sec = 30`;
  const claude=JSON.stringify({mcpServers:{'atlas-desk':spec}},null,2);
  dialog('MCP 连接配置',`<div class="form"><p>以下配置供独立启动的客户端使用。从栖卷启动时会自动添加会话参数。</p>
    <label>Codex TOML<textarea id="regCodexConfig" readonly rows="7" class="mono">${esc(codex)}</textarea></label>
    ${btn('regCopyConfig','复制 Codex 配置','copy','secondary','data-field="regCodexConfig"')}
    <label>Claude Code JSON<textarea id="regClaudeConfig" readonly rows="9" class="mono">${esc(claude)}</textarea></label>
    ${btn('regCopyConfig','复制 Claude Code 配置','copy','secondary','data-field="regClaudeConfig"')}</div>`,'完成','close',true);
}
async function registrationAction(action,button){
  switch(action){
    case 'registrationFilter':registrationFilter=button.dataset.filter;registrationPage();break;
    case 'registrationHelp':registrationHelp();break;
    case 'registrationConfig':registrationConfig();break;
    case 'regCopyConfig':await request('copy',{text:document.getElementById(button.dataset.field).value});notify('配置已复制');break;
    case 'regCopyPath':await request('copy',{text:db.root+'\\'+button.dataset.relative.replaceAll('/','\\')});notify('登记位置已复制');break;
    case 'regProject':{
      const name=button.dataset.project;
      if(projectGroups().some(item=>item.key===name))openProjectByName(name);
      else {go('projects');query=name.toLowerCase();render();}
      break;
    }
    default:return false;
  }
  return true;
}
