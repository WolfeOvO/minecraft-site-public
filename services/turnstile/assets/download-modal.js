/* Per-click Turnstile verification. Original download anchors and sources stay intact. */
(function (root, factory) {
  'use strict';
  var api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  if (root && root.document) api.install(root);
})(typeof window === 'undefined' ? null : window, function () {
  'use strict';
  var FILE = /\.(?:apk|apks|xapk|zip|jar|exe|msi|msix|msixbundle|appx|appxbundle|appinstaller|dmg|pkg|deb|rpm|7z|rar|tar|gz|xz|bz2|ipa|cipx|torrent|pdf|txt|zst|bz|sha256|sha1|md5)(?:[?#]|$)/i;
  function isDownload(a) {
    if (!a || a.tagName !== 'A' || a.classList.contains('dl-opts__btn') || a.getAttribute('role') === 'button') return false;
    var raw = a.getAttribute('href') || '';
    if (!raw || /^(?:#|javascript:|data:|mailto:|tel:)/i.test(raw)) return false;
    var url;
    try { url = new URL(raw, a.ownerDocument.location.href); } catch (_) { return false; }
    if (!/^https?:$/.test(url.protocol)) return false;
    var base = new URL(a.ownerDocument.location.href);
    var external = url.origin !== base.origin;
    if (a.hasAttribute('download') || FILE.test(url.pathname) || /\/releases\/download\//.test(url.pathname) || /\/go\/mcdl$/.test(url.pathname)) return true;
    if (a.classList.contains('dl-opts__item')) return true;
    if (external && (a.classList.contains('mc-button') || a.querySelector('.dlc[data-k]'))) return true;
    if (external && a.closest('.proxy-pkgs__tablewrap,.proxy-pkgs__sums') && !a.classList.contains('proxy-pkgs__refresh')) return true;
    if (external && /^(?:pan\.(?:baidu\.com|quark\.cn|xunlei\.com|huang1111\.cn)|drive\.uc\.cn|www\.(?:123pan\.com|123pan\.cn|123865\.com|123684\.com|123912\.com)|[^/]+\.share\.123[^/]+)$/i.test(url.hostname) && url.pathname !== '/') return true;
    return false;
  }
  function createAttempt(io) {
    var serial = 0, working = false;
    return {
      cancel: function () { serial++; working = false; },
      start: async function (target) {
        if (working) return false;
        working = true;
        var id = ++serial;
        function current() { return id === serial; }
        try {
          var prepared = await io.prepare(target); if (!current()) return false;
          var token = await io.solve(prepared); if (!current()) return false;
          var verified = await io.verify({target:target, nonce:prepared.nonce, token:token}); if (!current()) return false;
          await io.commit({target:target, grant:verified.grant}); if (!current()) return false;
          await io.release(); return true;
        } finally { if (current()) working = false; }
      }
    };
  }
  function install(win) {
    if (win.WolfeDownloadGate) return;
    var doc = win.document, dialog, status, file, widgetBox, proceed, anchor, resume, flow, runSerial=0;
    var bypass = new WeakSet(), tsReady = null, cleanups = new Set(), widgetId = null, active = false, openInNewTab = false, closing = null, releaseAllowed = false;
    function element(tag, cls, text) { var e=doc.createElement(tag); if(cls)e.className=cls;if(text)e.textContent=text;return e; }
    function state(name, text) { dialog.dataset.state=name;dialog.setAttribute('aria-busy',['loading','solving','ready','verifying'].indexOf(name)>=0?'true':'false');status.textContent=text; }
    function signals() {
      var s={wd:win.navigator.webdriver===true,hc:win.navigator.hardwareConcurrency||0,ua:win.navigator.userAgent||'',lang:(win.navigator.languages||[win.navigator.language||'']).join(','),tz:'',sw:win.screen.width,sh:win.screen.height,cv:'',dwell:Math.round(win.performance.now())};
      try{s.tz=Intl.DateTimeFormat().resolvedOptions().timeZone||'';}catch(_){}
      try{var c=doc.createElement('canvas');c.width=200;c.height=40;var x=c.getContext('2d');x.font='16px sans-serif';x.fillStyle='#f60';x.fillRect(0,0,100,20);x.fillStyle='#069';x.fillText('wolfeovo-gate 验证',2,14);var d=c.toDataURL(),h=0;for(var i=0;i<d.length;i++)h=(h*31+d.charCodeAt(i))>>>0;s.cv=h.toString(16);}catch(_){}
      return s;
    }
    async function post(path, data) {
      var controller=new AbortController(),timer=setTimeout(function(){controller.abort();},25000);
      function cancel(){controller.abort();clearTimeout(timer);}cleanups.add(cancel);
      try{var r=await win.fetch('/__ts/download/'+path,{method:'POST',credentials:'same-origin',cache:'no-store',headers:{'Content-Type':'application/json'},body:JSON.stringify(data),signal:controller.signal});var body=await r.json();if(!r.ok||body.ok!==true)throw Error(body.error||'verification_failed');return body;}finally{clearTimeout(timer);cleanups.delete(cancel);}
    }
    function theme() {
      var roots=[doc.documentElement,doc.body];
      for(var i=0;i<3;i++)for(var j=0;j<roots.length;j++){
        var key=['data-ore-theme','data-md-color-scheme','data-theme'][i],v=roots[j].getAttribute(key);
        if(v!==null)return v==='dark'||v==='slate'?'dark':'light';
      }
      return win.matchMedia&&win.matchMedia('(prefers-color-scheme: dark)').matches?'dark':'light';
    }
    function removeWidget() { if(widgetId!==null){try{win.turnstile.remove(widgetId);}catch(_){}widgetId=null;} }
    function cleanup() { Array.from(cleanups).forEach(function(fn){fn();});removeWidget();widgetBox.replaceChildren(); }
    function loadTurnstile() {
      if(win.turnstile&&win.turnstile.render)return Promise.resolve();
      if(tsReady)return tsReady;
      tsReady=new Promise(function(resolve,reject){
        var script=element('script'),done=false,timer;
        script.src='https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit';script.dataset.cfasync='false';script.async=true;
        function finish(error){if(done)return;done=true;clearTimeout(timer);cleanups.delete(cancel);script.onload=script.onerror=null;if(error){script.remove&&script.remove();tsReady=null;reject(error);}else resolve();}
        function cancel(){finish(Error('cancelled'));}
        cleanups.add(cancel);timer=setTimeout(function(){finish(Error('component_timeout'));},18000);
        script.onload=function(){finish(win.turnstile&&win.turnstile.render?null:Error('component_load_failed'));};
        script.onerror=function(){finish(Error('component_load_failed'));};doc.head.appendChild(script);
      });return tsReady;
    }
    function solveTurnstile(prepared,id,onFailure) {
      if(prepared.provider!=='turnstile'||!prepared.sitekey||prepared.action!=='download'||!/^[a-f0-9]{12}$/.test(prepared.nonce)||prepared.cdata!==prepared.nonce)throw Error('invalid_prepare');
      return new Promise(function(resolve,reject){
        var done=false,timer;
        function finish(error,token){if(done||id!==runSerial)return;done=true;clearTimeout(timer);cleanups.delete(cancel);if(error)reject(error);else resolve(token);}
        function cancel(){if(done)return;done=true;clearTimeout(timer);cleanups.delete(cancel);reject(Error('cancelled'));}
        cleanups.add(cancel);timer=setTimeout(function(){finish(Error('solve_timeout'));},120000);
        state('solving','正在自动验证，请稍候…');
        try { widgetId=win.turnstile.render(widgetBox,{
          sitekey:prepared.sitekey,action:prepared.action,cData:prepared.cdata,
          size:widgetBox.clientWidth>=300?'flexible':'compact',theme:theme(),execution:'render',appearance:'always',retry:'never','refresh-expired':'never','refresh-timeout':'never',
          callback:function(token){if(typeof token!=='string'||!token)return finish(Error('empty_token'));finish(null,token);},
          'error-callback':function(code){finish(Error('turnstile_'+code));onFailure();return true;},
          'expired-callback':function(){finish(Error('token_expired'));onFailure();},
          'timeout-callback':function(){finish(Error('solve_timeout'));onFailure();},
          'before-interactive-callback':function(){if(!done&&id===runSerial)state('interactive','请完成上方验证。');},
          'after-interactive-callback':function(){if(!done&&id===runSerial)state('solving','正在自动验证，请稍候…');}
        }); } catch(error){finish(error);}
      });
    }
    function close(preserveRelease) {
      if(preserveRelease!==true)releaseAllowed=false;
      if(!dialog||!dialog.open)return Promise.resolve();
      if(closing)return closing;
      // Invalidate synchronously; the top-layer dialog survives only for paint.
      var id=++runSerial,previousAnchor=anchor;active=false;if(flow)flow.cancel();resume=null;proceed.hidden=true;
      cleanup();dialog.dataset.phase='closing';
      var finish,timer;
      var wait=new Promise(function(resolve){finish=function(){clearTimeout(timer);dialog.removeEventListener('animationend',ended);resolve();};function ended(e){if(e.target===dialog&&e.animationName==='tsDlExit')finish();}dialog.addEventListener('animationend',ended);timer=setTimeout(finish,1000);});
      closing=wait.then(function(){if(id===runSerial){if(dialog.open)dialog.close();doc.documentElement.classList.remove('ts-download-modal-open');dialog.dataset.phase='closed';if(previousAnchor&&previousAnchor.isConnected)previousAnchor.focus({preventScroll:true});}closing=null;});
      if(win.matchMedia&&win.matchMedia('(prefers-reduced-motion: reduce)').matches)finish();
      return closing;
    }
    function modalStyles(){if(!doc.querySelector('link[data-wolfe-download-css]')){var css=element('link');css.rel='stylesheet';css.href='/__ts/download/modal.css?v=b152577b2506';css.setAttribute('data-wolfe-download-css','');doc.head.appendChild(css);}}
    modalStyles();
    function ensure() {
      if(dialog)return;
      modalStyles();
      dialog=element('dialog');dialog.id='wolfe-download-dialog';dialog.lang='zh-CN';dialog.setAttribute('aria-labelledby','ts-dl-title');
      var body=element('div','ts-dl-body'),head=element('div','ts-dl-head'),brand=element('span','ts-dl-brand','Wolfe · 下载验证'),cancel=element('button','ts-dl-close','×');cancel.type='button';cancel.setAttribute('aria-label','取消下载并关闭验证');cancel.addEventListener('click',close);head.append(brand,cancel);
      var title=element('h2','','下载前安全验证');title.id='ts-dl-title';var description=element('p','ts-dl-description','验证会自动开始，通过后继续本次下载。');file=element('p','ts-dl-file');widgetBox=element('div','ts-dl-widget');
      var line=element('div','ts-dl-status'),ring=element('span','ts-dl-ring');ring.setAttribute('aria-hidden','true');status=element('span');status.setAttribute('role','status');status.setAttribute('aria-live','polite');line.append(ring,status);
      var actions=element('div','ts-dl-actions');proceed=element('button','ts-dl-action ts-dl-primary','继续下载');proceed.type='button';proceed.hidden=true;proceed.addEventListener('click',function(){if(resume){var fn=resume;resume=null;fn();}});actions.append(proceed);
      widgetBox.addEventListener('click',retryFromWidget,true);widgetBox.addEventListener('keydown',retryFromWidget,true);
      body.append(head,title,description,file,widgetBox,line,actions,element('p','ts-dl-note','每次下载单独验证。关闭此窗口不会启动下载。'));dialog.append(body);doc.body.append(dialog);
      dialog.setAttribute('closedby','closerequest');
      dialog.addEventListener('cancel',function(e){e.preventDefault();close();});
      // Native modal inertness does not stop document-level shortcut handlers.
      ['keydown','keyup','keypress'].forEach(function(type){dialog.addEventListener(type,function(e){e.stopPropagation();});});
    }
    function retryFromWidget(e) {
      if(e.type==='keydown'&&e.key!=='Enter'&&e.key!==' ')return;
      if(dialog.dataset.state!=='error')return;
      e.preventDefault();e.stopImmediatePropagation();if(!closing&&anchor)start(anchor,openInNewTab);
    }
    function replay(a, newTab) {
      var previous=a.getAttribute('target');if(newTab)a.setAttribute('target','_blank');
      bypass.add(a);
      // Only this exact synchronous replay is allowed; the permit cannot survive.
      try { a.click(); } finally { bypass.delete(a);if(newTab){if(previous===null)a.removeAttribute('target');else a.setAttribute('target',previous);} }
    }
    async function release(a,originalHref) {
      var target=a.getAttribute('target')||'';
      var newTab=target==='_blank'||openInNewTab;
      if(newTab&&(!win.navigator.userActivation||!win.navigator.userActivation.isActive)){
        state('success','验证已通过。浏览器需要一次点击才能打开新窗口。');proceed.hidden=false;resume=function(){if(a.href!==originalHref){state('error','下载链接已变化，请关闭后重新选择。');return;}replay(a,newTab);close();};return;
      }
      // Native anchor navigation keeps its exact href, Referer policy, rel,
      // download name and original download-count listeners.
      if(newTab){replay(a,newTab);close();return;}
      releaseAllowed=true;await close(true);if(releaseAllowed&&a.href===originalHref){releaseAllowed=false;replay(a,false);}
    }
    async function start(a,newTab) {
      ensure();if(closing||active&&dialog.dataset.state!=='error')return;runSerial++;var id=runSerial;active=true;releaseAllowed=false;anchor=a;openInNewTab=!!newTab;resume=null;proceed.hidden=true;cleanup();file.textContent=a.textContent.trim().slice(0,120)+' · '+new URL(a.href).hostname;
      dialog.dataset.phase='enter';doc.documentElement.classList.add('ts-download-modal-open');if(!dialog.open)dialog.showModal();state('loading','正在加载安全验证…');
      var originalHref=a.href;
      var url=new URL(originalHref,win.location.href),target=url.origin===win.location.origin?url.pathname+url.search:originalHref;
      function failAttempt(){
        if(id!==runSerial||!active||dialog.dataset.state==='success')return;
        runSerial++;if(flow)flow.cancel();cleanup();
        state('error','本次验证未通过，未启动下载。请在上方重试或关闭窗口。');
        var fallback=element('button','ts-dl-fallback','重试安全验证');fallback.type='button';fallback.setAttribute('aria-label','重试安全验证');fallback.addEventListener('click',retryFromWidget);widgetBox.replaceChildren(fallback);
      }
      flow=createAttempt({
        prepare:async function(){await loadTurnstile();if(id!==runSerial)throw Error('cancelled');return post('prepare',{target:target});},
        solve:async function(prepared){if(id!==runSerial)throw Error('cancelled');return solveTurnstile(prepared,id,failAttempt);},
        verify:async function(data){state('verifying','正在确认验证结果…');return post('verify',Object.assign({},data,{sig:signals()}));},
        commit:function(data){if(id!==runSerial||a.href!==originalHref)throw Error('download_target_changed');return post('commit',data);},
        release:function(){if(id===runSerial){if(a.href!==originalHref)throw Error('download_target_changed');state('success','验证通过，正在继续下载…');return release(a,originalHref);}}
      });
      try{await flow.start(target);}catch(error){failAttempt();}
    }
    function intercept(event) {
      if(event.type==='auxclick'&&event.button!==1)return;
      if(event.type==='click'&&event.button>0)return;
      var a=event.target&&event.target.closest?event.target.closest('a'):null;
      if(!a)return;if(bypass.has(a)){bypass.delete(a);return;}
      if(!isDownload(a))return;
      event.preventDefault();event.stopImmediatePropagation();
      if(active||closing)return;start(a,event.type==='auxclick'||event.ctrlKey||event.metaKey||event.shiftKey);
    }
    // Browser chrome may temporarily leave activeElement=body. Do not let
    // those keystrokes reach page shortcuts while this modal is still open.
    ['keydown','keyup','keypress'].forEach(function(type){win.addEventListener(type,function(e){if(!dialog||!dialog.open)return;var key=String(e.key||'').toLowerCase(),shortcut=(key==='k'&&(e.ctrlKey||e.metaKey))||key==='/';if(shortcut){if(e.preventDefault)e.preventDefault();e.stopImmediatePropagation();return;}if(!dialog.contains(e.target))e.stopImmediatePropagation();},true);});
    // Window capture runs before existing document-capture download counters.
    win.addEventListener('click',intercept,true);win.addEventListener('auxclick',intercept,true);
    function request(url,target) {
      var a=element('a','mc-button','下载文件');a.href=url;a.target=target||'_blank';a.rel='noopener';
      if(isDownload(a)&&!active&&!closing)start(a,a.target==='_blank');
    }
    // The two embedded upstream libraries render JS buttons instead of <a>.
    // Gate only download-like opens in those libraries, not ordinary navigation.
    if(/\/(?:spectrollay|bbk)(?:\/|$)/.test(win.location.pathname)){
      var nativeOpen=win.open;
      win.open=function(url,target,features){
        var value=String(url||'');
        var probe=element('a');probe.href=value;
        if(isDownload(probe)||/\/raw\/|\.sharepoint[.]/.test(value)){
          request(value,target);return null;
        }
        return nativeOpen.call(win,url,target,features);
      };
    }
    win.WolfeDownloadGate={version:1,isDownload:isDownload,cancel:close,request:request};
  }
  return {isDownload:isDownload,createAttempt:createAttempt,install:install};
});
