// Temporary seeder: copies Islamic + Teachers index.html into PUSH_KV.
// Delete this worker after seeding (poymtech-seeder).
const SEEDS = [
  { key: 'islamic:content:index', check: 'Islamic Daily Drive',
    url: 'https://muse.ai/files/1442737855595017/1533323385395542/e8p6442bxntgkqe18ugh3imt/islamic-index.html' },
  { key: 'teachers:content:index', check: 'POYMTECH Nigerian Teachers',
    url: 'https://muse.ai/files/1442737855595017/1885506465921115/ikcq4tnf5ndzj5z4v2vm5tq7/teachers-index.html' }
];
export default {
  async fetch(req, env) {
    const out = [];
    for (const s of SEEDS) {
      const r = await fetch(s.url);
      if (!r.ok) { out.push({ key: s.key, ok: false, status: r.status }); continue; }
      const html = await r.text();
      if (!html.includes(s.check)) { out.push({ key: s.key, ok: false, error: 'title check failed', length: html.length }); continue; }
      await env.PUSH_KV.put(s.key, html);
      const back = await env.PUSH_KV.get(s.key);
      out.push({ key: s.key, ok: !!back && back.length === html.length, length: html.length });
    }
    return new Response(JSON.stringify(out, null, 2),
      { headers: { 'content-type': 'application/json' } });
  }
};
