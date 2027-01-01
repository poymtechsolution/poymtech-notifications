#!/usr/bin/env python3
"""Build notification-enabled workers for Basheer's four websites.

Sites (Worker name == folder == URL subdomain, deploy guard):
  islamic-daily-drive  (prayer/Hijri push; page HTML seeded into PUSH_KV
                        key 'islamic-daily-drive:content:index' because the
                        5.1MB All-19 page is not in GitHub yet)
  poymtech-free-courses(updates push; page+assets fetched from the public
                        GitHub repo poymtechsolution/poymtech-free-courses,
                        which the daily 08:00 update syncs; KV fallback copy)
  poymtech-teachers    (updates push; page HTML seeded into PUSH_KV key
                        'poymtech-teachers:content:index', founder.jpg embedded)
  poymtech-converter   (updates push; page+assets embedded, small)

Every worker: /sw.js, /manifest.webmanifest, /icon-512.png,
/api/push/health|subscribe|unsubscribe|test, scheduled push cron.
Redeploy MUST keep bindings PUSH_KV (kv) + VAPID_PRIVATE_JWK (secret, inherit)
and the cron trigger, or notifications break.

Usage: python3 build_sites.py <vapid-public-key> [site ...]
Writes worker.js into each site folder (islamic -> islamic-daily-drive-all19).
"""
import base64, gzip, json, sys
from pathlib import Path

ROOT = Path.home() / "workspace" / "your_files"
HERE = Path(__file__).resolve().parent
PUSH_CODE = (HERE / "push-server-generic.js").read_text()

SITES = {
    "islamic": dict(
        worker="islamic-daily-drive", folder="islamic-daily-drive-all19",
        name="Islamic Daily Drive", kind="prayer", theme="#0b6e4f",
        title_check="Islamic Daily Drive",
        update=dict(version="2026-12-29-all19", title="Islamic Daily Drive updated",
                    body="All 19 books and prayer-time phone alerts are now on the website.",
                    url="/"),
        panel="Get phone alerts at Fajr, Dhuhr, Asr, Maghrib and Isha, plus the Islamic (Hijri) date each morning. Location is used only to calculate your prayer times; without it, Ilorin times are used.",
        cron="*/5 * * * *",
    ),
    "free": dict(
        worker="poymtech-free-courses", folder="poymtech-free-courses",
        name="POYMTECH Free Courses", kind="updates", theme="#072044",
        title_check="POYMTECH Free Courses",
        update=dict(version="2027-01-01-18836", title="New free course added",
                    body="1 new free ITU Academy course added (Data Governance for Inclusive Digital & AI Futures with UNDP and UNESCO, apply by 8 Jan 2027, free certificate for selected applicants) — 18,836 verified free courses now listed. Open POYMTECH Free Courses to learn free.",
                    url="/"),
        panel="Get a phone alert when new verified free courses are added. The website is updated daily.",
        cron="30 7 * * *",  # 08:30 Africa/Lagos, after the 08:00 daily update
    ),
    "teachers": dict(
        worker="poymtech-teachers", folder="poymtech-teachers-lesson-notes",
        name="POYMTECH Teachers", kind="updates", theme="#7c2d12",
        title_check="POYMTECH Nigerian Teachers",
        update=dict(version="2026-12-29-1710", title="POYMTECH Teachers updated",
                    body="Lesson notes, plans, practicals and CBT practice for Primary 1 to SS3. Open the website to download free.",
                    url="/"),
        panel="Get a phone alert when new lesson notes, plans or exam resources are added.",
        cron="30 7 * * *",
    ),
    "converter": dict(
        worker="poymtech-converter", folder="poymtech-converter",
        name="POYMTECH Converter", kind="updates", theme="#5b21b6",
        title_check="POYMTECH Converter",
        update=dict(version="2026-12-29-v2", title="POYMTECH Converter updated",
                    body="Convert documents, PDFs and pictures free on your phone, including document to Google Form.",
                    url="/"),
        panel="Get a phone alert when new free converter tools are added.",
        cron="30 7 * * *",
    ),
}

CLIENT_JS = r"""
(function(){
  var cfg = window.__POYMTECH_PUSH__ || {};
  if (!('serviceWorker' in navigator) || !('PushManager' in window) || !('Notification' in window)) return;
  var style = document.createElement('style');
  style.textContent = '#ptPushBtn{position:fixed;right:14px;bottom:14px;z-index:99998;background:#102a43;color:#fff;border:2px solid #e8b44a;border-radius:999px;padding:11px 16px;font:600 14px system-ui,sans-serif;box-shadow:0 6px 20px rgba(0,0,0,.35);cursor:pointer}' +
    '#ptPushPanel{position:fixed;right:14px;bottom:66px;z-index:99999;width:min(330px,calc(100vw - 28px));background:#fff;color:#172b4d;border:1px solid #e4e7ec;border-radius:16px;padding:16px;font:14px/1.5 system-ui,sans-serif;box-shadow:0 12px 34px rgba(0,0,0,.3);display:none}' +
    '#ptPushPanel h3{margin:0 0 6px;font-size:16px}#ptPushPanel p{margin:0 0 10px;color:#475467}' +
    '#ptPushPanel button{display:block;width:100%;margin:8px 0;padding:11px;border-radius:10px;border:0;font:600 14px system-ui,sans-serif;cursor:pointer}' +
    '.ptOn{background:#087f5b;color:#fff}.ptAlt{background:#eef2f7;color:#102a43}.ptOff{background:#fff;color:#b42318;border:1px solid #f0c6c0!important}' +
    '#ptPushStatus{font-size:13px;color:#475467;min-height:18px}';
  document.head.appendChild(style);
  var btn = document.createElement('button');
  btn.id = 'ptPushBtn'; btn.type = 'button'; btn.textContent = '\uD83D\uDD14 Phone alerts';
  btn.setAttribute('aria-label', 'Phone notification alerts');
  var panel = document.createElement('div');
  panel.id = 'ptPushPanel';
  panel.innerHTML = '<h3>Phone notifications</h3><p></p>' +
    '<button type="button" class="ptOn" id="ptPushEnable">Turn on phone notifications</button>' +
    '<button type="button" class="ptAlt" id="ptPushTest" style="display:none">Send test notification</button>' +
    '<button type="button" class="ptOff" id="ptPushDisable" style="display:none">Turn off</button>' +
    '<div id="ptPushStatus" role="status"></div>';
  panel.querySelector('p').textContent = cfg.panel || '';
  document.body.appendChild(btn); document.body.appendChild(panel);
  var statusEl = panel.querySelector('#ptPushStatus');
  var enableBtn = panel.querySelector('#ptPushEnable');
  var testBtn = panel.querySelector('#ptPushTest');
  var disableBtn = panel.querySelector('#ptPushDisable');
  function status(t){ statusEl.textContent = t; }
  function b64ToBytes(s){
    var pad = '='.repeat((4 - s.length % 4) % 4);
    var raw = atob((s + pad).replace(/-/g, '+').replace(/_/g, '/'));
    var out = new Uint8Array(raw.length);
    for (var i = 0; i < raw.length; i++) out[i] = raw.charCodeAt(i);
    return out;
  }
  function prefs(){
    return new Promise(function(resolve){
      var base = { prayer:true, hijri:true, updates:true,
        tz:(Intl.DateTimeFormat().resolvedOptions().timeZone || 'Africa/Lagos'),
        lat:8.4966, lng:4.5421, method:'3', school:'0' };
      if (cfg.kind !== 'prayer' || !navigator.geolocation) return resolve(base);
      navigator.geolocation.getCurrentPosition(function(pos){
        base.lat = pos.coords.latitude; base.lng = pos.coords.longitude; resolve(base);
      }, function(){ resolve(base); }, { timeout:6000, maximumAge:86400000 });
    });
  }
  var registration = null;
  function refresh(){
    if (!registration) return;
    registration.pushManager.getSubscription().then(function(sub){
      var on = !!sub && Notification.permission === 'granted';
      enableBtn.style.display = on ? 'none' : 'block';
      testBtn.style.display = on ? 'block' : 'none';
      disableBtn.style.display = on ? 'block' : 'none';
      btn.textContent = on ? '\uD83D\uDD14 Alerts on' : '\uD83D\uDD14 Phone alerts';
      if (Notification.permission === 'denied')
        status('Notifications are blocked for this site in your browser settings. Allow them there, then turn alerts on here.');
      else if (on) status('Phone notifications are on for this device.');
    }).catch(function(){});
  }
  navigator.serviceWorker.register('/sw.js').then(function(reg){
    registration = reg; refresh();
  }).catch(function(){ status('This browser could not start notifications.'); });
  btn.addEventListener('click', function(){
    panel.style.display = panel.style.display === 'block' ? 'none' : 'block';
    refresh();
  });
  enableBtn.addEventListener('click', function(){
    status('Please tap Allow when your phone asks…');
    Notification.requestPermission().then(function(permission){
      if (permission !== 'granted'){ status('Permission was not allowed, so phone alerts stay off.'); refresh(); return; }
      return navigator.serviceWorker.ready.then(function(reg){
        registration = reg;
        return reg.pushManager.getSubscription().then(function(existing){
          if (existing) return existing;
          return reg.pushManager.subscribe({ userVisibleOnly:true,
            applicationServerKey:b64ToBytes(cfg.vapidPublicKey) });
        });
      }).then(function(sub){
        return prefs().then(function(p){
          return fetch('/api/push/subscribe', { method:'POST',
            headers:{ 'content-type':'application/json' },
            body:JSON.stringify({ subscription:sub.toJSON(), prefs:p }) });
        });
      }).then(function(r){ return r.json(); }).then(function(j){
        if (!j.ok) throw new Error(j.error || 'Could not save subscription.');
        status('Phone notifications are on. Sending a test…'); refresh();
        return test();
      });
    }).catch(function(e){ status(e.message || 'Something went wrong. Please try again.'); });
  });
  function test(){
    return registration.pushManager.getSubscription().then(function(sub){
      if (!sub) throw new Error('Turn phone notifications on first.');
      return fetch('/api/push/test', { method:'POST',
        headers:{ 'content-type':'application/json' },
        body:JSON.stringify({ endpoint:sub.endpoint }) });
    }).then(function(r){ return r.json(); }).then(function(j){
      status(j.ok ? 'Test sent — check your phone notification bar.'
                  : (j.error || 'Test could not be sent yet.'));
    }).catch(function(e){ status(e.message || 'Test could not be sent yet.'); });
  }
  testBtn.addEventListener('click', test);
  disableBtn.addEventListener('click', function(){
    registration.pushManager.getSubscription().then(function(sub){
      if (!sub) return;
      return fetch('/api/push/unsubscribe', { method:'POST',
        headers:{ 'content-type':'application/json' },
        body:JSON.stringify({ endpoint:sub.endpoint }) })
        .then(function(){ return sub.unsubscribe(); });
    }).then(function(){ status('Phone notifications are off on this device.'); refresh(); })
      .catch(function(){ status('Could not turn alerts off. Please try again.'); });
  });
})();
"""

SW_JS = r"""
const C = '__CACHE__';
self.addEventListener('install', (event) => {
  event.waitUntil(caches.open(C).then((c) => c.addAll(['/','/icon-512.png']))
    .then(() => self.skipWaiting()).catch(() => self.skipWaiting()));
});
self.addEventListener('activate', (event) => {
  event.waitUntil(caches.keys()
    .then((keys) => Promise.all(keys.filter((k) => k !== C).map((k) => caches.delete(k))))
    .then(() => self.clients.claim()));
});
self.addEventListener('fetch', (event) => {
  const url = new URL(event.request.url);
  if (event.request.method !== 'GET' || url.pathname.startsWith('/api/')) return;
  event.respondWith(fetch(event.request).then((response) => {
    if (response.ok && url.origin === self.location.origin) {
      const copy = response.clone();
      caches.open(C).then((c) => c.put(event.request, copy));
    }
    return response;
  }).catch(() => caches.match(event.request).then((m) => m || caches.match('/'))));
});
self.addEventListener('push', (event) => {
  let data = {};
  try { data = event.data ? event.data.json() : {}; }
  catch (e) { data = { title: '__NAME__', body: event.data ? event.data.text() : '' }; }
  event.waitUntil(self.registration.showNotification(data.title || '__NAME__', {
    body: data.body || 'Open __NAME__ for the latest update.',
    icon: data.icon || '/icon-512.png', badge: '/icon-512.png',
    tag: data.tag || '__SITE_ID__', renotify: true, timestamp: Date.now(),
    data: { url: data.url || '/' },
    actions: [{ action: 'open', title: 'Open' }]
  }));
});
self.addEventListener('notificationclick', (event) => {
  event.notification.close();
  const target = new URL((event.notification.data && event.notification.data.url) || '/',
    self.location.origin).href;
  event.waitUntil((async () => {
    const windows = await clients.matchAll({ type: 'window', includeUncontrolled: true });
    for (const client of windows) {
      if (new URL(client.url).origin === self.location.origin && 'focus' in client) {
        await client.navigate(target).catch(() => {});
        return client.focus();
      }
    }
    return clients.openWindow(target);
  })());
});
self.addEventListener('pushsubscriptionchange', (event) => {
  event.waitUntil((async () => {
    const oldSub = event.oldSubscription;
    const key = oldSub && oldSub.options ? oldSub.options.applicationServerKey : null;
    if (!key) return;
    const sub = event.newSubscription || await self.registration.pushManager.subscribe(
      { userVisibleOnly: true, applicationServerKey: key });
    await fetch('/api/push/subscribe', { method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ subscription: sub.toJSON(),
        prefs: { prayer: true, hijri: true, updates: true, tz: 'Africa/Lagos' }, renewed: true }) });
    if (oldSub && oldSub.endpoint !== sub.endpoint) {
      await fetch('/api/push/unsubscribe', { method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ endpoint: oldSub.endpoint }) }).catch(() => {});
    }
  })());
});
"""

def inject(html: str, site: dict, vapid: str) -> str:
    assert "ptPushBtn" not in html, "client already injected"
    if 'rel="manifest"' not in html:
        html = html.replace("</head>", '<link rel="manifest" href="/manifest.webmanifest">\n</head>', 1)
    cfg = {"kind": site["kind"], "panel": site["panel"], "vapidPublicKey": vapid}
    snippet = ("<!-- POYMTECH phone notifications -->\n<script>window.__POYMTECH_PUSH__="
               + json.dumps(cfg) + ";</script>\n<script>" + CLIENT_JS + "</script>\n")
    # Insert before the LAST </body>: pages contain "</body>" inside JS
    # template strings, and replacing the first occurrence breaks their
    # main script (Teachers/Converter outage found 30 Dec 2026).
    i = html.rfind("</body>")
    if i >= 0:
        html = html[:i] + snippet + html[i:]
    else:
        html += snippet
    return html

def b64(data: bytes) -> str:
    return base64.b64encode(data).decode()

def build(key: str, vapid: str) -> Path:
    site = SITES[key]
    folder = ROOT / site["folder"]
    icon = (HERE / "icons" / f"{key}.png").read_bytes()
    manifest = {
        "name": site["name"], "short_name": site["name"][:24], "start_url": "/",
        "scope": "/", "display": "standalone", "background_color": "#ffffff",
        "theme_color": site["theme"],
        "icons": [{"src": "/icon-512.png", "sizes": "512x512", "type": "image/png",
                   "purpose": "any maskable"}],
    }
    sw = (SW_JS.replace("__CACHE__", f"{site['worker']}-push-v1")
               .replace("__NAME__", site["name"]).replace("__SITE_ID__", key))
    head = f"""// {site['name']} — generated by poymtech-notifications/build_sites.py. Do not hand-edit.
// Phone notifications: keep PUSH_KV binding + VAPID_PRIVATE_JWK secret (inherit)
// + cron trigger "{site['cron']}" on every redeploy.
const SITE_ID = {json.dumps(key)};
const SITE_NAME = {json.dumps(site['name'])};
const SITE_URL = {json.dumps('https://' + site['worker'] + '.islamicdailydrive.workers.dev')};
const SITE_ICON = "/icon-512.png";
const PUSH_KIND = {json.dumps(site['kind'])};
const UPDATE_STATE = {json.dumps(site['update'])};
const VAPID_PUBLIC_KEY = {json.dumps(vapid)};
const MANIFEST = {json.dumps(json.dumps(manifest))};
const SW_JS = {json.dumps(sw)};
const ICON_B64 = "{b64(icon)}";
{PUSH_CODE}
function b64bytes(s){{const bin=atob(s);const u=new Uint8Array(bin.length);for(let i=0;i<bin.length;i++)u[i]=bin.charCodeAt(i);return u}}
function htmlResponse(html){{return new Response(html,{{headers:{{"content-type":"text/html;charset=utf-8","cache-control":"public,max-age=300","x-content-type-options":"nosniff"}}}})}}
async function commonRoutes(req, env, url) {{
  const path = url.pathname;
  if (path.startsWith("/api/push/")) return handlePushApi(req, env, url);
  if (path === "/sw.js") return new Response(SW_JS, {{headers:{{"content-type":"application/javascript;charset=utf-8","cache-control":"no-cache","service-worker-allowed":"/"}}}});
  if (path === "/manifest.webmanifest") return new Response(MANIFEST, {{headers:{{"content-type":"application/manifest+json","cache-control":"public,max-age=86400"}}}});
  if (path === "/icon-512.png" || path === "/favicon.ico") return new Response(b64bytes(ICON_B64), {{headers:{{"content-type":"image/png","cache-control":"public,max-age=604800"}}}});
  if (path === "/robots.txt") return new Response("User-agent: *\\nAllow: /\\n", {{headers:{{"content-type":"text/plain"}}}});
  return null;
}}
"""
    tail = """
export default {
  async fetch(req, env, ctx) {
    const url = new URL(req.url);
    const common = await commonRoutes(req, env, url);
    if (common) return common;
    return serveSite(req, env, ctx, url);
  },
  async scheduled(event, env, ctx) { ctx.waitUntil(runPushCron(env)); }
};
"""
    if key == "converter":
        html = inject((folder / "index.html").read_text(), site, vapid)
        assert site["title_check"] in html
        assets = {}
        for route, fname, ctype in [("/favicon.png","favicon.png","image/png"),
                                    ("/logo.png","logo.png","image/png"),
                                    ("/og-image.jpg","og-image.jpg","image/jpeg")]:
            p = HERE / "assets-converter" / fname
            if p.exists(): assets[route] = {"t": ctype, "d": b64(p.read_bytes())}
        body = f"""
const HTML_GZ = "{b64(gzip.compress(html.encode(), 9))}";
const ASSETS = {json.dumps(assets)};
async function serveSite(req, env, ctx, url) {{
  if (url.pathname === "/" || url.pathname === "/index.html") {{
    const stream = new Response(b64bytes(HTML_GZ)).body.pipeThrough(new DecompressionStream("gzip"));
    return new Response(stream, {{headers:{{"content-type":"text/html;charset=utf-8","cache-control":"public,max-age=300"}}}});
  }}
  const a = ASSETS[url.pathname];
  if (a) return new Response(b64bytes(a.d), {{headers:{{"content-type":a.t,"cache-control":"public,max-age=604800"}}}});
  return new Response("Not found", {{status:404}});
}}
"""
    elif key == "free":
        # Page + assets from public GitHub repo (daily update syncs it);
        # inject notification client at runtime; KV fallback if GitHub is down.
        cfg = {"kind": site["kind"], "panel": site["panel"], "vapidPublicKey": vapid}
        snippet = ("<!-- POYMTECH phone notifications -->\n<script>window.__POYMTECH_PUSH__="
                   + json.dumps(cfg) + ";</script>\n<script>" + CLIENT_JS + "</script>\n")
        body = f"""
const RAW = "https://raw.githubusercontent.com/poymtechsolution/poymtech-free-courses/main";
const INJECT = {json.dumps(snippet)};
const ASSET_TYPES = {{"/favicon.ico":"image/x-icon","/favicon.png":"image/png",
  "/apple-touch-icon.png":"image/png","/logo.png":"image/png","/logo-icon.png":"image/png",
  "/banner.jpg":"image/jpeg","/og-image.jpg":"image/jpeg"}};
async function serveSite(req, env, ctx, url) {{
  const path = url.pathname;
  if (path === "/" || path === "/index.html" || path === "/poymtech-free-courses.html") {{
    let html = null;
    try {{
      const r = await fetch(RAW + "/index.html", {{cf:{{cacheTtl:300,cacheEverything:true}}}});
      if (r.ok) {{ html = await r.text();
        if (env.PUSH_KV) ctx.waitUntil(env.PUSH_KV.put("free:content:index", html)); }}
    }} catch (e) {{}}
    if (!html && env.PUSH_KV) html = await env.PUSH_KV.get("free:content:index");
    if (!html) return new Response("POYMTECH Free Courses is updating. Please refresh in a minute.", {{status:503}});
    if (!html.includes("ptPushBtn")) {{
      const i = html.lastIndexOf("</body>");
      html = i >= 0 ? html.slice(0, i) + INJECT + html.slice(i) : html + INJECT;
    }}
    return htmlResponse(html);
  }}
  const ctype = ASSET_TYPES[path];
  if (ctype) {{
    const r = await fetch(RAW + path, {{cf:{{cacheTtl:86400,cacheEverything:true}}}});
    if (!r.ok) return new Response("Not found", {{status:404}});
    return new Response(r.body, {{headers:{{"content-type":ctype,"cache-control":"public,max-age=86400"}}}});
  }}
  return new Response("Not found", {{status:404}});
}}
"""
    else:  # islamic / teachers: HTML seeded into KV (see README), inject at runtime
        cfg = {"kind": site["kind"], "panel": site["panel"], "vapidPublicKey": vapid}
        snippet = ("<!-- POYMTECH phone notifications -->\n<script>window.__POYMTECH_PUSH__="
                   + json.dumps(cfg) + ";</script>\n<script>" + CLIENT_JS + "</script>\n")
        extra_assets = {}
        if key == "teachers":
            founder = folder / "founder.jpg"
            if founder.exists():
                extra_assets["/founder.jpg"] = {"t": "image/jpeg", "d": b64(founder.read_bytes())}
        body = f"""
const INJECT = {json.dumps(snippet)};
const ASSETS = {json.dumps(extra_assets)};
async function serveSite(req, env, ctx, url) {{
  const path = url.pathname;
  if (path === "/" || path === "/index.html") {{
    let html = env.PUSH_KV ? await env.PUSH_KV.get(SITE_ID + ":content:index") : null;
    if (!html) return new Response(SITE_NAME + " is updating. Please refresh in a minute.", {{status:503}});
    if (!html.includes("ptPushBtn")) {{
      if (!html.includes('rel="manifest"'))
        html = html.replace("</head>", '<link rel="manifest" href="/manifest.webmanifest">\\n</head>');
      const i = html.lastIndexOf("</body>");
      html = i >= 0 ? html.slice(0, i) + INJECT + html.slice(i) : html + INJECT;
    }}
    return htmlResponse(html);
  }}
  const a = ASSETS[path];
  if (a) return new Response(b64bytes(a.d), {{headers:{{"content-type":a.t,"cache-control":"public,max-age=604800"}}}});
  return new Response("Not found", {{status:404}});
}}
"""
    worker = head + body + tail
    out = folder / "worker.js"
    out.write_text(worker)
    print(key, site["worker"], len(worker), "bytes ->", out)
    return out

if __name__ == "__main__":
    vapid = sys.argv[1]
    keys = sys.argv[2:] or list(SITES)
    for k in keys:
        build(k, vapid)
