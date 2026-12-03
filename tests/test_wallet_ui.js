// No browser, personal Passkey, RPC, or funds: exercise send-form state only.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const fields = {
  '#walletTo': {value:'prl1ptestdestination00000000000000000000000000'},
  '#walletAmount': {value:'1.00000001'},
};
const sandbox = {
  document: {addEventListener(){},hidden:false}, setInterval(){},clearTimeout(){},
  location:{origin:'https://miner.example.com'}, S:{tab:'wallet'},
  supportsPasskeys:()=>true, $:selector=>fields[selector], $$:()=>[],
  toast:message=>{ throw Error(message); },
};
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync('server/static/wallet.js','utf8'),sandbox);
const run = script=>vm.runInContext(script,sandbox);
(async()=>{
  run(`W.data={configured:true,network:'mainnet',state:'ready',origin:location.origin,sync:{synced:true,connections:3}};
    W.fees={available:true,stale:false,levels:[{id:'fast',fee_rate:'0.02928028'},{id:'medium',fee_rate:'0.02000001'},{id:'slow',fee_rate:'0.01000000'}]};
    W.feeLevel='medium'; walletAction=(action,payload)=>{ captured=payload; };`);
  assert.equal(run('walletFeeRate()'),'0.02000001');
  run('walletSend()');
  assert.equal(run('captured.amount'),'1.00000001');
  assert.equal(run('captured.fee_rate'),'0.02000001');
  assert.equal(run('captured.fee_level'),'medium');
  run('W.fees.stale=true');
  assert.match(run('walletSendReason()'),/报价/);
  run(`W.feeLevel='custom'; W.customFee='0.00000001'; W.fees=null;`);
  run('walletSend()');
  assert.equal(run('captured.fee_rate'),'0.00000001');
  run(`W.customFee='NaN'`);
  assert.match(run('walletSendReason()'),/有效/);
  run(`W.data.sync.connections=0`);
  assert.match(run('walletSendReason()'),/网络节点/);
  run(`W.data.sync.connections=3; W.feeLevel='medium'; api=async()=>({available:true,stale:false,levels:[{id:'medium',fee_rate:'0.03000001'}]});`);
  await run('loadWalletFees(true)');
  assert.equal(run('W.feeLevel'),'medium');
  assert.equal(run('walletFeeRate()'),'0.03000001');
  assert.equal(fields['#walletTo'].value,'prl1ptestdestination00000000000000000000000000');
  assert.equal(fields['#walletAmount'].value,'1.00000001');
  console.log('Wallet UI checks passed: exact fee/amount strings, stale quotes, custom fees, connectivity, refresh selection.');
})().catch(error=>{ console.error(error);process.exitCode=1; });
