import test from 'node:test';
import assert from 'node:assert/strict';

async function helper() {
  try { return await import('../cloud/edge/signed-request.mjs'); }
  catch (error) { if (error.code === 'ERR_MODULE_NOT_FOUND') return null; throw error; }
}

test('authenticated anchor rejects mutated identity and expired signature', async () => {
  const h = await helper();
  assert.ok(h, 'versioned authenticated anchor helper missing');
  const req = new Request('https://cf-pages-mc-anchor.wolfeovo.top/android/?v=raw', {
    headers: {'User-Agent':'unit','Cookie':'__Host-ts_mc=example','Origin':'https://mc.wolfeovo.top'},
  });
  const now = 1795389000000;
  const signed = await h.signRequest(req,'synthetic-only','mc.wolfeovo.top','203.0.113.8',now);
  const allowed = await h.verifyRequest(signed,'synthetic-only','mc.wolfeovo.top',now);
  assert.equal(new URL(allowed.url).hostname,'mc.wolfeovo.top');
  assert.equal(allowed.headers.get('CF-Connecting-IP'),'203.0.113.8');
  assert.equal(allowed.headers.get('X-Wolfe-Adapter-Signature'),null);
  const headers = new Headers(signed.headers);headers.set('Cookie','changed');
  assert.equal(await h.verifyRequest(new Request(signed,{headers}),'synthetic-only','mc.wolfeovo.top',now),null);
  assert.equal(await h.verifyRequest(signed,'synthetic-only','mc.wolfeovo.top',now+31000),null);
  assert.equal(await h.verifyRequest(signed,'synthetic-only','wrong.invalid',now),null);
});
