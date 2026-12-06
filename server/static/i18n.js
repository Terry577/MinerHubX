'use strict';

const UI_LANGUAGES = Object.freeze({en:'English', zh:'中文', ru:'Русский'});
const UI_LANGUAGE = (()=>{
  let saved;
  try { saved=localStorage.getItem('minerhubx-language'); } catch (_) {}
  const requested=new URLSearchParams(location.search).get('lang');
  return Object.hasOwn(UI_LANGUAGES,requested)?requested:Object.hasOwn(UI_LANGUAGES,saved)?saved:'en';
})();
const UI_LOCALE = {en:'en-US', zh:'zh-CN', ru:'ru-RU'}[UI_LANGUAGE];
document.documentElement.lang=UI_LANGUAGE==='zh'?'zh-CN':UI_LANGUAGE;

function tr(key, values=[]){
  const source=String(key??'');
  const translated=UI_LANGUAGE==='zh'?source:UI_MESSAGES[source]?.[UI_LANGUAGE==='ru'?1:0]??source;
  // One pass: values may contain braces, addresses or escaped user content.
  return translated.replace(/\{(\d+)\}/g,(match,index)=>index<values.length?String(values[index]):match);
}

const UI_RESPONSE_PATTERNS = Object.keys(UI_MESSAGES).filter(key=>/\{\d+\}/.test(key)).map(key=>{
  const indices=[];
  const source=key.split(/(\{\d+\})/).map(part=>{
    if(/^\{\d+\}$/.test(part)){indices.push(Number(part.slice(1,-1)));return '([\\s\\S]*?)';}
    return part.replace(/[.*+?^${}()|[\]\\]/g,'\\$&');
  }).join('');
  return {key,indices,pattern:new RegExp('^'+source+'$')};
}).filter(({key})=>/[\u3400-\u9fff]/.test(key.replace(/\{\d+\}/g,'')));

function uiMessage(value){
  if(typeof value!=='string' || UI_LANGUAGE==='zh') return value;
  if(Object.hasOwn(UI_MESSAGES,value)) return tr(value);
  const stalled=' 已超过 2 分钟没有推进，请检查节点连接和钱包日志。';
  if(value.endsWith(stalled)) return uiMessage(value.slice(0,-stalled.length))+tr(stalled);
  for(const prefix of ['请通过设置中的面板对外地址使用 Passkey：','请通过面板的 HTTPS 对外地址使用钱包：']){
    if(value.startsWith(prefix)) return tr(prefix)+' '+value.slice(prefix.length);
  }
  for(const {key,indices,pattern} of UI_RESPONSE_PATTERNS){
    const match=value.match(pattern);
    if(match){const values=[];indices.forEach((index,i)=>values[index]=match[i+1]);return tr(key,values);}
  }
  return value; // Preserve unknown diagnostics verbatim, never guess or erase an error.
}

function localizeApiResponse(data,path){
  if(!data || typeof data!=='object') return data;
  // Translate presentation fields only. Names, addresses, amounts, credentials,
  // signed payloads, events and raw command/log output are deliberately untouched.
  for(const key of ['error','msg','message','reason','authorization_error']){
    if(typeof data[key]==='string') data[key]=uiMessage(data[key]);
  }
  if(path.startsWith('wallet/')){
    const sync=data.sync_status;
    if(sync){
      sync.title=uiMessage(sync.title);sync.detail=uiMessage(sync.detail);
      for(const stage of sync.stages||[]) stage.label=uiMessage(stage.label);
    }
    if(data.auto?.runtime) data.auto.runtime.message=uiMessage(data.auto.runtime.message);
    for(const level of data.levels||[]) level.label=uiMessage(level.label);
    // Authorization summaries themselves must remain byte-for-byte intact.
  }
  return data;
}

function restoreLanguageTab(){
  let tab;
  try{tab=sessionStorage.getItem('minerhubx-language-tab');sessionStorage.removeItem('minerhubx-language-tab');}catch(_){}
  return ['rigs','gpus','flights','ocs','schedules','events','wallet','settings'].includes(tab)?tab:'rigs';
}

function bindLanguagePickers(){
  document.querySelectorAll('[data-i18n]').forEach(el=>el.textContent=tr(el.dataset.i18n));
  for(const attr of ['placeholder','title','aria-label','alt']){
    document.querySelectorAll('[data-i18n-'+attr+']').forEach(el=>el.setAttribute(attr,tr(el.getAttribute('data-i18n-'+attr))));
  }
  document.querySelectorAll('[data-language-picker]').forEach(select=>{
    select.value=UI_LANGUAGE;select.setAttribute('aria-label',tr('语言'));
    select.onchange=()=>{
      const next=select.value;
      if(next===UI_LANGUAGE || !Object.hasOwn(UI_LANGUAGES,next)) return;
      if(W.busy || W.executing || loginBusy || passkeyLoginBusy){
        select.value=UI_LANGUAGE;toast(tr('请等待当前操作完成后再切换语言。'),'err');return;
      }
      const dirty=[...document.querySelectorAll('#main input, #main textarea, #main select, #mbody input, #mbody textarea, #mbody select, #dbody input, #dbody textarea, #dbody select')].some(el=>{
        if(el.closest?.('.gpu-controls')) return false; // Applied filters are not unsaved configuration.
        if(el.tagName==='SELECT'){
          const initial=[...el.options].findIndex(option=>option.defaultSelected);
          return el.selectedIndex!==Math.max(0,initial);
        }
        return el.type==='checkbox'?el.checked!==el.defaultChecked:el.value!==el.defaultValue;
      });
      if(dirty && !confirm(tr('切换语言将刷新页面，未保存的内容将丢失。继续？'))){select.value=UI_LANGUAGE;return;}
      clearWalletSecret();
      try{localStorage.setItem('minerhubx-language',next);}catch(_){}
      try{sessionStorage.setItem('minerhubx-language-tab',S.tab);}catch(_){}
      const url=new URL(location.href);url.searchParams.set('lang',next);
      location.replace(url.href);
    };
  });
}
document.addEventListener('DOMContentLoaded',bindLanguagePickers);
