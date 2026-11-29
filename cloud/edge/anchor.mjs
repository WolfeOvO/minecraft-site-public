import app from './worker.mjs';
import {verifyRequest} from './signed-request.mjs';

const PUBLIC_HOST = 'mc.wolfeovo.top';
const ANCHOR_HOST = 'cf-pages-mc-anchor.wolfeovo.top';
export default {
  async fetch(request, env, ctx) {
    let canonical = request;
    if (new URL(request.url).hostname === ANCHOR_HOST) {
      canonical = await verifyRequest(request, env.PAGES_ADAPTER_KEY, PUBLIC_HOST);
      if (!canonical) return new Response('Not found', {status: 404, headers: {'Cache-Control': 'no-store'}});
    }
    return app.fetch(canonical, env, ctx);
  },
};
