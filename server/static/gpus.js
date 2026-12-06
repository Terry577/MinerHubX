'use strict';

// Keep controls across polling and tab changes; only the results are redrawn.
const GPU_LIST = {sort:'hs', direction:'desc', query:'', algorithm:'', status:'all'};
const GPU_COLLATOR = new Intl.Collator('zh-CN', {numeric:true, sensitivity:'base'});
const GPU_SORTS = {hs:'算力', name:'名称', power:'功耗', efficiency:'能效'};

function gpuMetric(value){
  if(typeof value!=='number' && typeof value!=='string') return null;
  if(typeof value==='string' && !value.trim()) return null;
  const n=Number(value);
  return Number.isFinite(n) && n>=0 ? n : null;
}

function collectGpus(st){
  const flights=new Map((st?.flights||[]).map(f=>[f.id,f]));
  return (st?.rigs||[]).flatMap(r=>{
    const stats=r.stats||{}, miner=stats.miner||{}, online=!!r.online;
    const running=online && !!miner.running && !stats.temp_hold;
    const status=!online?'off':stats.temp_hold?'hot':!miner.running?'stopped':Number(miner.hs_total)>0?'mining':'zero';
    const algorithm=String(miner.algo||flights.get(r.flight_id)?.algorithm||'未知算法');
    return (Array.isArray(stats.gpus)?stats.gpus:[]).filter(g=>g && typeof g==='object').map((g,index)=>{
      const hs=running?gpuMetric(g.hs):null, power=online?gpuMetric(g.power):null;
      return {rigId:String(r.id), rigName:String(r.name||r.id), ip:String(r.ip||''),
        index:gpuMetric(g.i)??index, name:String(g.name||'未知显卡'), algorithm, online, status,
        lastSeen:r.last_seen, hs, power, temp:online?gpuMetric(g.temp):null,
        efficiency:hs!==null && power>0 && Number.isFinite(hs/power)?hs/power:null};
    });
  });
}

function selectGpus(rows, controls=GPU_LIST){
  const query=controls.query.trim().toLocaleLowerCase();
  const filtered=rows.filter(g=>(!controls.algorithm || g.algorithm===controls.algorithm)
    && (controls.status==='all' || (controls.status==='online'?g.online:!g.online))
    && (!query || [g.name,g.rigName,g.rigId,g.ip,'GPU'+g.index].some(s=>s.toLocaleLowerCase().includes(query))));
  const key=Object.hasOwn(GPU_SORTS,controls.sort)?controls.sort:'hs';
  const sign=controls.direction==='asc'?1:-1;
  return filtered.sort((a,b)=>{
    const av=a[key], bv=b[key];
    // Unknown readings stay below real measurements in either direction. Zero is real.
    if(av===null && bv!==null) return 1;
    if(bv===null && av!==null) return -1;
    const primary=key==='name'?GPU_COLLATOR.compare(av,bv):av===null?0:av-bv;
    return primary*sign || GPU_COLLATOR.compare(a.rigName,b.rigName)
      || GPU_COLLATOR.compare(a.rigId,b.rigId) || a.index-b.index;
  });
}

function gpuDirectionText(){
  return GPU_LIST.sort==='name' ? (GPU_LIST.direction==='asc'?'名称 A → Z':'名称 Z → A')
    : GPU_LIST.direction==='asc'?'低 → 高':'高 → 低';
}

function gpuAlgorithmOptions(rows){
  const values=[...new Set(rows.map(g=>g.algorithm).concat(GPU_LIST.algorithm||[]))].sort(GPU_COLLATOR.compare);
  return '<option value="">全部算法</option>'+values.map(a=>`<option value="${esc(a)}" ${GPU_LIST.algorithm===a?'selected':''}>${esc(a)}</option>`).join('');
}

function vGpuList(){
  return `<section class="gpu-list" aria-labelledby="gpuListTitle">
    <div class="toolbar"><h2 id="gpuListTitle">GPU 列表</h2><span class="muted">全矿场显卡 · 自动刷新</span></div>
    <div class="gpu-controls card">
      <label class="gpu-search">搜索显卡 / 矿机<input id="gpuSearch" type="search" placeholder="显卡名称、矿机名称、IP 或 GPU 编号" value="${esc(GPU_LIST.query)}"></label>
      <label>算法<select id="gpuAlgorithm">${gpuAlgorithmOptions(collectGpus(S.st))}</select></label>
      <label>矿机状态<select id="gpuStatus">${[['all','全部矿机'],['online','在线矿机'],['offline','离线矿机']].map(([v,n])=>`<option value="${v}" ${v===GPU_LIST.status?'selected':''}>${n}</option>`).join('')}</select></label>
      <label>排序依据<select id="gpuSort">${Object.entries(GPU_SORTS).map(([v,n])=>`<option value="${v}" ${v===GPU_LIST.sort?'selected':''}>${n}</option>`).join('')}</select></label>
      <button type="button" class="btn" id="gpuDirection" aria-label="切换排序方向">${gpuDirectionText()}</button>
    </div>
    <div id="gpuSummary" class="gpu-summary"></div>
    <p class="gpu-help muted">点击列标题或使用排序选项切换排名。能效 = 算力 ÷ 显卡功耗，数值越高越省电；不同算法请分别比较。</p>
    <div id="gpuResults"></div>
  </section>`;
}

function gpuSortHead(key){
  const active=GPU_LIST.sort===key, ascending=GPU_LIST.direction==='asc';
  return `<th scope="col" aria-sort="${active?(ascending?'ascending':'descending'):'none'}"><button type="button" data-gpu-sort="${key}" class="gpu-sort ${active?'active':''}" title="按${GPU_SORTS[key]}排序">${GPU_SORTS[key]} <span aria-hidden="true">${active?(ascending?'↑':'↓'):'↕'}</span></button></th>`;
}

function vGpuRows(rows){
  return `<div class="tbl gpu-table"><table aria-label="全矿场 GPU 排名"><thead><tr>
    ${gpuSortHead('name')}<th scope="col">所属矿机</th><th scope="col">算法</th>${gpuSortHead('hs')}${gpuSortHead('power')}${gpuSortHead('efficiency')}<th scope="col">温度</th><th scope="col">状态</th>
    </tr></thead><tbody>${rows.map((g,i)=>`<tr class="${g.online?'':'gpu-offline'}">
      <td data-label="显卡" class="gpu-model"><span class="gpu-rank">${i+1}</span><div><strong>${esc(g.name)}</strong><small class="muted">GPU${g.index}</small></div></td>
      <td data-label="所属矿机" class="gpu-owner"><button type="button" class="gpu-rig-link" data-gpu-rig="${esc(g.rigId)}" title="打开矿机详情">${esc(g.rigName)}</button><small class="muted">${esc(g.ip||'—')}</small></td>
      <td data-label="算法"><span class="tag algo">${esc(g.algorithm)}</span></td>
      <td data-label="算力" class="gpu-hash">${fmtHs(g.hs)}</td>
      <td data-label="功耗">${g.power===null?'—':n0(g.power,' W')}</td>
      <td data-label="能效">${g.efficiency===null?'—':fmtHs(g.efficiency).replace('/s','/W')}</td>
      <td data-label="温度" class="${g.temp===null?'muted':tcls(g.temp)}">${g.temp===null?'—':n0(g.temp,'°C')}</td>
      <td data-label="状态"><span class="${g.status==='mining'?'ok':g.status==='hot'?'bad':'muted'}">${STATE_TXT[g.status]}</span>${!g.online?`<small class="muted">最后上报 ${esc(g.lastSeen?ago(g.lastSeen):'未知')}</small>`:''}</td>
    </tr>`).join('')}</tbody></table></div>`;
}

function refreshGpuList(){
  if(S.tab!=='gpus' || !$('#gpuResults')) return;
  const rows=collectGpus(S.st), visible=selectGpus(rows), online=visible.filter(g=>g.online);
  const measured=online.filter(g=>g.power!==null), watts=measured.reduce((sum,g)=>sum+g.power,0);
  const options=gpuAlgorithmOptions(rows), algo=$('#gpuAlgorithm');
  // Do not rebuild inputs on refresh: typing, focus and selection survive polling.
  if(algo.dataset.options!==options){algo.innerHTML=options;algo.dataset.options=options;}
  $('#gpuSort').value=GPU_LIST.sort;
  $('#gpuDirection').textContent=gpuDirectionText();
  $('#gpuSummary').innerHTML=`<span>显示 <b>${visible.length}</b> / ${rows.length} 张显卡</span><span>筛选内在线 <b>${online.length}</b> 张</span><span>筛选内 GPU 功耗 <b>${measured.length?(watts/1000).toFixed(2)+' kW':'—'}</b>${measured.length<online.length?'（部分未上报）':''}</span>`;
  $('#gpuResults').innerHTML=visible.length?vGpuRows(visible):rows.length
    ?'<div class="card empty">没有符合条件的显卡<br><button class="btn" data-gpu-reset>清除筛选</button></div>'
    :'<div class="card empty">暂无显卡数据，矿机接入并上报后会显示在这里。<br><button class="btn" data-gpu-setup>查看矿机接入方式</button></div>';
}

function setGpuSort(key, toggle=false){
  if(!Object.hasOwn(GPU_SORTS,key)) return;
  GPU_LIST.direction=toggle && GPU_LIST.sort===key?(GPU_LIST.direction==='asc'?'desc':'asc'):key==='name'?'asc':'desc';
  GPU_LIST.sort=key;
  refreshGpuList();
}

function bindGpuList(){
  $('#gpuSearch').oninput=e=>{GPU_LIST.query=e.target.value;refreshGpuList();};
  $('#gpuAlgorithm').onchange=e=>{GPU_LIST.algorithm=e.target.value;refreshGpuList();};
  $('#gpuStatus').onchange=e=>{GPU_LIST.status=e.target.value;refreshGpuList();};
  $('#gpuSort').onchange=e=>setGpuSort(e.target.value);
  $('#gpuDirection').onclick=()=>setGpuSort(GPU_LIST.sort,true);
  $('#gpuResults').onclick=e=>{
    const sort=e.target.closest('[data-gpu-sort]'), rig=e.target.closest('[data-gpu-rig]');
    if(sort) setGpuSort(sort.dataset.gpuSort,true);
    else if(rig) openRig(rig.dataset.gpuRig);
    else if(e.target.closest('[data-gpu-setup]')) goTab('settings');
    else if(e.target.closest('[data-gpu-reset]')){
      GPU_LIST.query='';GPU_LIST.algorithm='';GPU_LIST.status='all';
      $('#gpuSearch').value='';$('#gpuStatus').value='all';refreshGpuList();
    }
  };
  refreshGpuList();
}
