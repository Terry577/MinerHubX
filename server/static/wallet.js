'use strict';
const W = {data:null, loading:false, busy:false, executing:false, secretTimer:null, request:0,
  fees:null, feesLoading:false, feeNetwork:null, feeFetched:0, feeLevel:'fast', customFee:'', autoDisabling:false};
const WALLET_NOTICE=tr("本钱包仅建议临时存放 PRL，请及时转出，不建议长期存放。");
const WALLET_ACTION={create:tr("创建临时钱包"),import:tr("导入临时钱包"),resume:tr("继续初始化"),send:tr("转出 PRL"),seed:tr("查看助记词"),seed_export:tr("导出助记词"),address:tr("生成收款地址"),trust_add:tr("授予钱包授权"),trust_remove:tr("撤销钱包授权"),recover:tr("恢复钱包授权"),auto_config:tr("授权自动转出规则")};
const WALLET_STATUS={failed:tr("未完成／已取消"),executing:tr("正在处理"),unknown:tr("结果待核实"),sent:tr("已提交，等待确认"),complete:tr("已完成")};

function clearWalletSecret(){
  clearTimeout(W.secretTimer); W.secretTimer=null;
  const seed=document.getElementById('walletSeed');
  if(seed) seed.textContent=tr("助记词已隐藏，请重新授权查看。");
}
function walletModalClosed(){ clearWalletSecret(); if(!W.executing) W.busy=false; }
document.addEventListener('visibilitychange',()=>{ if(document.hidden) clearWalletSecret(); });

function walletReady(){
  const d=W.data;
  return d&&supportsPasskeys()&&!d.authorization_error&&d.origin===location.origin;
}
function walletMetrics(){
  const d=W.data;
  return `<div class="wallet-metrics"><div class="card"><label class="muted">${d.sync?.synced?tr("可转出余额（默认账户）"):tr("已扫描到的可用余额")}</label><div class="farm-metric">${esc(d.balance??'—')} <small>PRL</small></div>${!d.sync?.synced?`<small class="muted">${tr("同步未完成，余额可能不完整")}</small>`:''}</div>
    <div class="card"><label class="muted">${tr("含未确认余额")}</label><div class="farm-metric power">${esc(d.total??'—')} <small>PRL</small></div></div>
    <div class="card wallet-sync-card">${walletSyncView()}</div></div>`;
}
function walletSyncView(){
  const d=W.data, s=d.sync_status;
  if(!s) return `<label class="muted">${tr("钱包同步")}</label><h2>${d.state==='initializing'?tr("等待完成钱包初始化"):tr("正在读取同步状态")}</h2><p class="muted">${d.error?tr("暂时无法连接钱包进程，请查看上方错误提示。"):tr("初始化完成后会显示节点连接和分阶段同步进度。")}</p>`;
  const known=s.percent!==null, number=value=>Number(value).toLocaleString(UI_LOCALE);
  return `<div class="toolbar"><div><label class="muted">${tr("钱包同步")}</label><h2>${esc(s.title)}</h2></div><span class="sp"></span><b class="wallet-progress-number">${known?esc(s.percent)+'%':s.stage==='connecting'?tr("等待连接"):tr("等待进度")}</b></div>
    <progress class="wallet-progress" max="100" ${known?`value="${esc(s.percent)}"`:''} aria-label="${esc(tr("当前同步阶段进度"))}">${known?esc(s.percent)+'%':tr("暂时无法计算百分比")}</progress>
    <p class="muted">${esc(s.detail)}</p><div class="wallet-sync-meta"><span>${tr("{0} 个网络节点", [esc(s.connections)])}</span><span>${tr("网络高度 {0}", [s.target?esc(number(s.target)):tr("待获取")])}</span><span>${tr("每 15 秒自动更新")}</span></div>
    <div class="wallet-sync-stages">${s.stages.map((stage,i)=>`<div class="${s.stage===stage.id?'current':''}"><b>${i+1}. ${esc(stage.label)}</b><span class="mono">${esc(number(stage.height))} / ${s.target?esc(number(s.target)):'—'}</span><small class="muted">${stage.percent===null?tr("等待网络高度"):esc(stage.percent)+'%'}</small></div>`).join('')}</div>
    <small class="muted">${tr("进度条显示当前阶段；三阶段全部完成后才能转账。")}</small>`;
}
function walletFeeRate(){
  return W.feeLevel==='custom'?W.customFee.trim():(W.fees?.levels||[]).find(level=>level.id===W.feeLevel)?.fee_rate||'';
}
function walletSendReason(){
  const d=W.data;
  if(!walletReady()) return tr("请先通过正确的 HTTPS 域名访问，并绑定钱包 Passkey。");
  if(d.state!=='ready') return tr("请先完成钱包初始化。");
  if(d.error) return tr("钱包暂时不可用，请查看上方错误提示。");
  if(d.blocked) return tr("上一笔转账结果待核实，请先刷新交易记录。");
  if(d.sync?.connections===0) return tr("尚未连接网络节点，连接并同步完成后可转账。");
  if(!d.sync?.synced) return tr("钱包正在同步，完成后可转账。");
  if(W.feeLevel!=='custom'&&(!W.fees?.available||W.fees.stale)) return tr("请等待有效的手续费报价，或在高级选项中使用自定义费率。");
  if(!/^(?:0|[1-9]\d{0,10})(?:\.\d{1,8})?$/.test(walletFeeRate())||Number(walletFeeRate())<=0) return tr("请选择转账速度，或填写并使用有效的自定义费率。");
  return '';
}
function updateWalletSend(){
  if($('#walletSend')) $('#walletSend').disabled=!!walletSendReason();
  if($('#walletSendHint')) $('#walletSendHint').textContent=walletSendReason()||tr("下一步先核对转账信息，再验证 Passkey。");
}
function walletFeeSelector(){
  const levels=W.fees?.levels||[], available=W.fees?.available&&!W.fees.stale;
  const meta=W.fees?.updated?new Date(W.fees.updated*1000).toLocaleTimeString(UI_LOCALE,{hour12:false}):'';
  const same=available&&levels.length===3&&new Set(levels.map(level=>level.fee_rate)).size===1;
  return `<fieldset class="wallet-fee-field"><legend>${tr("转账速度与手续费")}</legend><div class="wallet-fee-options">${[['fast',tr("快速"),1],['medium',tr("标准"),10],['slow',tr("经济"),25]].map(([id,label,blocks])=>{
    const quote=levels.find(level=>level.id===id);
    return `<button type="button" class="wallet-fee-option ${W.feeLevel===id?'selected':''}" aria-pressed="${W.feeLevel===id}" data-wallet-fee="${id}" ${available?'':'disabled'}><b>${label}</b><span>${tr("目标约 {0} 个区块", [blocks])}</span><strong class="mono">${quote?esc(quote.fee_rate):W.feesLoading?tr("获取中…"):tr("暂无报价")}</strong><small>PRL / KB</small></button>`;
  }).join('')}</div><div class="wallet-fee-meta"><small class="muted">${W.fees?.stale&&meta?tr("上次报价已失效，请刷新"):meta?tr("官方网络报价 · ")+esc(meta):W.feesLoading?tr("正在获取官方网络报价"):tr("官方网络报价暂不可用")}</small><button class="btn sm" type="button" onclick="loadWalletFees(true)" ${W.feesLoading?'disabled':''}>${W.feesLoading?tr("获取中…"):tr("刷新报价")}</button></div>
    ${W.fees?.error?`<p class="warn wallet-fee-help">${esc(W.fees.error)}</p>`:''}
    <p class="muted wallet-fee-help">${tr("每 1 KB 交易数据的费用；本笔总手续费由钱包按交易大小计算，另从余额扣除。目标区块数是估计，不保证到账时间。{0}", [same?tr("当前三档网络报价相同。"):''])}</p>
    <details id="walletFeeAdvanced" class="wallet-fee-advanced" ${W.feeLevel==='custom'?'open':''}><summary>${tr("高级：自定义费率")}</summary><div class="f"><label for="walletCustomFee">${tr("每 1 KB 的手续费（PRL）")}</label><input id="walletCustomFee" inputmode="decimal" autocomplete="off" value="${esc(W.customFee)}" placeholder="${esc(tr("填写自定义报价，最多 8 位小数"))}"></div>
      <button class="btn ${W.feeLevel==='custom'?'primary':''}" type="button" onclick="walletCustomFee()">${W.feeLevel==='custom'?tr("已使用自定义费率"):tr("使用自定义费率")}</button></details></fieldset>`;
}
function bindWalletFees(){
  $$('[data-wallet-fee]').forEach(button=>button.onclick=()=>{ W.feeLevel=button.dataset.walletFee; renderWalletFees(); });
  if($('#walletCustomFee')) $('#walletCustomFee').oninput=e=>{ W.customFee=e.target.value; updateWalletSend(); };
}
function renderWalletFees(){
  if(S.tab!=='wallet') return;
  const input=$('#walletCustomFee'), focused=input&&document.activeElement===input;
  const selection=focused?[input.selectionStart,input.selectionEnd]:null, expanded=$('#walletFeeAdvanced')?.open;
  if($('#walletFeeSelector')) $('#walletFeeSelector').innerHTML=walletFeeSelector();
  bindWalletFees(); updateWalletSend();
  updateAutoFeePreview();
  if(expanded&&$('#walletFeeAdvanced')) $('#walletFeeAdvanced').open=true;
  if(focused&&$('#walletCustomFee')){ $('#walletCustomFee').focus({preventScroll:true}); $('#walletCustomFee').setSelectionRange(...selection); }
}
function walletCustomFee(){
  const value=($('#walletCustomFee')?.value||'').trim();
  if(!/^(?:0|[1-9]\d{0,10})(?:\.\d{1,8})?$/.test(value)||Number(value)<=0) return toast(tr("请输入大于零、最多 8 位小数的自定义费率"),'err');
  W.customFee=value; W.feeLevel='custom'; renderWalletFees();
}
async function loadWalletFees(force=false){
  if(W.feesLoading||!W.data?.configured||(!force&&Date.now()-W.feeFetched<60000)) return;
  const network=W.data.network;
  W.feesLoading=true; renderWalletFees();
  try{
    const result=await api('wallet/fees');
    if(W.data?.network===network) W.fees=result;
  }catch(e){ if(W.data?.network===network) W.fees={available:false,levels:[],error:e.message}; }
  finally{ W.feesLoading=false; W.feeFetched=W.data?.network===network?Date.now():0; renderWalletFees(); }
}
function walletReceive(){
  const d=W.data;
  return `<div class="wallet-receive">${d.qr?`<img class="wallet-qr" src="${esc(d.qr)}" alt="${esc(tr("PRL 收款地址二维码"))}">`:''}
    <div style="min-width:0;flex:1"><p class="muted">${tr("仅向此地址转入 {0} 网络的 PRL", [esc(d.network)])}</p><div class="preview wallet-address">${esc(d.address||tr("等待钱包初始化完成"))}</div>
    <div class="toolbar" style="margin-top:12px"><button class="btn" onclick="copyWalletAddress()" ${d.address?'':'disabled'}>${tr("复制地址")}</button><button class="btn" onclick="walletAction('address')" ${walletReady()&&d.state==='ready'?'':'disabled'}>${tr("新收款地址")}</button></div></div></div>`;
}
function walletTransactions(){
  const transactions=W.data.transactions||[];
  const names={send:tr("转出"),recv:tr("收款"),immature:tr("挖矿待成熟"),generate:tr("挖矿收入")};
  return `<table><tr><th>${tr("时间")}</th><th>${tr("类型")}</th><th>${tr("金额 PRL")}</th><th>${tr("确认数")}</th><th>${tr("地址 / 交易编号")}</th></tr>${transactions.map(tx=>`<tr>
    <td>${tx.time?esc(tm(tx.time)):'—'}</td><td>${esc(names[tx.category]||tx.category)}</td><td class="mono">${esc(tx.amount)}</td><td>${esc(tx.confirmations??0)}</td>
    <td class="wallet-txid"><div>${esc(tx.address||'')}</div><small>${esc(tx.txid||'')}</small></td></tr>`).join('')||`<tr><td colspan="5" class="muted">${tr("暂无记录；未同步完成时不会显示全部余额与历史。")}</td></tr>`}</table>`;
}
function walletOutgoing(){
  const rows=W.data.outgoing||[];
  return rows.length?`<table><tr><th>${tr("时间")}</th><th>${tr("方式")}</th><th>${tr("状态")}</th><th>${tr("金额 PRL")}</th><th>${tr("收款地址 / 交易编号")}</th></tr>${rows.map(row=>`<tr><td>${esc(tm(row.created))}</td><td>${row.source==='auto'?tr("自动"):tr("手动")}</td>
    <td class="${row.status==='unknown'?'warn':''}">${esc(WALLET_STATUS[row.status]||row.status)}</td><td class="mono">${esc(row.amount)}</td>
    <td class="wallet-txid"><div>${esc(row.address)}</div><small>${esc(row.txid||tr("未取得交易编号"))}</small></td></tr>`).join('')}</table>`:`<p class="muted" style="padding:12px">${tr("暂无转出操作。")}</p>`;
}
function walletAutoStatus(){
  const rule=W.data.auto||{}, runtime=rule.runtime||{}, names={fast:tr("快速"),medium:tr("标准"),slow:tr("经济")};
  return `<div class="toolbar"><div><h2>${tr("自动转出")}</h2><span class="tag ${rule.enabled?'algo':''}">${rule.enabled?tr("已开启"):tr("已关闭")}</span></div><span class="sp"></span>
    ${rule.enabled?`<button class="btn danger" onclick="disableAutoTransfer()" ${W.autoDisabling?'disabled':''}>${tr("立即关闭")}</button>`:''}</div>
    <p class="${runtime.state==='blocked'?'warn':'muted'}">${esc(runtime.message||(rule.enabled?tr("等待后台检查"):tr("尚未启用自动转出")))}</p>
    ${rule.address?`<div class="wallet-auto-current"><div><label class="muted">${tr("已授权的目标地址")}</label><div class="wallet-address mono">${esc(rule.address)}</div></div>
      <div><label class="muted">${tr("每次转出")}</label><b>${esc(rule.threshold)} PRL</b></div><div><label class="muted">${tr("转账速度")}</label><b>${esc(names[rule.fee_level]||rule.fee_level)}</b></div>
      <div><label class="muted">${tr("授权费率上限")}</label><span>${esc(rule.max_fee_rate)} PRL / KB</span></div></div>`:''}
    <div class="wallet-sync-meta">${runtime.last_checked?`<span>${tr("上次检查 {0}", [esc(tm(runtime.last_checked))])}</span>`:''}${runtime.next_check&&rule.enabled?`<span>${tr("下次检查 {0}", [esc(tm(runtime.next_check))])}</span>`:''}${rule.approved_name?`<span>${tr("授权设备 {0}", [esc(rule.approved_name)])}</span>`:''}</div>
    ${runtime.last_txid?`<small class="muted">${tr("最近自动转账")}</small><div class="wallet-address mono">${esc(runtime.last_txid)}</div>`:''}`;
}
function walletAutoForm(){
  const rule=W.data.auto||{};
  return `<div class="card wallet-auto-card"><div id="walletAutoStatus">${walletAutoStatus()}</div>
    <details class="wallet-auto-edit" ${rule.address?'':'open'}><summary>${tr("编辑自动转出规则")}</summary>
      <p class="muted wallet-fee-help">${tr("余额达到阈值后，每次只转出阈值金额。后台每分钟检查一次，关闭网页也能运行；上一笔至少确认一次后再检查下一笔。")}</p>
      <label class="remember-login"><input id="walletAutoEnabled" type="checkbox" ${rule.enabled?'checked':''} onchange="walletAutoToggle(this)">${tr("启用自动转出（开启需保存并验证）")}</label>
      <div class="wallet-auto-fields"><div class="f"><label for="walletAutoThreshold">${tr("触发阈值／每次转出金额（PRL）")}</label><input id="walletAutoThreshold" inputmode="decimal" autocomplete="off" value="${esc(rule.threshold||'')}" placeholder="${esc(tr("例如 10.00000000"))}"></div>
      <div class="f"><label for="walletAutoSpeed">${tr("自动转账速度")}</label><select id="walletAutoSpeed" onchange="updateAutoFeePreview()">${[['fast',tr("快速 · 目标约 1 个区块")],['medium',tr("标准 · 目标约 10 个区块")],['slow',tr("经济 · 目标约 25 个区块")]].map(([id,label])=>`<option value="${id}" ${rule.fee_level===id?'selected':''}>${label}</option>`).join('')}</select></div></div>
      <div class="f"><label for="walletAutoAddress">${tr("目标钱包／交易所 PRL 充值地址")}</label><input id="walletAutoAddress" class="mono" autocomplete="off" value="${esc(rule.address||'')}" placeholder="${esc(tr("当前网络的完整 PRL 地址"))}"></div>
      <p class="muted wallet-fee-help">${tr("请确认目标支持当前 PRL 网络及充值金额。此功能不支持 Memo / Tag；要求附言的充值地址请勿使用。")}</p>
      <p id="walletAutoFeePreview" class="muted wallet-fee-help"></p>
      <p class="muted wallet-fee-help">${tr("余额还需额外预留 1 KB 报价的手续费；实际费用按交易大小扣除。保存时将锁定当前报价的 3 倍为费率上限，超过后等待回落或重新授权。")}</p>
      <button class="btn primary" onclick="saveAutoTransfer()" ${walletReady()&&W.data.state==='ready'?'':'disabled'}>${tr("保存规则并验证 Passkey")}</button>
      <p class="muted wallet-fee-help">${tr("新地址、阈值和速度只有在保存并通过验证后生效。关闭开关立即停止后续转出，无需 Passkey；已提交的链上交易无法撤回。")}</p></details></div>`;
}
function updateAutoFeePreview(){
  const hint=$('#walletAutoFeePreview'), level=$('#walletAutoSpeed')?.value;
  if(!hint) return;
  const quote=(W.fees?.levels||[]).find(item=>item.id===level);
  hint.textContent=quote&&W.fees.available&&!W.fees.stale?tr("当前参考报价：{0} PRL / KB。保存时会重新核对并展示授权上限。", [quote.fee_rate]):tr("暂未取得有效报价。保存规则前请先刷新手续费报价。");
}
function saveAutoTransfer(){
  const threshold=$('#walletAutoThreshold').value.trim(), address=$('#walletAutoAddress').value.trim();
  if(!/^(?:0|[1-9]\d{0,10})(?:\.\d{1,8})?$/.test(threshold)||Number(threshold)<=0) return toast(tr("请输入大于零、最多 8 位小数的阈值"),'err');
  if(!address) return toast(tr("请输入目标 PRL 地址"),'err');
  walletAction('auto_config',{enabled:$('#walletAutoEnabled').checked,threshold,address,fee_level:$('#walletAutoSpeed').value});
}
async function disableAutoTransfer(){
  if(W.autoDisabling) return;
  W.autoDisabling=true;
  try{
    const result=await api('wallet/auto/disable',{}); W.data.auto=result.auto;
    if($('#walletAutoStatus')) $('#walletAutoStatus').innerHTML=walletAutoStatus();
    if($('#walletAutoEnabled')) $('#walletAutoEnabled').checked=false;
    toast(result.message,'okk');
  }catch(e){ if($('#walletAutoEnabled')) $('#walletAutoEnabled').checked=!!W.data.auto?.enabled; toast(e.message,'err'); }
  finally{ W.autoDisabling=false; }
}
function walletAutoToggle(input){ if(!input.checked&&W.data.auto?.enabled) disableAutoTransfer(); }
function walletTrust(){
  const d=W.data, trusted=d.trusted||[];
  const candidates=(d.login_keys||[]).filter(k=>!k.wallet_authorized);
  return `<p class="muted">${tr("钱包授权名单独立于后台登录。新增登录 Passkey 不会自动获得转账或助记词访问权。")}</p>
    ${trusted.map(key=>`<div class="passkey-entry"><div><b>${esc(key.name)}</b><small>${esc(key.rp_id)}</small></div>
      <button class="btn sm danger" data-wallet-remove="${esc(key.id)}" ${trusted.length>1&&walletReady()?'':'disabled'}>${tr("撤销钱包授权")}</button></div>`).join('')}
    <div class="f" style="margin-top:14px"><label for="walletTrustTarget">${tr("从登录 Passkey 中选择新授权设备")}</label>
      <select id="walletTrustTarget"><option value="">${tr("请选择")}</option>${candidates.map(key=>`<option value="${esc(key.id)}">${esc(key.name)} · ${esc(key.rp_id)}</option>`).join('')}</select></div>
    <button class="btn" onclick="walletAddTrust()" ${candidates.length&&walletReady()?'':'disabled'}>${tr("用已有钱包 Passkey 确认授权")}</button>
    <details style="margin-top:18px"><summary>${tr("设备丢失／更换域名：通过离线助记词恢复授权")}</summary>
      <p class="muted">${tr("先在设置中绑定新的登录 Passkey，再输入本钱包的离线助记词。恢复时需用新设备完成 Passkey 验证，原有钱包授权设备会撤销，钱包与余额保留。")}</p>
      <textarea id="walletRecovery" rows="3" autocomplete="off" autocapitalize="off" spellcheck="false" placeholder="${esc(tr("本钱包的英文 BIP39 助记词"))}"></textarea>
      <button class="btn danger" style="margin-top:10px" onclick="walletRecover()" ${walletReady()?'':'disabled'}>${tr("用离线助记词恢复授权")}</button></details>`;
}
function vWallet(){
  const d=W.data;
  const header=`<div class="note wallet-notice">${WALLET_NOTICE}</div><div class="toolbar"><h2>${tr("Pearl 临时钱包")}</h2>${d?.network?`<span class="tag algo">${esc(d.network)}</span>`:''}<span class="sp"></span><button class="btn" onclick="loadWallet(true)">${tr("刷新钱包")}</button></div>`;
  if(!d) return header+`<div id="walletLoad" class="card empty">${tr("正在读取钱包状态…")}</div>`;
  const reason=d.authorization_error||(supportsPasskeys()?(d.origin!==location.origin?tr("请通过 ")+(d.origin||tr("设置中的 HTTPS 域名"))+tr(" 访问，以使用钱包授权。"):''):tr("钱包敏感操作需要支持 Passkey 的浏览器和 HTTPS 域名。"));
  if(!d.configured) return header+`<div class="card"><h2>${tr("创建或导入 PRL 钱包")}</h2><p class="muted">${tr("由官方 Oyster 负责同步与签名；首次使用需先在设置中绑定 Passkey。英文 BIP39 默认账户，不支持额外 BIP39 口令。")}</p>
    ${!d.available?`<div class="note">${tr("Oyster 尚未安装，请重新运行面板安装脚本。")}</div>`:''}${reason?`<div class="note">${esc(reason)}</div>`:''}
    <div class="f"><label for="walletNetwork">${tr("网络（创建后不能在此切换）")}</label><select id="walletNetwork"><option value="mainnet">${tr("Mainnet · 主网 PRL")}</option><option value="testnet">${tr("Testnet · 测试网络")}</option></select></div>
    <button class="btn primary" onclick="walletInitialize(false)" ${d.available&&walletReady()?'':'disabled'}>${tr("创建临时钱包 · Passkey 授权")}</button>
    <hr style="border:0;border-top:1px solid var(--line);margin:20px 0"><div class="f"><label for="walletImport">${tr("已有钱包的英文助记词（导入时将从头扫描，可能需要较长时间）")}</label>
      <textarea id="walletImport" rows="3" autocomplete="off" autocapitalize="off" spellcheck="false" placeholder="${esc(tr("12 / 15 / 18 / 21 / 24 个单词"))}"></textarea></div>
    <button class="btn" onclick="walletInitialize(true)" ${d.available&&walletReady()?'':'disabled'}>${tr("导入钱包 · Passkey 授权")}</button></div>`;
  const canSend=!walletSendReason();
  return header+`${reason?`<div class="note">${esc(reason)}</div>`:''}<div id="walletError">${d.error?`<div class="note">${esc(d.error)}</div>`:''}</div>
    ${d.state!=='ready'?`<div class="note">${tr("钱包种子已加密保存，初始化尚未完成。请勿重新创建或删除钱包目录。")}<button class="btn" onclick="walletAction('resume')">${tr("继续初始化 · Passkey 授权")}</button></div>`:''}
    <div id="walletMetrics">${walletMetrics()}</div><div class="grid2" style="margin-top:14px">
    <div class="card"><h2>${tr("收款")}</h2><div id="walletReceive">${walletReceive()}</div></div>
    <div class="card"><h2>${tr("转出 PRL")}</h2><div id="walletBlocked" class="login-hint warn">${d.blocked?tr("有转账结果待核实，已锁定后续转出。请刷新并核实交易记录，禁止重复发送。"):''}</div>
      <div class="f"><label for="walletTo">${tr("收款地址")}</label><input id="walletTo" class="mono" autocomplete="off" placeholder="${esc(tr("当前网络的完整 PRL 地址"))}"></div>
      <div class="f"><label for="walletAmount">${tr("转出金额（PRL）")}</label><input id="walletAmount" inputmode="decimal" autocomplete="off" placeholder="0.00000000"><small class="muted">${tr("最多 8 位小数，手续费另付")}</small></div>
      <div id="walletFeeSelector">${walletFeeSelector()}</div>
      <button class="btn primary wallet-send-button" id="walletSend" onclick="walletSend()" ${canSend?'':'disabled'}>${tr("下一步：核对并用 Passkey 授权")}</button><p id="walletSendHint" class="muted wallet-fee-help">${esc(walletSendReason()||tr("下一步先核对转账信息，再验证 Passkey。"))}</p></div>
    <div class="card"><h2>${tr("助记词备份")}</h2><p class="muted">${tr("助记词加密保存在服务器独立钱包目录。查看后 30 秒自动隐藏，切换页面或离开标签页会立即隐藏。")}</p>
      <div class="toolbar"><button class="btn" onclick="walletAction('seed')" ${walletReady()?'':'disabled'}>${tr("Passkey 验证后查看")}</button>
      <button class="btn" onclick="walletAction('seed_export')" ${walletReady()?'':'disabled'}>${tr("Passkey 验证后导出")}</button></div></div>
    <div class="card"><h2>${tr("钱包授权设备")}</h2>${walletTrust()}</div></div>
    ${walletAutoForm()}
    <div class="toolbar" style="margin-top:20px"><h2>${tr("链上交易记录")}</h2><span class="muted">${tr("最近 100 条 · 提交不等于已确认")}</span></div><div class="tbl" id="walletTransactions">${walletTransactions()}</div>
    <h2 style="margin:20px 0 10px">${tr("面板转出记录")}</h2><div class="tbl" id="walletOutgoing">${walletOutgoing()}</div>`;
}
function bindWallet(){
  $$('[data-wallet-remove]').forEach(button=>button.onclick=()=>walletAction('trust_remove',{credential_id:button.dataset.walletRemove}));
  bindWalletFees();
  updateAutoFeePreview();
}
async function loadWallet(force=false){
  if(W.loading||W.busy) return;
  W.loading=true; const request=++W.request, previous=W.data;
  try{
    const data=await api('wallet/status'); if(request!==W.request) return; W.data=data;
    if(W.feeNetwork!==data.network){ W.feeNetwork=data.network; W.fees=null; W.feeFetched=0; W.feeLevel='fast'; W.customFee=''; }
    if(S.tab!=='wallet') return;
    if(force||!previous||previous.configured!==data.configured||previous.state!==data.state){ $('#main').innerHTML=vWallet(); bindWallet(); }
    else{
      for(const [id,html] of [['walletMetrics',walletMetrics],['walletReceive',walletReceive],['walletTransactions',walletTransactions],['walletOutgoing',walletOutgoing],['walletAutoStatus',walletAutoStatus]]) if($('#'+id)) $('#'+id).innerHTML=html();
      if($('#walletError')) $('#walletError').innerHTML=data.error?`<div class="note">${esc(data.error)}</div>`:'';
      if($('#walletBlocked')) $('#walletBlocked').textContent=data.blocked?tr("有转账结果待核实，已锁定后续转出。请刷新并核实交易记录，禁止重复发送。"):'';
      updateWalletSend();
    }
    loadWalletFees();
  }catch(e){ if(S.tab==='wallet'){ if($('#walletLoad')) $('#walletLoad').textContent=e.message; else toast(e.message,'err'); } }
  finally{ W.loading=false; }
}
function walletInitialize(importing){
  const network=$('#walletNetwork').value, phrase=importing?$('#walletImport').value:'';
  if(importing&&!phrase.trim()) return toast(tr("请填写有效助记词"),'err');
  if($('#walletImport')) $('#walletImport').value='';
  walletAction(importing?'import':'create',{network,mnemonic:phrase});
}
function walletSend(){ const reason=walletSendReason(); if(reason) return toast(reason,'err'); walletAction('send',{address:$('#walletTo').value.trim(),amount:$('#walletAmount').value.trim(),fee_rate:walletFeeRate(),fee_level:W.feeLevel}); }
function walletAddTrust(){ const id=$('#walletTrustTarget').value; if(!id) return toast(tr("请选择登录 Passkey"),'err'); walletAction('trust_add',{credential_id:id}); }
function walletRecover(){ const mnemonic=$('#walletRecovery').value; $('#walletRecovery').value=''; if(!mnemonic.trim()) return toast(tr("请填写离线备份的助记词"),'err'); walletAction('recover',{mnemonic}); }
async function copyWalletAddress(){ try{ await navigator.clipboard.writeText(W.data.address); toast(tr("收款地址已复制"),'okk'); }catch(e){ toast(tr("复制失败，请手动选择完整地址复制"),'err'); } }

async function walletAction(action,payload={}){
  if(W.busy) return;
  W.busy=true;
  try{
    const data=await api('wallet/prepare',{action,...payload}), summary=data.summary;
    const labels={network:tr("网络"),auto_enabled:tr("自动转出开关"),address:tr("收款地址"),threshold:tr("触发阈值 PRL"),amount:action==='auto_config'?tr("每次转出金额 PRL"):tr("转出金额 PRL"),fee_option:tr("转账速度"),fee_rate:tr("当前每 1 KB 的手续费（PRL）"),max_fee_rate:tr("授权费率上限（PRL / KB）"),name:tr("设备名称")};
    const details=Object.entries(labels).filter(([key])=>summary[key]!==undefined).map(([key,label])=>`<div><label>${label}</label><span class="mono" style="overflow-wrap:anywhere;white-space:normal">${esc(key==='fee_option'||key==='auto_enabled'?uiMessage(summary[key]):summary[key])}</span></div>`).join('');
    openModal(WALLET_ACTION[action]||tr("钱包授权"),`<div class="note">${WALLET_NOTICE}</div><div class="kv">${details}</div>
      ${action==='send'?`<p>${tr("请核对完整地址、金额与转账速度。上方是每 1 KB 的费用；本笔总手续费由钱包按交易大小计算，额外从余额扣除。签名提交后无法撤回；结果不明确时不会自动重发。")}</p>`:''}
      ${action==='auto_config'?`<p><b>${tr("这是持续授权：")}</b>${tr("开启后，后台每分钟检查可用余额，达到阈值并预留 1 KB 报价手续费后，自动向上述地址转出阈值金额，无需逐笔验证 Passkey。上一笔至少确认一次后再执行下一笔，直到关闭规则。")}</p><p>${tr("每笔采用所选速度的有效网络报价，费率不超过上述授权上限；超出上限、无有效报价、未同步或结果待核实都会暂停。实际总手续费按交易大小另扣。请确认交易所充值网络和金额要求，不支持 Memo / Tag。")}</p>`:''}
      ${action==='seed_export'?`<p>${tr("导出文件包含明文助记词，请在自己的设备上保存。")}</p>`:''}
      ${action==='recover'?`<p>${tr("恢复将撤销原有钱包授权，只保留本次验证的 Passkey。钱包和余额不会被覆盖。")}</p>`:''}
      <p class="muted">${action==='auto_config'?tr("请在 2 分钟内完成验证。验证后规则会持续生效，关闭自动转出可立即停止后续执行。"):tr("这次 Passkey 授权仅用于上述操作，2 分钟内有效。30 天登录状态不代替钱包授权。")}</p>`,async()=>{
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
              toast(tr("助记词备份文件已导出"),'okk');
            }else{
              openModal(tr("助记词 · 30 秒后隐藏"),`<p class="muted">${tr("离开标签页或关闭窗口会立即隐藏。离线备份可用于恢复钱包授权。")}</p><pre id="walletSeed" class="preview" style="font-size:16px;user-select:text"></pre>`,()=>closeModal(),tr("关闭"));
              $('#walletSeed').textContent=result.mnemonic; W.secretTimer=setTimeout(clearWalletSecret,30000);
            }
          }else toast(result.message||tr("操作已完成"),result.status==='unknown'?'err':'okk');
          W.busy=false; await loadWallet(true);
        }catch(e){ toast(passkeyError(e),'err'); closeModal(); W.busy=false; await loadWallet(true); }
        finally{ W.executing=false; W.busy=false; }
      },tr("确认并验证 Passkey"));
  }catch(e){ W.busy=false; toast(e.message,'err'); }
}
setInterval(()=>{ if(typeof S!=='undefined'&&S.tab==='wallet'&&!document.hidden&&!W.busy&&!$('#login').classList.contains('on')) loadWallet(); },15000);
