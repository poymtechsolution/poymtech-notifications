// Generic POYMTECH Web Push server code (concatenated into each site worker.js
// by build_sites.py). Requires consts defined before it:
//   SITE_ID, SITE_NAME, SITE_URL, SITE_ICON, PUSH_KIND ('prayer'|'updates'),
//   UPDATE_STATE {version,title,body,url}, VAPID_PUBLIC_KEY
// Subscriptions live in the shared PUSH_KV namespace, keys prefixed SITE_ID+':'.
// The VAPID private key is a Worker secret named VAPID_PRIVATE_JWK, never in code.
const PUSH_HOSTS = ['fcm.googleapis.com','updates.push.services.mozilla.com','web.push.apple.com'];
const PUSH_HOST_SUFFIXES = ['.push.services.mozilla.com','.notify.windows.com','.push.apple.com'];
let vapidKeyPromise = null;
const subPrefix = () => SITE_ID + ':sub:';
const stateKey = (n) => SITE_ID + ':state:' + n;

function pushJson(data, status = 200) {
  return new Response(JSON.stringify(data), { status, headers: {
    'content-type': 'application/json;charset=utf-8', 'cache-control': 'no-store',
    'x-content-type-options': 'nosniff' } });
}
function b64url(bytes) {
  let binary = '';
  const view = bytes instanceof Uint8Array ? bytes : new Uint8Array(bytes);
  for (let i = 0; i < view.length; i += 0x8000)
    binary += String.fromCharCode.apply(null, view.subarray(i, i + 0x8000));
  return btoa(binary).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/g, '');
}
function b64urlBytes(value) {
  if (typeof value !== 'string' || !/^[A-Za-z0-9_-]+$/.test(value)) throw new Error('Invalid base64url');
  const padded = value.replace(/-/g, '+').replace(/_/g, '/') + '='.repeat((4 - value.length % 4) % 4);
  const binary = atob(padded);
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i);
  return bytes;
}
function concatBytes(parts) {
  const out = new Uint8Array(parts.reduce((s, p) => s + p.length, 0));
  let o = 0; for (const p of parts) { out.set(p, o); o += p.length; }
  return out;
}
async function sha256Hex(text) {
  const d = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(text));
  return Array.from(new Uint8Array(d), (b) => b.toString(16).padStart(2, '0')).join('');
}
function validPushEndpoint(endpoint) {
  try {
    const url = new URL(endpoint);
    if (url.protocol !== 'https:' || url.username || url.password) return false;
    return PUSH_HOSTS.includes(url.hostname) ||
      PUSH_HOST_SUFFIXES.some((s) => url.hostname.endsWith(s));
  } catch (e) { return false; }
}
function cleanPrefs(prefs) {
  prefs = prefs && typeof prefs === 'object' ? prefs : {};
  const num = (v, lo, hi, dflt) => {
    const n = Number(v); return Number.isFinite(n) && n >= lo && n <= hi ? n : dflt;
  };
  return {
    prayer: prefs.prayer !== false,
    hijri: prefs.hijri !== false,
    updates: prefs.updates !== false,
    lat: num(prefs.lat, -90, 90, 8.4966),       // default Ilorin, Nigeria
    lng: num(prefs.lng, -180, 180, 4.5421),
    tz: /^[A-Za-z_]+\/[A-Za-z_]+$/.test(String(prefs.tz || '')) ? String(prefs.tz) : 'Africa/Lagos',
    method: /^[0-9]{1,2}$/.test(String(prefs.method || '')) ? String(prefs.method) : '3',
    school: String(prefs.school) === '1' ? '1' : '0'
  };
}
function validateSubscription(subscription) {
  if (!subscription || typeof subscription !== 'object') return null;
  const endpoint = String(subscription.endpoint || '');
  if (endpoint.length > 2048 || !validPushEndpoint(endpoint)) return null;
  try {
    const p256dh = b64urlBytes(subscription.keys && subscription.keys.p256dh);
    const auth = b64urlBytes(subscription.keys && subscription.keys.auth);
    if (p256dh.length !== 65 || p256dh[0] !== 4 || auth.length < 16 || auth.length > 64) return null;
  } catch (e) { return null; }
  return { endpoint, expirationTime: subscription.expirationTime || null,
    keys: { p256dh: subscription.keys.p256dh, auth: subscription.keys.auth } };
}
async function readPushJson(request) {
  const text = await request.text();
  if (text.length > 12000) throw new Error('Request too large');
  return text ? JSON.parse(text) : {};
}
function sameOriginRequest(request, url) {
  const origin = request.headers.get('origin');
  if (origin && origin !== url.origin) return false;
  const fetchSite = request.headers.get('sec-fetch-site');
  return !fetchSite || fetchSite === 'same-origin' || fetchSite === 'same-site' || fetchSite === 'none';
}
async function handlePushApi(request, env, url) {
  if (!env.PUSH_KV) return pushJson({ ok: false, error: 'Phone notifications are not configured yet.' }, 503);
  if (request.method === 'GET' && url.pathname === '/api/push/health')
    return pushJson({ ok: true, push: true, site: SITE_ID, kind: PUSH_KIND,
      version: UPDATE_STATE.version, vapidPublicKey: VAPID_PUBLIC_KEY });
  if (request.method !== 'POST') return pushJson({ ok: false, error: 'Method not allowed.' }, 405);
  if (!sameOriginRequest(request, url)) return pushJson({ ok: false, error: 'Cross-site request rejected.' }, 403);
  let body;
  try { body = await readPushJson(request); }
  catch (e) { return pushJson({ ok: false, error: 'Invalid request.' }, 400); }

  if (url.pathname === '/api/push/subscribe') {
    const subscription = validateSubscription(body.subscription);
    if (!subscription) return pushJson({ ok: false, error: 'This browser gave an unsupported push subscription.' }, 400);
    const key = subPrefix() + await sha256Hex(subscription.endpoint);
    let existing = null;
    try { existing = JSON.parse(await env.PUSH_KV.get(key) || 'null'); } catch (e) {}
    const now = new Date().toISOString();
    const record = { subscription, prefs: cleanPrefs(body.prefs),
      createdAt: existing && existing.createdAt || now, updatedAt: now,
      lastTestAt: existing && existing.lastTestAt || null,
      sent: existing && Array.isArray(existing.sent) ? existing.sent.slice(-200) : [] };
    await env.PUSH_KV.put(key, JSON.stringify(record));
    return pushJson({ ok: true, subscribed: true, prefs: record.prefs });
  }
  if (url.pathname === '/api/push/unsubscribe') {
    const endpoint = String(body.endpoint || '');
    if (!validPushEndpoint(endpoint)) return pushJson({ ok: false, error: 'Invalid subscription.' }, 400);
    await env.PUSH_KV.delete(subPrefix() + await sha256Hex(endpoint));
    return pushJson({ ok: true, subscribed: false });
  }
  if (url.pathname === '/api/push/test') {
    const endpoint = String(body.endpoint || '');
    if (!validPushEndpoint(endpoint)) return pushJson({ ok: false, error: 'Invalid subscription.' }, 400);
    const key = subPrefix() + await sha256Hex(endpoint);
    let record = null;
    try { record = JSON.parse(await env.PUSH_KV.get(key) || 'null'); } catch (e) {}
    if (!record) return pushJson({ ok: false, error: 'Turn phone notifications on first.' }, 404);
    const last = record.lastTestAt ? Date.parse(record.lastTestAt) : 0;
    if (Date.now() - last < 60000)
      return pushJson({ ok: false, error: 'Please wait one minute before another test.' }, 429);
    record.lastTestAt = new Date().toISOString();
    await env.PUSH_KV.put(key, JSON.stringify(record));
    const result = await sendPush(record, {
      title: SITE_NAME + ' notifications are on',
      body: PUSH_KIND === 'prayer'
        ? 'You will get phone alerts at prayer times and for the Islamic date.'
        : 'You will get a phone alert when new verified updates are added.',
      url: '/', tag: SITE_ID + '-push-test', icon: SITE_ICON
    }, env, 'high');
    if (result.status === 404 || result.status === 410) {
      await env.PUSH_KV.delete(key);
      return pushJson({ ok: false, error: 'This subscription has expired. Turn notifications on again.' }, 410);
    }
    if (!result.ok)
      return pushJson({ ok: false, error: 'The push service did not accept the test yet.', status: result.status }, 502);
    return pushJson({ ok: true, sent: true, status: result.status });
  }
  return pushJson({ ok: false, error: 'Not found.' }, 404);
}

async function hmacSha256(keyBytes, dataBytes) {
  const key = await crypto.subtle.importKey('raw', keyBytes, { name: 'HMAC', hash: 'SHA-256' }, false, ['sign']);
  return new Uint8Array(await crypto.subtle.sign('HMAC', key, dataBytes));
}
async function hkdfExpand(prk, info, length) {
  const blocks = []; let previous = new Uint8Array(0); let produced = 0;
  for (let counter = 1; produced < length; counter++) {
    previous = await hmacSha256(prk, concatBytes([previous, info, new Uint8Array([counter])]));
    blocks.push(previous); produced += previous.length;
  }
  return concatBytes(blocks).slice(0, length);
}
async function encryptPushPayload(subscription, payloadText) {
  const uaPublic = b64urlBytes(subscription.keys.p256dh);
  const authSecret = b64urlBytes(subscription.keys.auth);
  const uaKey = await crypto.subtle.importKey('raw', uaPublic, { name: 'ECDH', namedCurve: 'P-256' }, false, []);
  const ephemeral = await crypto.subtle.generateKey({ name: 'ECDH', namedCurve: 'P-256' }, true, ['deriveBits']);
  const asPublic = new Uint8Array(await crypto.subtle.exportKey('raw', ephemeral.publicKey));
  const ecdhSecret = new Uint8Array(await crypto.subtle.deriveBits(
    { name: 'ECDH', public: uaKey }, ephemeral.privateKey, 256));
  const encoder = new TextEncoder();
  const prkKey = await hmacSha256(authSecret, ecdhSecret);
  const keyInfo = concatBytes([encoder.encode('WebPush: info\0'), uaPublic, asPublic]);
  const ikm = await hkdfExpand(prkKey, keyInfo, 32);
  const salt = crypto.getRandomValues(new Uint8Array(16));
  const prk = await hmacSha256(salt, ikm);
  const cek = await hkdfExpand(prk, encoder.encode('Content-Encoding: aes128gcm\0'), 16);
  const nonce = await hkdfExpand(prk, encoder.encode('Content-Encoding: nonce\0'), 12);
  const aesKey = await crypto.subtle.importKey('raw', cek, { name: 'AES-GCM' }, false, ['encrypt']);
  const plaintext = concatBytes([encoder.encode(payloadText), new Uint8Array([2])]);
  const ciphertext = new Uint8Array(await crypto.subtle.encrypt(
    { name: 'AES-GCM', iv: nonce, tagLength: 128 }, aesKey, plaintext));
  const recordSize = new Uint8Array(4);
  new DataView(recordSize.buffer).setUint32(0, 4096);
  return concatBytes([salt, recordSize, new Uint8Array([asPublic.length]), asPublic, ciphertext]);
}
async function vapidAuthorization(endpoint, env) {
  if (!env.VAPID_PRIVATE_JWK) throw new Error('VAPID secret missing');
  if (!vapidKeyPromise) {
    vapidKeyPromise = crypto.subtle.importKey('jwk', JSON.parse(env.VAPID_PRIVATE_JWK),
      { name: 'ECDSA', namedCurve: 'P-256' }, false, ['sign']);
  }
  const key = await vapidKeyPromise;
  const header = b64url(new TextEncoder().encode(JSON.stringify({ typ: 'JWT', alg: 'ES256' })));
  const claims = b64url(new TextEncoder().encode(JSON.stringify({
    aud: new URL(endpoint).origin,
    exp: Math.floor(Date.now() / 1000) + 12 * 60 * 60,
    sub: SITE_URL + '/'
  })));
  const unsigned = header + '.' + claims;
  const signature = await crypto.subtle.sign({ name: 'ECDSA', hash: 'SHA-256' }, key,
    new TextEncoder().encode(unsigned));
  return 'vapid t=' + unsigned + '.' + b64url(signature) + ', k=' + VAPID_PUBLIC_KEY;
}
async function sendPush(record, payload, env, urgency = 'normal') {
  const body = await encryptPushPayload(record.subscription, JSON.stringify(payload));
  const topic = String(payload.tag || SITE_ID).replace(/[^A-Za-z0-9_-]/g, '-').slice(0, 32);
  const response = await fetch(record.subscription.endpoint, {
    method: 'POST',
    headers: { authorization: await vapidAuthorization(record.subscription.endpoint, env),
      'content-encoding': 'aes128gcm', 'content-type': 'application/octet-stream',
      ttl: '86400', urgency, topic },
    body
  });
  return { ok: response.status >= 200 && response.status < 300, status: response.status };
}

async function listSubscribers(env) {
  const out = []; let cursor;
  do {
    const page = await env.PUSH_KV.list({ prefix: subPrefix(), cursor, limit: 1000 });
    cursor = page.list_complete ? undefined : page.cursor;
    for (const item of page.keys) {
      let record = null;
      try { record = JSON.parse(await env.PUSH_KV.get(item.name) || 'null'); } catch (e) {}
      if (record && validateSubscription(record.subscription))
        out.push({ key: item.name, record });
    }
  } while (cursor);
  return out;
}
// Send events [{id, payload, urgency, want(prefs)}] with per-subscriber dedupe.
async function deliverEvents(env, events) {
  let subscribers = 0, sent = 0, removed = 0;
  for (const { key, record } of await listSubscribers(env)) {
    subscribers++;
    const prefs = cleanPrefs(record.prefs);
    const already = new Set(Array.isArray(record.sent) ? record.sent : []);
    let changed = false, dead = false;
    for (const event of events) {
      if (already.has(event.id) || (event.want && !event.want(prefs))) continue;
      try {
        const result = await sendPush(record, event.payload, env, event.urgency || 'normal');
        if (result.status === 404 || result.status === 410) {
          await env.PUSH_KV.delete(key); removed++; dead = true; break;
        }
        if (result.ok) { already.add(event.id); sent++; changed = true; }
      } catch (e) { /* retry next run */ }
    }
    if (changed && !dead) {
      record.sent = Array.from(already).slice(-200);
      record.updatedAt = new Date().toISOString();
      await env.PUSH_KV.put(key, JSON.stringify(record));
    }
  }
  return { subscribers, sent, removed };
}

function tzParts(tz, date = new Date()) {
  const parts = new Intl.DateTimeFormat('en-CA', { timeZone: tz, year: 'numeric',
    month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hourCycle: 'h23'
  }).formatToParts(date);
  const v = Object.fromEntries(parts.map((p) => [p.type, p.value]));
  return { date: v.year + '-' + v.month + '-' + v.day,
    minutes: Number(v.hour) * 60 + Number(v.minute) };
}
// Prayer + Hijri alerts. Worker cron runs every 5 minutes; a prayer is sent
// when local time is within [prayer, prayer+9min), deduped per subscriber/day.
// Hijri date alert once daily from 05:00 local. Times from Aladhan (same
// source/method defaults as the website: method 3 MWL, school 0, Ilorin default).
async function runPrayerCron(env) {
  if (!env.PUSH_KV || !env.VAPID_PRIVATE_JWK) return { ok: false, error: 'Push not configured' };
  const subs = await listSubscribers(env);
  if (!subs.length) return { ok: true, subscribers: 0, sent: 0 };
  // Group subscribers by location/settings so Aladhan is fetched once per group.
  const groups = new Map();
  for (const s of subs) {
    const p = cleanPrefs(s.record.prefs);
    const gk = [p.lat.toFixed(3), p.lng.toFixed(3), p.tz, p.method, p.school].join('|');
    if (!groups.has(gk)) groups.set(gk, { prefs: p, members: [] });
    groups.get(gk).members.push(s);
  }
  let sent = 0, removed = 0;
  for (const { prefs, members } of groups.values()) {
    const local = tzParts(prefs.tz);
    const [y, m, d] = local.date.split('-');
    const apiUrl = 'https://api.aladhan.com/v1/timings/' + d + '-' + m + '-' + y +
      '?latitude=' + prefs.lat + '&longitude=' + prefs.lng +
      '&method=' + prefs.method + '&school=' + prefs.school +
      '&timezonestring=' + encodeURIComponent(prefs.tz);
    let data = null;
    try {
      const r = await fetch(apiUrl, { headers: { accept: 'application/json' } });
      const j = await r.json();
      if (j && j.data && j.data.timings) data = j.data;
    } catch (e) {}
    if (!data) continue;
    const events = [];
    for (const name of ['Fajr', 'Dhuhr', 'Asr', 'Maghrib', 'Isha']) {
      const hm = String(data.timings[name] || '').slice(0, 5).split(':');
      if (hm.length !== 2) continue;
      const at = Number(hm[0]) * 60 + Number(hm[1]);
      if (local.minutes >= at && local.minutes < at + 10) {
        events.push({ id: 'prayer:' + local.date + ':' + name, urgency: 'high',
          want: (p) => p.prayer,
          payload: { title: 'Time for ' + name + ' prayer',
            body: name + ' is at ' + String(data.timings[name]).slice(0, 5) +
              ' (' + prefs.tz.replace('_', ' ') + '). May Allah accept your prayer.',
            url: '/#prayer', tag: 'prayer-' + name.toLowerCase(), icon: SITE_ICON } });
      }
    }
    const hijri = data.date && data.date.hijri;
    if (hijri && local.minutes >= 300 && local.minutes < 720) {
      const hijriText = hijri.day + ' ' + hijri.month.en + ' ' + hijri.year + ' AH';
      events.push({ id: 'hijri:' + local.date, want: (p) => p.hijri,
        payload: { title: 'Islamic date: ' + hijriText,
          body: 'Today is ' + hijriText + '. Open Islamic Daily Drive for prayer times and duas.',
          url: '/', tag: 'hijri-date', icon: SITE_ICON } });
    }
    if (!events.length) continue;
    // Deliver only to this group's members (reuse dedupe logic inline).
    for (const { key, record } of members) {
      const p = cleanPrefs(record.prefs);
      const already = new Set(Array.isArray(record.sent) ? record.sent : []);
      let changed = false, dead = false;
      for (const event of events) {
        if (already.has(event.id) || (event.want && !event.want(p))) continue;
        try {
          const result = await sendPush(record, event.payload, env, event.urgency || 'normal');
          if (result.status === 404 || result.status === 410) {
            await env.PUSH_KV.delete(key); removed++; dead = true; break;
          }
          if (result.ok) { already.add(event.id); sent++; changed = true; }
        } catch (e) {}
      }
      if (changed && !dead) {
        record.sent = Array.from(already).slice(-200);
        record.updatedAt = new Date().toISOString();
        await env.PUSH_KV.put(key, JSON.stringify(record));
      }
    }
  }
  return { ok: true, subscribers: subs.length, sent, removed };
}
// Daily update announcement: when a redeploy bumps UPDATE_STATE.version, the
// next daily cron sends one batched alert. First run only records the version
// so existing content never spams new subscribers.
async function runUpdatesCron(env) {
  if (!env.PUSH_KV || !env.VAPID_PRIVATE_JWK) return { ok: false, error: 'Push not configured' };
  const announced = await env.PUSH_KV.get(stateKey('announced-version'));
  if (!announced) {
    await env.PUSH_KV.put(stateKey('announced-version'), UPDATE_STATE.version);
    return { ok: true, firstRun: true, version: UPDATE_STATE.version, sent: 0 };
  }
  if (announced === UPDATE_STATE.version)
    return { ok: true, version: UPDATE_STATE.version, sent: 0 };
  const result = await deliverEvents(env, [{
    id: 'update:' + UPDATE_STATE.version, want: (p) => p.updates,
    payload: { title: UPDATE_STATE.title, body: UPDATE_STATE.body,
      url: UPDATE_STATE.url || '/', tag: SITE_ID + '-update', icon: SITE_ICON }
  }]);
  await env.PUSH_KV.put(stateKey('announced-version'), UPDATE_STATE.version);
  return { ok: true, version: UPDATE_STATE.version, ...result };
}
async function runPushCron(env) {
  return PUSH_KIND === 'prayer' ? runPrayerCron(env) : runUpdatesCron(env);
}
