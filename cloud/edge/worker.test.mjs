import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';

async function worker() {
  try { return (await import('./worker.mjs')).default; }
  catch (e) { if (e.code === 'ERR_MODULE_NOT_FOUND') return null; throw e; }
}

test('unconfigured and default preview domains cannot read static assets', async () => {
  const app = await worker();
  assert.ok(app, 'fail-closed edge entry is not implemented');
  let reads = 0;
  const env = {ASSETS:{fetch(){reads++;return new Response('PRIVATE');}}};
  const response = await app.fetch(new Request('https://wolfe-minecraft.pages.dev/search/ore-index.json'),env);
  assert.equal(response.status,404);
  assert.equal(reads,0);
  assert.equal((await app.fetch(new Request('https://mc.wolfeovo.top/'),env)).status,503);
  assert.equal(reads,0);
});

test('authorization checks overwrite untrusted client headers and fail closed', async () => {
  const app = await worker(); let reads=0;const calls=[];
  const env={SITE_ORIGIN_KEY:'unit-fixture',ASSETS:{fetch(){reads++;return new Response('PRIVATE');}},
    ORIGIN_FETCH:async req=>{calls.push(req);return new Response(null,{status:401});}};
  const req=new Request('https://mc.wolfeovo.top/search/ore-index.json?x=1',{headers:{
    'CF-Connecting-IP':'203.0.113.8','User-Agent':'test-agent','X-Site-Client-IP':'1.2.3.4',
    'X-Forwarded-For':'1.2.3.4','X-Site-Host':'attacker.invalid','Cookie':'__Host-ts_mc=fixture'}});
  const response=await app.fetch(req,env);
  assert.equal(response.status,302);
  assert.match(response.headers.get('Location'),/^\/__ts\/checkpoint\?return=/);
  assert.equal(reads,0);assert.equal(calls.length,1);
  assert.equal(calls[0].headers.get('X-Site-Client-IP'),'203.0.113.8');
  assert.equal(calls[0].headers.get('X-Site-Host'),'mc.wolfeovo.top');
  assert.equal(calls[0].headers.get('X-Site-Original-URI'),'/search/ore-index.json?x=1');
  env.ORIGIN_FETCH=async()=>new Response('origin down',{status:502});
  assert.equal((await app.fetch(req,env)).status,503);assert.equal(reads,0);
});

test('authorized pages preserve bytes, synchronous guard and independent download check', async()=>{
 const app=await worker();const paths=[];let reads=0;
 const env={SITE_ORIGIN_KEY:'fixture',ASSETS:{fetch(){reads++;return new Response('<html><head></head><body><article>same</article></body></html>',{headers:{'Content-Type':'text/html'}});}},
  ORIGIN_FETCH:async req=>{paths.push(new URL(req.url).pathname);return new Response(null,{status:new URL(req.url).pathname.endsWith('/download/check')?401:204});}};
 const request=path=>new Request('https://mc.wolfeovo.top'+path,{headers:{'CF-Connecting-IP':'203.0.113.8'}});
 const page=await app.fetch(request('/android/'),env);assert.equal(page.status,200);
 const body=await page.text();assert.match(body,/<head><script data-cfasync="false" src="\/__ts\/download\/modal.js/);
 assert.match(body,/<article>same<\/article>/);assert.match(page.headers.get('Cache-Control'),/private, no-store/);
 const download=await app.fetch(request('/file.apk'),env);assert.equal(download.status,403);assert.equal(reads,1);
 assert.equal(paths.at(-1),'/mc/gate/download/check');
});

test('only public challenge endpoints bypass entry checks; original body and redirects survive',async()=>{
 const app=await worker();let seen;const env={SITE_ORIGIN_KEY:'fixture',ORIGIN_FETCH:async req=>{seen=req;return new Response('{}',{status:400,headers:{'Content-Type':'application/json'}});}};
 const response=await app.fetch(new Request('https://mc.wolfeovo.top/__ts/download/verify',{method:'POST',body:'{"token":""}',headers:{'Content-Type':'application/json','CF-Connecting-IP':'203.0.113.8'}}),env);
 assert.equal(response.status,400);assert.equal(new URL(seen.url).pathname,'/mc/gate/download/verify');assert.equal(await seen.text(),'{"token":""}');
 const internal=await app.fetch(new Request('https://mc.wolfeovo.top/__ts/check',{headers:{'CF-Connecting-IP':'203.0.113.8'}}),env);assert.equal(internal.status,404);
});

test('final publication rejects preview even with former operator header and encoded downloads need a grant',async()=>{
 const app=await worker();let reads=0;
 const env={SITE_ORIGIN_KEY:'fixture',CANARY_KEY:'former',ASSETS:{fetch(){reads++;return new Response('PRIVATE');}},ORIGIN_FETCH:async req=>new Response(null,{status:new URL(req.url).pathname.endsWith('/download/check')?401:204})};
 const preview=new Request('https://wolfe-minecraft.pages.dev/',{headers:{'CF-Connecting-IP':'203.0.113.8','X-MC-Canary':'former'}});
 assert.equal((await app.fetch(preview,env)).status,404);assert.equal(reads,0);
 const download=new Request('https://mc.wolfeovo.top/file%2Eapk',{headers:{'CF-Connecting-IP':'203.0.113.8'}});
 assert.equal((await app.fetch(download,env)).status,403);assert.equal(reads,0);
});

test('existing public font exemption uses seven-day edge cache, never a visitor session cache',async()=>{
 const app=await worker();let upstream=0;const stored=new Map();
 const env={SITE_ORIGIN_KEY:'fixture',EDGE_CACHE:{match:async req=>stored.get(req.url),put:async(req,res)=>stored.set(req.url,res)},
 ORIGIN_FETCH:async req=>{upstream++;assert.match(new URL(req.url).pathname,/^\/mc\/fonts\//);return new Response('font-data',{headers:{'Content-Type':'font/woff2'}});}};
 const req=new Request('https://mc.wolfeovo.top/fleet-fonts/a.woff2',{headers:{'CF-Connecting-IP':'203.0.113.8'}});
 const first=await app.fetch(req,env);assert.equal(first.status,200);assert.match(first.headers.get('Cache-Control'),/public, max-age=604800/);
 assert.equal(await first.text(),'font-data');assert.equal((await app.fetch(req,env)).status,200);assert.equal(upstream,1);
});

test('GitHub-bundled public fonts do not require the server font tree',async()=>{
 const app=await worker();let upstream=0;
 const env={SITE_ORIGIN_KEY:'fixture',ASSETS:{fetch:async()=>new Response('git-font',{headers:{'Content-Type':'font/woff2'}})},
  ORIGIN_FETCH:async()=>{upstream++;return new Response(null,{status:503});}};
 const req=new Request('https://mc.wolfeovo.top/fleet-fonts/test.woff2',{headers:{'CF-Connecting-IP':'203.0.113.8'}});
 const res=await app.fetch(req,env);
 assert.equal(res.status,200);assert.equal(await res.text(),'git-font');assert.equal(upstream,0);
});
