const HOSTS = new Set(['mc.wolfeovo.top', 'mc.wolfe.tw.kg']);
const privateHeaders = {'Cache-Control':'private, no-store, max-age=0, no-transform','Vary':'Cookie','X-Robots-Tag':'noindex, nofollow'};
function fail(status, text) { return new Response(text,{status,headers:privateHeaders}); }
const publicGate = new Set(['/checkpoint','/challenge','/verify','/download/prepare','/download/verify','/download/commit','/download/modal.js','/download/modal.css']);
const downloadExtension = /\.(?:apk|apks|xapk|zip|jar|exe|msi|msix|msixbundle|appx|appxbundle|appinstaller|dmg|pkg|deb|rpm|7z|rar|tar|gz|xz|bz2|ipa|cipx|torrent)$/i;
function secured(response, host, html=false) {
  const headers=new Headers(response.headers);
  for (const [key,value] of Object.entries(privateHeaders)) headers.set(key,value);
  headers.set('X-MC-Hosting','cloudflare-pages');
  headers.delete('Content-Length');
  return new Response(response.body,{status:response.status,headers});
}
function inject(html) {
  html=html.replaceAll('/fleet-fonts/fleet-lang-20261109h.css?v=20261109h','/fleet-fonts/fleet-lang-20261119a.css?v=20261119a');
  for (const old of ['fleet-20261109b.css','fleet-20261109c.css','fleet-20261109d.css','plex.css'])
    html=html.replaceAll('/fleet-fonts/'+old,'/fleet-fonts/fleet-lang-20261119a.css');
  html=html.replace(/<head>/i,'<head><script data-cfasync="false" src="/__ts/download/modal.js?v=716732359626"></script>');
  html=html.replace(/<\/head>/i,'<link rel="stylesheet" href="/fleet-fonts/fleet-lang-20261119a.css?v=20261119a"><link rel="stylesheet" href="/fleet-fonts/fleet-mono-jb-20261109a.css?v=20261109a"><link rel="stylesheet" href="/fleet-fonts/fleet-ui-locales-20261109h.css?v=20261109h"><link rel="stylesheet" data-wolfe-download-css href="/__ts/download/modal.css?v=b152577b2506"></head>');
  return html.replace(/<\/body>/i,'<script data-cfasync="false" src="/site-assets/external-links.5e5d263a.js" defer></script></body>');
}
async function origin(request, env, host, path, method='GET') {
  const headers = new Headers();
  for (const key of ['User-Agent','Cookie','Accept','Accept-Language','Content-Type','Range','Origin','Referer','Sec-Fetch-Site','Sec-Fetch-Mode','Sec-Fetch-Dest']) {
    if (request.headers.has(key)) headers.set(key,request.headers.get(key));
  }
  headers.set('X-Site-Origin-Key',env.SITE_ORIGIN_KEY);
  headers.set('X-Site-Host',host);
  headers.set('X-Site-Client-IP',request.headers.get('CF-Connecting-IP') || '');
  headers.set('X-Site-Original-URI',new URL(request.url).pathname+new URL(request.url).search);
  const req = new Request('https://sites-origin.wolfeovo.top/mc/'+path,{
    method,headers,redirect:'manual',signal:AbortSignal.timeout(12000),
    ...(method==='POST'?{body:request.body,duplex:'half'}:{})});
  return (env.ORIGIN_FETCH || fetch)(req);
}
export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    const host=url.hostname;
    if (!HOSTS.has(host)) return fail(404,'Not found');
    if (!env.SITE_ORIGIN_KEY) return fail(503,'Protected origin unavailable');
    if (!request.headers.get('CF-Connecting-IP')) return fail(403,'Missing client identity');
    let decodedPath;
    try { decodedPath=decodeURIComponent(url.pathname); }
    catch { return fail(400,'Invalid path'); }
    if (/[\\\x00-\x1f\x7f]/.test(decodedPath) || /%2f/i.test(url.pathname)) return fail(400,'Invalid path');
    if (url.pathname.startsWith('/__ts/')) {
      const path=url.pathname.slice('/__ts'.length);
      if (!publicGate.has(path)) return fail(404,'Not found');
      try { return secured(await origin(request,env,host,'gate'+path+url.search,request.method),host); }
      catch { return fail(503,'Protected origin unavailable'); }
    }
    if (url.pathname==='/robots.txt') return new Response('User-agent: *\nDisallow: /\n',{headers:{'Content-Type':'text/plain',...privateHeaders}});
    if (url.pathname.startsWith('/fleet-fonts/')) {
      try {
        const cache=env.EDGE_CACHE || globalThis.caches?.default;
        const cacheRequest=new Request(url.toString(),{method:'GET'});
        const hit=cache && await cache.match(cacheRequest);
        if (hit) return request.method==='HEAD'?new Response(null,{status:hit.status,headers:hit.headers}):hit;
        const bundled=env.ASSETS && await env.ASSETS.fetch(new Request(url,request));
        const response=bundled?.ok?bundled:await origin(request,env,host,'fonts/'+url.pathname.slice('/fleet-fonts/'.length)+url.search);
        const headers=new Headers(response.headers);
        headers.delete('Set-Cookie');headers.delete('Vary');headers.delete('Content-Length');
        headers.set('Cache-Control',response.ok?'public, max-age=604800, no-transform':'no-store');
        headers.set('X-MC-Hosting','cloudflare-pages');
        const result=new Response(response.body,{status:response.status,headers});
        if (cache && response.ok) await cache.put(cacheRequest,result.clone());
        return request.method==='HEAD'?new Response(null,{status:result.status,headers:result.headers}):result;
      }
      catch { return fail(503,'Protected origin unavailable'); }
    }
    if (/^\/(?:new|bookmarks\/new|gamelib\/new)(?:\/|$)/.test(url.pathname)) return fail(404,'Not found');
    let check;
    try { check = await origin(request,env,host,'gate/check'); }
    catch { return fail(503,'Protected origin unavailable'); }
    if (check.status===401) return new Response(null,{status:302,headers:{...privateHeaders,
      Location:'/__ts/checkpoint?return='+encodeURIComponent(url.pathname+url.search)}});
    if (check.status!==204) return fail(503,'Protected origin unavailable');
    try {
      if (downloadExtension.test(decodedPath) || url.pathname==='/go/mcdl') {
        const grant=await origin(request,env,host,'gate/download/check');
        if (grant.status===401) return fail(403,'Please start this download from the website and complete the Turnstile verification.\n');
        if (grant.status!==204) return fail(503,'Protected origin unavailable');
      }
      let dynamic=null;
      if (url.pathname.startsWith('/api/dl/') || url.pathname.startsWith('/api/github/') || url.pathname==='/go/mcdl') dynamic=url.pathname.slice(1);
      const bbk=url.pathname.match(/^\/(?:gamelib\/minecraft\/)?bbk\/api\/(.*)$/);
      if (bbk) dynamic='bbk-api/'+bbk[1];
      if (url.pathname==='/site-assets/external-links.5e5d263a.js') {
        const bundled=env.ASSETS && await env.ASSETS.fetch(request);
        if (bundled?.ok) return secured(bundled,host);
        dynamic='shared/external-links.5e5d263a.js';
      }
      if (dynamic) return secured(await origin(request,env,host,dynamic+url.search,request.method),host);
      if (!['GET','HEAD'].includes(request.method)) return fail(405,'Method not allowed');
      const assetURL=new URL(request.url);
      assetURL.pathname=assetURL.pathname.replace(/^\/gamelib\/minecraft\/(spectrollay|bbk)(\/|$)/,'/$1$2');
      if (assetURL.pathname==='/gamelib/minecraft/') return new Response(null,{status:301,headers:{...privateHeaders,Location:'/'}});
      const response=await env.ASSETS.fetch(new Request(assetURL,request));
      if (!response.ok) return secured(response,host);
      const type=response.headers.get('Content-Type') || '';
      if (type.includes('text/html')) {
        let body=inject(await response.text());
        if (host==='mc.wolfe.tw.kg') body=body.replaceAll('mc.wolfeovo.top',host);
        const headers=new Headers(response.headers);
        headers.delete('Content-Encoding');headers.delete('ETag');headers.delete('Content-Length');
        return secured(new Response(request.method==='HEAD'?null:body,{status:response.status,headers}),host);
      }
      return secured(response,host);
    } catch { return fail(503,'Protected origin unavailable'); }
  }
};
