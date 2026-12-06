const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const html = fs.readFileSync('server/static/index.html', 'utf8');
const controls = {sort:'hs', direction:'desc', query:'', algorithm:'', status:'all'};
const rig = (id, gpus, extra={}) => ({id, name:'Rig '+id, online:true, ip:'192.0.2.'+id,
  stats:{miner:{running:true, hs_total:9000, algo:'pearlhash'}, gpus}, ...extra});
const state = {flights:[{id:7, algorithm:'other'}], rigs:[
  rig('2', [{i:0, name:'RTX 5060 Ti', hs:88e12, power:80}, {i:1, name:'RTX 4090', hs:1e15, power:400}]),
  rig('10', [{i:0, name:'RTX 5060 Ti', hs:'88000000000000', power:'70'}, {i:1, name:'RTX 3060', hs:0, power:40},
    {i:2, name:'RTX 3070', hs:null, power:0}, {i:3, name:'RTX 4060', hs:1, power:null}]),
  rig('offline', [{i:0, name:'RTX 5090', hs:9e18, power:999}], {online:false, last_seen:123}),
  rig('stopped', [{i:0, name:'RTX 5070', hs:8e18, power:20}], {flight_id:7,
    stats:{miner:{running:false, hs_total:8e18},gpus:[{i:0, name:'RTX 5070', hs:8e18, power:20}]}}),
  rig('hot', [], {stats:{temp_hold:true, miner:{running:true, algo:'pearlhash'}, gpus:[{i:0, hs:9e18,power:30}]}}),
  rig('empty', [], {stats:{}}),
]};
const elements = Object.fromEntries(['gpuResults','gpuAlgorithm','gpuSort','gpuDirection','gpuSummary','gpuSearch','gpuStatus'].map(id=>['#'+id,{dataset:{},innerHTML:'',value:'',textContent:''}]));
const sandbox = {
  tr:(key,values=[])=>key.replace(/\{(\d+)\}/g,(m,i)=>i<values.length?String(values[i]):m), UI_LOCALE:"zh-CN", uiMessage:value=>value,S:{st:state, tab:'gpus'}, $:s=>elements[s], STATE_TXT:{off:'离线',stopped:'已停止',hot:'超温停机',mining:'挖矿中',zero:'启动中/零算力'},
  esc:s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c])),
  controls, console};
vm.createContext(sandbox);
vm.runInContext(html.slice(html.indexOf('function fmtHs('), html.indexOf('const fname =')), sandbox);
vm.runInContext(fs.readFileSync('server/static/gpus.js','utf8'), sandbox);
const run = s=>vm.runInContext(s,sandbox);
const plain = s=>JSON.parse(JSON.stringify(run(s)));
run('var rows=collectGpus(S.st)');
assert.equal(run('rows.length'),9);
assert.equal(run('rows.filter(g=>g.index===0).length'),5); // GPU0 on different rigs remains distinct.
for (const bad of [null, undefined, '', '  ', true, {}, NaN, Infinity, -1, 'N/A']) {
  sandbox.value=bad;
  assert.equal(run('gpuMetric(value)'),null);
}
assert.equal(run('gpuMetric("0")'),0);
assert.equal(run('rows[2].efficiency'),88e12/70);
assert.equal(run('rows[3].efficiency'),0);
assert.equal(run('rows[4].efficiency'),null); // Power zero is not infinite efficiency.
assert.equal(run('rows[5].efficiency'),null);
assert.equal(run('rows[6].hs'),null); // Offline readings must never win a live ranking.
assert.equal(run('rows[6].power'),null);
assert.equal(run('rows[7].hs'),null);
assert.equal(run('rows[7].power'),20); // Stopped rigs can report real idle power.
assert.equal(run('rows[7].algorithm'),'other');
assert.equal(run('rows[8].hs'),null);
assert.deepEqual(plain('selectGpus(rows,controls).slice(0,3).map(g=>[g.rigId,g.index])'),[['2',1],['2',0],['10',0]]);
controls.direction='asc';
assert.deepEqual(plain('selectGpus(rows,controls).slice(0,2).map(g=>g.hs)'),[0,1]);
assert.equal(run('selectGpus(rows,controls).at(-1).hs'),null);
controls.sort='efficiency'; controls.direction='desc';
assert.equal(run('selectGpus(rows,controls)[0].index'),1);
controls.direction='asc';
assert.equal(run('selectGpus(rows,controls)[0].efficiency'),0);
assert.equal(run('selectGpus(rows,controls).at(-1).efficiency'),null);
controls.sort='power';
assert.deepEqual(plain('selectGpus(rows,controls).slice(0,3).map(g=>g.power)'),[0,20,30]);
controls.direction='desc';
assert.equal(run('selectGpus(rows,controls)[0].power'),400);
controls.sort='name'; controls.direction='asc';
assert.equal(run('selectGpus(rows.filter(g=>g.name.startsWith("RTX")),controls)[0].name'),'RTX 3060');
assert.equal(run('GPU_COLLATOR.compare("GPU 2","GPU 10")'),-1);
controls.query='RIG 10';
assert.equal(run('selectGpus(rows,controls).length'),4);
controls.query='192.0.2.2';
assert.equal(run('selectGpus(rows,controls).length'),2);
controls.query='GPU1';
assert.equal(run('selectGpus(rows,controls).length'),2);
controls.query=''; controls.algorithm='other';
assert.equal(run('selectGpus(rows,controls).length'),1);
controls.algorithm=''; controls.status='offline';
assert.equal(run('selectGpus(rows,controls)[0].rigId'),'offline');
controls.status='online';
assert.equal(run('selectGpus(rows,controls).length'),8);

// Real HTML rendering: missing values, offline guidance, escaped metadata and accessible sorting.
const rendered=run('vGpuRows(rows)');
assert.match(rendered,/1\.00 PH\/s/);
assert.match(rendered,/1\.10 TH\/W/);
assert.match(rendered,/最后上报/);
assert.doesNotMatch(rendered,/Infinity|NaN|undefined/);
assert.match(rendered,/aria-sort="descending"/);
sandbox.untrusted={name:'<img src=x onerror=alert(1)>',rigId:'" onclick=alert(1)',rigName:'<script>',algorithm:'<b>'};
assert.match(run('vGpuRows([{...rows[0],...untrusted}])'),/&lt;img/);
assert.match(run('vGpuRows([{...rows[0],...untrusted}])'),/data-gpu-rig="&quot; onclick=alert\(1\)"/);
assert.doesNotMatch(run('vGpuRows([{...rows[0],name:"<script>",rigName:"<script>",algorithm:"<script>"}])'),/<script>/);

// Polling updates measurements without replacing the focused search control or resetting sort/filter state.
run('bindGpuList();setGpuSort("power");setGpuSort("power",true)');
assert.equal(run('GPU_LIST.direction'),'asc');
elements['#gpuSearch'].value='RTX 5060';
elements['#gpuSearch'].oninput({target:elements['#gpuSearch']});
const search=elements['#gpuSearch'];
run('S.st.rigs[0].stats.gpus[0].power=65;refreshGpuList()');
assert.equal(elements['#gpuSearch'],search);
assert.equal(search.value,'RTX 5060');
assert.equal(run('GPU_LIST.sort'),'power');
assert.equal(run('GPU_LIST.direction'),'asc');
assert.equal(run('GPU_LIST.query'),'RTX 5060');
assert.match(elements['#gpuResults'].innerHTML,/65 W/);
assert.match(elements['#gpuSummary'].innerHTML,/<b>2<\/b> \/ 9/);
run('GPU_LIST.query="no match";refreshGpuList()');
assert.match(elements['#gpuResults'].innerHTML,/清除筛选/);
run('S.st={rigs:[]};refreshGpuList()');
assert.match(elements['#gpuResults'].innerHTML,/暂无显卡数据/);
for (const [, code] of html.matchAll(/<script\b[^>]*>([\s\S]*?)<\/script>/g)) new vm.Script(code);
console.log('GPU list checks passed: cross-rig data, raw numeric sorting, missing/zero/stale values, filters, safe rendering and polling.');
