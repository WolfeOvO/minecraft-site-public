const encoder = new TextEncoder();
const fields = ['X-Wolfe-Adapter-Host', 'X-Wolfe-Adapter-IP', 'X-Wolfe-Adapter-Time', 'X-Wolfe-Adapter-Signature'];

function message(request, host, ip, timestamp) {
  const url = new URL(request.url);
  return encoder.encode(JSON.stringify([
    'v1', timestamp, request.method, host, url.pathname + url.search, ip,
    request.headers.get('User-Agent') || '', request.headers.get('Cookie') || '',
    request.headers.get('Origin') || '',
  ]));
}
async function key(secret, usage) {
  return crypto.subtle.importKey('raw', encoder.encode(secret), {name: 'HMAC', hash: 'SHA-256'}, false, [usage]);
}
export function removeAdapterHeaders(headers) {
  for (const name of fields) headers.delete(name);
  headers.delete('X-Wolfe-Pages-Hop');
  headers.delete('X-Site-Origin-Key');
}
export async function signRequest(request, secret, host, ip, now = Date.now()) {
  if (!secret || !ip) throw new Error('Missing adapter configuration or visitor identity');
  const timestamp = String(Math.floor(now / 1000));
  const signature = await crypto.subtle.sign('HMAC', await key(secret, 'sign'), message(request, host, ip, timestamp));
  const headers = new Headers(request.headers);
  removeAdapterHeaders(headers);
  headers.set('X-Wolfe-Adapter-Host', host);
  headers.set('X-Wolfe-Adapter-IP', ip);
  headers.set('X-Wolfe-Adapter-Time', timestamp);
  headers.set('X-Wolfe-Adapter-Signature', Array.from(new Uint8Array(signature), b => b.toString(16).padStart(2, '0')).join(''));
  return new Request(request, {headers, redirect: 'manual'});
}
export async function verifyRequest(request, secret, expectedHost, now = Date.now()) {
  if (!secret || request.headers.get('X-Wolfe-Adapter-Host') !== expectedHost) return null;
  const timestamp = request.headers.get('X-Wolfe-Adapter-Time') || '';
  const ip = request.headers.get('X-Wolfe-Adapter-IP') || '';
  const signature = request.headers.get('X-Wolfe-Adapter-Signature') || '';
  if (!/^\d{10}$/.test(timestamp) || Math.abs(Math.floor(now / 1000) - Number(timestamp)) > 30) return null;
  if (!/^[0-9a-f]{64}$/.test(signature) || !/^[0-9a-fA-F:.]{2,45}$/.test(ip)) return null;
  const bytes = Uint8Array.from(signature.match(/../g), x => parseInt(x, 16));
  if (!await crypto.subtle.verify('HMAC', await key(secret, 'verify'), bytes, message(request, expectedHost, ip, timestamp))) return null;
  const url = new URL(request.url);
  url.hostname = expectedHost;
  const headers = new Headers(request.headers);
  removeAdapterHeaders(headers);
  headers.set('Host', expectedHost);
  headers.set('CF-Connecting-IP', ip);
  headers.set('X-Real-IP', ip);
  return new Request(url, new Request(request, {headers, redirect: 'manual'}));
}
