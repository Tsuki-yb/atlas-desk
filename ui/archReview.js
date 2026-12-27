/* Archive review is rendered inside the existing preflight dialog. */
const ArchReview = (() => {
  const status = {selected:'已选', omitted:'未纳入', missing:'缺失', unavailable:'不可访问',
    offline:'磁盘不在线', included:'已纳入', available:'本机可用'};
  const kind = {code:'工程', work:'过程', out:'交付', asset:'资源'};
  const badge = value => `<span class="ar-status ar-${esc(value)}">${esc(status[value] || value)}</span>`;
  const list = (title, rows, render, open=false) => rows.length ?
    `<details class="ar-list" ${open?'open':''}><summary>${esc(title)} · ${format(rows.length)}</summary>
      <div class="ar-scroll">${rows.slice(0,100).map(render).join('')}
      ${rows.length>100?`<small>展示前 100 项，完整归属清单随快照保存。</small>`:''}</div></details>` : '';
  const item = (name, note, state) => `<div class="ar-item"><div><b>${esc(name)}</b>
    <small>${esc(note || '')}</small></div>${badge(state)}</div>`;
  function render(preview) {
    const r = preview.review;
    if (!r) return '';
    return `<section class="ar-review">
      <h4>归档完整性检查</h4>
      <div class="ar-estimate"><span>快照原始大小 <b>${size(preview.size)}</b></span>
        <span>空间预留估算 <b>${size(r.estimatedBytes)}</b></span>
        <span>继承文件 <b>${format(r.inherited)}</b></span></div>
      ${preview.free<r.estimatedBytes?'<p class="warn">空间预留不足，请更换归档位置。</p>':''}
      ${list('项目范围',r.scope,x=>item(x.path,[kind[x.kind],x.owner,x.default?'':'默认排除'].filter(Boolean).join(' · '),x.status),true)}
      ${list('验收产物',r.artifacts,x=>item(x.path,x.title,x.status),true)}
      ${list('资源归属',r.ownership,x=>item(x.path,[x.owner||'未登记归属',x.shared.length?'共享给 '+x.shared.join('、'):'',x.source?'引用自 '+x.source:''].filter(Boolean).join(' · '),x.included?'included':'omitted'))}
      ${list('工具及环境依赖',r.tools,x=>item(x.name,x.source,x.status),true)}
      ${list('外部路径依赖',r.external,x=>item(x.path,x.source,x.status),true)}
      <small>工具和外部路径仅记录本机可用性，未打包的依赖需要在还原环境另行准备。相对引用与工具检测为静态线索，可能存在未发现的依赖。${r.scanLimited?' 部分引用未扫描。':''}</small>
      <small>${esc(r.exclusions)}</small>
      <details><summary>核验与还原</summary><p>写入后逐文件核对 SHA-256，检查整个增量链与当前源文件。还原时以清单中的原相对路径为准，将 workspace/ 和 resources/ 下的条目映射至工作区根目录。</p>
      <small>原工作区 ${esc(r.restoredRoot)}。增量快照需保留同目录基包。</small></details>
      </section>`;
  }
  function history(record) {
    const v = record.verification;
    return v ? `<small class="ar-verified">SHA-256 已核验 · ${format(v.count)} 项 · ${date(v.time,true)}</small>` :
      '<small>历史快照 · 可手动重新核验</small>';
  }
  return {render, history};
})();
