const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const html = fs.readFileSync('server/static/index.html', 'utf8');
// Compile each inline script, then exercise the platform-dependent controls in isolation.
for (const [, code] of html.matchAll(/<script\b[^>]*>([\s\S]*?)<\/script>/g)) new vm.Script(code);
let modal;
const sandbox = {
  tr:(key,values=[])=>key.replace(/\{(\d+)\}/g,(m,i)=>i<values.length?String(values[i]):m), UI_LOCALE:"zh-CN", uiMessage:value=>value,
  esc: s => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;'),
  S: {det: {info: {platform: 'windows'}, cfg: {next_wake: 0}}},
  openModal: (...args) => { modal = args; },
};
vm.createContext(sandbox);
vm.runInContext(html.slice(html.indexOf('function isWindowsRig('), html.indexOf('async function runShell(')), sandbox);
vm.runInContext(html.slice(html.indexOf('function dShutdown('), html.indexOf('function toLocalInput(')), sandbox);
const run = code => vm.runInContext(code, sandbox);
assert.equal(run("isWindowsRig({info:{platform:'windows'}})"), true);
assert.equal(run("isWindowsRig({info:{os:'Ubuntu 24.04'}})"), false);
assert.match(run('dTerm(S.det)'), /PowerShell/);
assert.match(run('dTerm(S.det)'), /Get-Service MinerHubXAgent/);
assert.doesNotMatch(run('dTerm(S.det)'), /journalctl|free -m/);
assert.match(run("dTerm({info:{platform:'windows',capabilities:{shell:false}}})"), /关闭远程/);
assert.match(run("dTerm({info:{os:'Ubuntu 24.04'}})"), /journalctl/);
run('dShutdown()');
assert.match(modal[0], /Windows/);
assert.doesNotMatch(modal[1], /datetime-local/);
assert.match(modal[1], /WOL/);
sandbox.S.det = {info: {os: 'Ubuntu'}, cfg: {next_wake: 0}};
run('dShutdown()');
assert.match(modal[1], /datetime-local/);
console.log('Windows agent UI checks passed: PowerShell commands, disabled terminal, log paths and WOL guidance.');
