'use strict';
const W = {data:null, loading:false, busy:false, executing:false, secretTimer:null, request:0};
const WALLET_NOTICE='本钱包仅建议临时存放 PRL，请及时转出，不建议长期存放。';
const WALLET_ACTION={create:'创建临时钱包',import:'导入临时钱包',resume:'继续初始化',send:'转出 PRL',seed:'查看助记词',seed_export:'导出助记词',address:'生成收款地址',trust_add:'授予钱包授权',trust_remove:'撤销钱包授权',recover:'恢复钱包授权'};
const WALLET_STATUS={failed:'未完成／已取消',executing:'正在处理',unknown:'结果待核实',sent:'已提交，等待确认',complete:'已完成'};

function clearWalletSecret(){
  clearTimeout(W.secretTimer); W.secretTimer=null;
  const seed=document.getElementById('walletSeed');
  if(seed) seed.textContent='助记词已隐藏，请重新授权查看。';
}
function walletModalClosed(){ clearWalletSecret(); if(!W.executing) W.busy=false; }
document.addEventListener('visibilitychange',()=>{ if(document.hidden) clearWalletSecret(); });

function walletReady(){
  const d=W.data;
  return d&&supportsPasskeys()&&!d.authorization_error&&d.origin===location.origin;
}
function walletMetrics(){
  const d=W.data;
  return `<div class="wallet-metrics"><div class="card"><label class="muted">可转出余额（默认账户）</label><div class="farm-metric">${esc(d.balance??'—')} <small>PRL</small></div></div>
    <div class="card"><label class="muted">含未确认余额</label><div class="farm-metric power">${esc(d.total??'—')} <small>PRL</small></div></div>
    <div class="card"><label class="muted">钱包同步</label><h2 style="margin-top:10px">${d.sync?.synced?'已同步':d.state==='initializing'?'初始化未完成':'同步中 / 等待连接'}</h2><p class="muted">区块 ${esc(d.sync?.block_height??d.sync?.blockheight??'—')} · ${d.locked===true?'签名已锁定':'签名状态待确认'}</p></div></div>`;
}
function walletReceive(){
  const d=W.data;
  return `<div class="wallet-receive">${d.qr?`<img class="wallet-qr" src="${esc(d.qr)}" alt="PRL 收款地址二维码">`:''}
    <div style="min-width:0;flex:1"><p class="muted">仅向此地址转入 ${esc(d.network)} 网络的 PRL</p><div class="preview wallet-address">${esc(d.address||'等待钱包初始化完成')}</div>
    <div class="toolbar" style="margin-top:12px"><button class="btn" onclick="copyWalletAddress()" ${d.address?'':'disabled'}>复制地址</button><button class="btn" onclick="walletAction('address')" ${walletReady()&&d.state==='ready'?'':'disabled'}>新收款地址</button></div></div></div>`;
}
function walletTransactions(){
  const transactions=W.data.transactions||[];
  const names={send:'转出',recv:'收款',immature:'挖矿待成熟',generate:'挖矿收入'};
  return `<table><tr><th>时间</th><th>类型</th><th>金额 PRL</th><th>确认数</th><th>地址 / 交易编号</th></tr>${transactions.map(tx=>`<tr>
    <td>${tx.time?esc(tm(tx.time)):'—'}</td><td>${esc(names[tx.category]||tx.category)}</td><td class="mono">${esc(tx.amount)}</td><td>${esc(tx.confirmations??0)}</td>
    <td class="wallet-txid"><div>${esc(tx.address||'')}</div><small>${esc(tx.txid||'')}</small></td></tr>`).join('')||'<tr><td colspan="5" class="muted">暂无记录；未同步完成时不会显示全部余额与历史。</td></tr>'}</table>`;
}
function walletOutgoing(){
  const rows=W.data.outgoing||[];
  return rows.length?`<table><tr><th>时间</th><th>状态</th><th>金额 PRL</th><th>收款地址 / 交易编号</th></tr>${rows.map(row=>`<tr><td>${esc(tm(row.created))}</td>
    <td class="${row.status==='unknown'?'warn':''}">${esc(WALLET_STATUS[row.status]||row.status)}</td><td class="mono">${esc(row.amount)}</td>
    <td class="wallet-txid"><div>${esc(row.address)}</div><small>${esc(row.txid||'未取得交易编号')}</small></td></tr>`).join('')}</table>`:'<p class="muted" style="padding:12px">暂无转出操作。</p>';
}
function walletTrust(){
  const d=W.data, trusted=d.trusted||[];
  const candidates=(d.login_keys||[]).filter(k=>!k.wallet_authorized);
  return `<p class="muted">钱包授权名单独立于后台登录。新增登录 Passkey 不会自动获得转账或助记词访问权。</p>
    ${trusted.map(key=>`<div class="passkey-entry"><div><b>${esc(key.name)}</b><small>${esc(key.rp_id)}</small></div>
      <button class="btn sm danger" data-wallet-remove="${esc(key.id)}" ${trusted.length>1&&walletReady()?'':'disabled'}>撤销钱包授权</button></div>`).join('')}
    <div class="f" style="margin-top:14px"><label for="walletTrustTarget">从登录 Passkey 中选择新授权设备</label>
      <select id="walletTrustTarget"><option value="">请选择</option>${candidates.map(key=>`<option value="${esc(key.id)}">${esc(key.name)} · ${esc(key.rp_id)}</option>`).join('')}</select></div>
    <button class="btn" onclick="walletAddTrust()" ${candidates.length&&walletReady()?'':'disabled'}>用已有钱包 Passkey 确认授权</button>
    <details style="margin-top:18px"><summary>设备丢失／更换域名：通过离线助记词恢复授权</summary>
      <p class="muted">先在设置中绑定新的登录 Passkey，再输入本钱包的离线助记词。恢复时需用新设备完成 Passkey 验证，原有钱包授权设备会撤销，钱包与余额保留。</p>
      <textarea id="walletRecovery" rows="3" autocomplete="off" autocapitalize="off" spellcheck="false" placeholder="本钱包的英文 BIP39 助记词"></textarea>
      <button class="btn danger" style="margin-top:10px" onclick="walletRecover()" ${walletReady()?'':'disabled'}>用离线助记词恢复授权</button></details>`;
}
function vWallet(){
  const d=W.data;
  const header=`<div class="note wallet-notice">${WALLET_NOTICE}</div><div class="toolbar"><h2>Pearl 临时钱包</h2>${d?.network?`<span class="tag algo">${esc(d.network)}</span>`:''}<span class="sp"></span><button class="btn" onclick="loadWallet(true)">刷新钱包</button></div>`;
  if(!d) return header+'<div id="walletLoad" class="card empty">正在读取钱包状态…</div>';
  const reason=d.authorization_error||(supportsPasskeys()?(d.origin!==location.origin?'请通过 '+(d.origin||'设置中的 HTTPS 域名')+' 访问，以使用钱包授权。':''):'钱包敏感操作需要支持 Passkey 的浏览器和 HTTPS 域名。');
  if(!d.configured) return header+`<div class="card"><h2>创建或导入 PRL 钱包</h2><p class="muted">由官方 Oyster 负责同步与签名；首次使用需先在设置中绑定 Passkey。英文 BIP39 默认账户，不支持额外 BIP39 口令。</p>
    ${!d.available?'<div class="note">Oyster 尚未安装，请重新运行面板安装脚本。</div>':''}${reason?`<div class="note">${esc(reason)}</div>`:''}
    <div class="f"><label for="walletNetwork">网络（创建后不能在此切换）</label><select id="walletNetwork"><option value="mainnet">Mainnet · 主网 PRL</option><option value="testnet">Testnet · 测试网络</option></select></div>
    <button class="btn primary" onclick="walletInitialize(false)" ${d.available&&walletReady()?'':'disabled'}>创建临时钱包 · Passkey 授权</button>
    <hr style="border:0;border-top:1px solid var(--line);margin:20px 0"><div class="f"><label for="walletImport">已有钱包的英文助记词（导入时将从头扫描，可能需要较长时间）</label>
      <textarea id="walletImport" rows="3" autocomplete="off" autocapitalize="off" spellcheck="false" placeholder="12 / 15 / 18 / 21 / 24 个单词"></textarea></div>
    <button class="btn" onclick="walletInitialize(true)" ${d.available&&walletReady()?'':'disabled'}>导入钱包 · Passkey 授权</button></div>`;
  const canSend=walletReady()&&d.state==='ready'&&d.sync?.synced&&!d.blocked&&!d.error;
  return header+`${reason?`<div class="note">${esc(reason)}</div>`:''}<div id="walletError">${d.error?`<div class="note">${esc(d.error)}</div>`:''}</div>
    ${d.state!=='ready'?'<div class="note">钱包种子已加密保存，初始化尚未完成。请勿重新创建或删除钱包目录。<button class="btn" onclick="walletAction(\'resume\')">继续初始化 · Passkey 授权</button></div>':''}
    <div id="walletMetrics">${walletMetrics()}</div><div class="grid2" style="margin-top:14px">
    <div class="card"><h2>收款</h2><div id="walletReceive">${walletReceive()}</div></div>
    <div class="card"><h2>转出 PRL</h2><div id="walletBlocked" class="login-hint warn">${d.blocked?'有转账结果待核实，已锁定后续转出。请刷新并核实交易记录，禁止重复发送。':''}</div>
      <div class="f"><label for="walletTo">收款地址</label><input id="walletTo" class="mono" autocomplete="off" placeholder="当前网络的完整 PRL 地址"></div>
      <div class="frow"><div class="f"><label for="walletAmount">转出金额 PRL（最多 8 位小数）</label><input id="walletAmount" inputmode="decimal" autocomplete="off" placeholder="0.00000000"></div>
      <div class="f"><label for="walletFee">手续费率 PRL/kB</label><input id="walletFee" inputmode="decimal" value="0.00001000" autocomplete="off"></div></div>
      <p class="muted" style="font-size:12px">手续费按实际交易大小计算，额外从余额扣除；此处是费率，不是固定总手续费。每笔转账都需重新验证 Passkey。</p>
      <button class="btn primary" id="walletSend" onclick="walletSend()" ${canSend?'':'disabled'}>核对转账并使用 Passkey 授权</button></div>
    <div class="card"><h2>助记词备份</h2><p class="muted">助记词加密保存在服务器独立钱包目录。查看后 30 秒自动隐藏，切换页面或离开标签页会立即隐藏。</p>
      <div class="toolbar"><button class="btn" onclick="walletAction('seed')" ${walletReady()?'':'disabled'}>Passkey 验证后查看</button>
      <button class="btn" onclick="walletAction('seed_export')" ${walletReady()?'':'disabled'}>Passkey 验证后导出</button></div></div>
    <div class="card"><h2>钱包授权设备</h2>${walletTrust()}</div></div>
    <div class="toolbar" style="margin-top:20px"><h2>链上交易记录</h2><span class="muted">最近 100 条 · 提交不等于已确认</span></div><div class="tbl" id="walletTransactions">${walletTransactions()}</div>
    <h2 style="margin:20px 0 10px">面板转出记录</h2><div class="tbl" id="walletOutgoing">${walletOutgoing()}</div>`;
}
function bindWallet(){
  $$('[data-wallet-remove]').forEach(button=>button.onclick=()=>walletAction('trust_remove',{credential_id:button.dataset.walletRemove}));
}
async function loadWallet(force=false){
  if(W.loading||W.busy) return;
  W.loading=true; const request=++W.request, previous=W.data;
  try{
    const data=await api('wallet/status'); if(request!==W.request) return; W.data=data;
    if(S.tab!=='wallet') return;
    if(force||!previous||previous.configured!==data.configured||previous.state!==data.state){ $('#main').innerHTML=vWallet(); bindWallet(); }
    else{
      for(const [id,html] of [['walletMetrics',walletMetrics],['walletReceive',walletReceive],['walletTransactions',walletTransactions],['walletOutgoing',walletOutgoing]]) if($('#'+id)) $('#'+id).innerHTML=html();
      if($('#walletError')) $('#walletError').innerHTML=data.error?`<div class="note">${esc(data.error)}</div>`:'';
      if($('#walletBlocked')) $('#walletBlocked').textContent=data.blocked?'有转账结果待核实，已锁定后续转出。请刷新并核实交易记录，禁止重复发送。':'';
      if($('#walletSend')) $('#walletSend').disabled=!walletReady()||!data.sync?.synced||data.blocked||!!data.error;
    }
  }catch(e){ if(S.tab==='wallet'){ if($('#walletLoad')) $('#walletLoad').textContent=e.message; else toast(e.message,'err'); } }
  finally{ W.loading=false; }
}
function walletInitialize(importing){
  const network=$('#walletNetwork').value, phrase=importing?$('#walletImport').value:'';
  if(importing&&!phrase.trim()) return toast('请填写有效助记词','err');
  if($('#walletImport')) $('#walletImport').value='';
  walletAction(importing?'import':'create',{network,mnemonic:phrase});
}
function walletSend(){ walletAction('send',{address:$('#walletTo').value.trim(),amount:$('#walletAmount').value.trim(),fee_rate:$('#walletFee').value.trim()}); }
function walletAddTrust(){ const id=$('#walletTrustTarget').value; if(!id) return toast('请选择登录 Passkey','err'); walletAction('trust_add',{credential_id:id}); }
function walletRecover(){ const mnemonic=$('#walletRecovery').value; $('#walletRecovery').value=''; if(!mnemonic.trim()) return toast('请填写离线备份的助记词','err'); walletAction('recover',{mnemonic}); }
async function copyWalletAddress(){ try{ await navigator.clipboard.writeText(W.data.address); toast('收款地址已复制','okk'); }catch(e){ toast('复制失败，请手动选择完整地址复制','err'); } }

async function walletAction(action,payload={}){
  if(W.busy) return;
  W.busy=true;
  try{
    const data=await api('wallet/prepare',{action,...payload}), summary=data.summary;
    const labels={network:'网络',address:'收款地址',amount:'金额 PRL',fee_rate:'手续费率 PRL/kB',name:'设备名称'};
    const details=Object.entries(labels).filter(([key])=>summary[key]!==undefined).map(([key,label])=>`<div><label>${label}</label><span class="mono" style="overflow-wrap:anywhere;white-space:normal">${esc(summary[key])}</span></div>`).join('');
    openModal(WALLET_ACTION[action]||'钱包授权',`<div class="note">${WALLET_NOTICE}</div><div class="kv">${details}</div>
      ${action==='send'?'<p>请核对完整地址、金额与费率。手续费另计，实际按交易大小计算。签名提交后无法撤回；结果不明确时不会自动重发。</p>':''}
      ${action==='seed_export'?'<p>导出文件包含明文助记词，请在自己的设备上保存。</p>':''}
      ${action==='recover'?'<p>恢复将撤销原有钱包授权，只保留本次验证的 Passkey。钱包和余额不会被覆盖。</p>':''}
      <p class="muted">这次 Passkey 授权仅用于上述操作，2 分钟内有效。30 天登录状态不代替钱包授权。</p>`,async()=>{
        W.executing=true;
        try{
          const credential=await navigator.credentials.get({publicKey:passkeyOptions(data.options,false)});
          const result=await api('wallet/confirm',{intent_id:data.intent_id,credential:passkeyResponse(credential)});
          if($('#login').classList.contains('on')){ clearWalletSecret(); return; }
          closeModal();
          if(result.mnemonic){
            if(S.tab!=='wallet'||document.hidden) return;
            if(action==='seed_export'){
              const blob=new Blob(['MinerHubX PRL '+(W.data.network||'')+'\n\n'+result.mnemonic+'\n'],{type:'text/plain;charset=utf-8'});
              const url=URL.createObjectURL(blob), link=document.createElement('a'); link.href=url; link.download='MinerHubX-PRL-mnemonic-backup.txt'; document.body.appendChild(link); link.click(); link.remove(); setTimeout(()=>URL.revokeObjectURL(url),1000);
              toast('助记词备份文件已导出','okk');
            }else{
              openModal('助记词 · 30 秒后隐藏','<p class="muted">离开标签页或关闭窗口会立即隐藏。离线备份可用于恢复钱包授权。</p><pre id="walletSeed" class="preview" style="font-size:16px;user-select:text"></pre>',()=>closeModal(),'关闭');
              $('#walletSeed').textContent=result.mnemonic; W.secretTimer=setTimeout(clearWalletSecret,30000);
            }
          }else toast(result.message||'操作已完成',result.status==='unknown'?'err':'okk');
          W.busy=false; await loadWallet(true);
        }catch(e){ toast(passkeyError(e),'err'); closeModal(); W.busy=false; await loadWallet(true); }
        finally{ W.executing=false; W.busy=false; }
      },'确认并验证 Passkey');
  }catch(e){ W.busy=false; toast(e.message,'err'); }
}
setInterval(()=>{ if(typeof S!=='undefined'&&S.tab==='wallet'&&!document.hidden&&!W.busy&&!$('#login').classList.contains('on')) loadWallet(); },15000);
