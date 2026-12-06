const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const catalog=fs.readFileSync('server/static/locales.js','utf8');
const runtime=fs.readFileSync('server/static/i18n.js','utf8');
function context(saved,query='',blocked=false){
  const store=new Map(saved?[['minerhubx-language',saved]]:[]), session=new Map();
  const picker={value:'',setAttribute(){}};
  const fields=[];
  const sandbox={URL,URLSearchParams,location:{search:query,href:'https://miner.example.com/entry/'+query,replace(url){sandbox.redirect=url;}},
    localStorage:{getItem:key=>{if(blocked)throw Error('blocked');return store.get(key);},setItem:(k,v)=>{if(blocked)throw Error('blocked');store.set(k,v);}},
    sessionStorage:{getItem:k=>session.get(k),setItem:(k,v)=>session.set(k,v),removeItem:k=>session.delete(k)},
    document:{documentElement:{},addEventListener(){},querySelectorAll:s=>s==='[data-language-picker]'?[picker]:s.startsWith('#main input')?fields:[]},
    W:{busy:false,executing:false},loginBusy:false,passkeyLoginBusy:false,S:{tab:'gpus'},
    confirm:()=>true,clearWalletSecret:()=>{sandbox.cleared=true;},toast:msg=>{sandbox.notice=msg;}};
  vm.createContext(sandbox);vm.runInContext(catalog+'\n'+runtime,sandbox);
  return {sandbox,run:code=>vm.runInContext(code,sandbox),store,session,picker,fields};
}
const english=context();
assert.equal(english.run('UI_LANGUAGE'),'en');
assert.equal(english.sandbox.document.documentElement.lang,'en');
assert.equal(context('ru').run('UI_LOCALE'),'ru-RU');
assert.equal(context('zh').sandbox.document.documentElement.lang,'zh-CN');
assert.equal(context('invalid').run('UI_LANGUAGE'),'en');
assert.equal(context(null,'?lang=ru',true).run('UI_LANGUAGE'),'ru');
assert.equal(context(null,'?lang=__proto__').run('UI_LANGUAGE'),'en');
assert.equal(context(null,'',true).run('UI_LANGUAGE'),'en');
assert.equal(context('ru','?lang=zh').run('UI_LANGUAGE'),'zh');
for(const language of ['en','zh','ru']){
  const c=context(language);
  assert.equal(c.run('tr("unknown message {0}",["{1}"])'),'unknown message {1}');
  assert.equal(c.run('tr("{0}秒前",[12])'),{en:'12s ago',zh:'12秒前',ru:'12 с назад'}[language]);
  assert.doesNotMatch(c.run('uiMessage("登录尝试过多，请 90 秒后再试")'),/\{0\}/);
  if(language!=='zh'){
    assert.doesNotMatch(c.run('uiMessage("登录尝试过多，请 90 秒后再试")'),/[\u3400-\u9fff]/);
    assert.match(c.run('uiMessage("登录尝试过多，请 90 秒后再试")'),/90/);
    assert.doesNotMatch(c.run('uiMessage("正在核对历史收付款；导入旧钱包首次扫描可能较久。 已超过 2 分钟没有推进，请检查节点连接和钱包日志。")'),/[\u3400-\u9fff]/);
  }
  c.sandbox.response={error:'密码错误',rigs:[{name:'矿机',notes:'密码错误'}],mnemonic:'sensitive words',summary:{address:'密码错误',amount:'1.00000001',fee_option:'快速'},
    sync_status:{title:'同步完成',detail:'余额和交易记录已更新，可以转账。',stages:[{label:'区块头'}]},
    auto:{runtime:{message:'可用余额尚未达到阈值'}},events:[{msg:'密码错误'}],log:'密码错误'};
  c.run('localizeApiResponse(response,"wallet/status")');
  assert.equal(c.sandbox.response.summary.address,'密码错误');
  assert.equal(c.sandbox.response.summary.fee_option,'快速');
  assert.equal(c.sandbox.response.summary.amount,'1.00000001');
  assert.equal(c.sandbox.response.rigs[0].name,'矿机');
  assert.equal(c.sandbox.response.rigs[0].notes,'密码错误');
  assert.equal(c.sandbox.response.events[0].msg,'密码错误');
  assert.equal(c.sandbox.response.log,'密码错误');
  assert.equal(c.sandbox.response.mnemonic,'sensitive words');
  assert.equal(c.run('uiMessage("Unrecognized RPC diagnostic 123")'),'Unrecognized RPC diagnostic 123');
  if(language!=='zh'){
    assert.doesNotMatch(c.sandbox.response.error,/[\u3400-\u9fff]/);
    assert.doesNotMatch(c.sandbox.response.sync_status.title,/[\u3400-\u9fff]/);
    assert.doesNotMatch(c.sandbox.response.auto.runtime.message,/[\u3400-\u9fff]/);
  }
}
// Every declared UI message has both translations and the same placeholders.
const messages=english.run('UI_MESSAGES');
assert.ok(Object.keys(messages).length>800);
for(const [key,translations]of Object.entries(messages)){
  assert.equal(translations.length,2,key);
  for(const value of translations){
    assert.equal(typeof value,'string',key);
    assert.deepEqual((value.match(/\{\d+\}/g)||[]).sort(),(key.match(/\{\d+\}/g)||[]).sort(),key);
    assert.doesNotMatch(value,/[\u3400-\u9fff]/,key);
  }
}
for(const file of ['index.html','wallet.js','gpus.js']){
  const source=fs.readFileSync('server/static/'+file,'utf8');
  for(const [,quoted]of source.matchAll(/\btr\(("(?:\\.|[^"\\])*")/g)){
    assert.ok(Object.hasOwn(messages,JSON.parse(quoted)),file+': '+quoted);
  }
  if(file==='index.html')for(const [,key]of source.matchAll(/data-i18n(?:-[a-z-]+)?="([^"]*)"/g)) assert.ok(Object.hasOwn(messages,key),key);
}
// Switching is blocked during wallet verification, warns about unsaved form data,
// clears any displayed seed, saves only language/tab and works with blocked storage.
english.run('bindLanguagePickers()');
english.sandbox.W.busy=true;english.picker.value='ru';english.picker.onchange();
assert.equal(english.sandbox.redirect,undefined);
assert.equal(english.picker.value,'en');
english.sandbox.W.busy=false;english.fields.push({type:'text',value:'changed',defaultValue:''});
english.sandbox.confirm=()=>false;english.picker.value='ru';english.picker.onchange();
assert.equal(english.sandbox.redirect,undefined);
english.sandbox.confirm=()=>true;english.picker.value='ru';english.picker.onchange();
assert.equal(english.store.get('minerhubx-language'),'ru');
assert.equal(english.session.get('minerhubx-language-tab'),'gpus');
assert.equal(english.sandbox.cleared,true);
assert.equal(new URL(english.sandbox.redirect).searchParams.get('lang'),'ru');
assert.equal(english.run('restoreLanguageTab()'),'gpus');
assert.equal(english.run('restoreLanguageTab()'),'rigs');
const restricted=context(null,'',true);restricted.run('bindLanguagePickers()');restricted.picker.value='zh';restricted.picker.onchange();
assert.equal(new URL(restricted.sandbox.redirect).searchParams.get('lang'),'zh');

// Render the configured wallet in every language without RPC, keys or funds.
// This catches translated-template errors that catalog-only checks cannot catch.
const main=fs.readFileSync('server/static/index.html','utf8');
for(const language of ['en','zh','ru']){
  const c=context(language);
  Object.assign(c.sandbox,{clearTimeout(){},setInterval(){},supportsPasskeys:()=>true,
    esc:s=>String(s??'').replace(/[&<>"']/g,x=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[x]))});
  c.sandbox.location.origin='https://miner.example.com';
  c.run(main.slice(main.indexOf('function fmtHs('),main.indexOf('const fname =')));
  c.run(fs.readFileSync('server/static/wallet.js','utf8'));
  c.run(`W.data=localizeApiResponse({configured:true,available:true,state:'ready',origin:location.origin,network:'mainnet',balance:'1.00000001',total:'1.50000001',
    sync:{synced:true,connections:3},transactions:[],outgoing:[],trusted:[],login_keys:[],auto:{enabled:false,runtime:{message:'自动转出已关闭'}},
    sync_status:{stage:'synced',title:'同步完成',detail:'余额和交易记录已更新，可以转账。',percent:100,target:12345,connections:3,stages:[{id:'headers',label:'区块头',height:12345,percent:100}]}},'wallet/status');
    W.fees={available:true,stale:false,updated:12345,levels:[{id:'fast',fee_rate:'0.02928028'},{id:'medium',fee_rate:'0.02000001'},{id:'slow',fee_rate:'0.01000000'}]};`);
  const rendered=c.run('vWallet()');
  assert.match(rendered,/1\.00000001/);
  assert.match(rendered,/0\.02928028/);
  assert.match(rendered,/walletSend/);
  assert.match(rendered,/walletAutoThreshold/);
  if(language!=='zh') assert.doesNotMatch(rendered,/[\u3400-\u9fff]/);
}
console.log('i18n checks passed: English default, all catalogs, interpolation, response localization, sensitive-data preservation and safe switching.');
