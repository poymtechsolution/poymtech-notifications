# POYMTECH phone notifications — all websites (29 Dec 2026)

Real Web Push (phone notification bar, site can be closed) added to four sites.
NaijaOpportunity has its own push system (separate KV/VAPID) — do not mix.

## Live sites
- Islamic Daily Drive — https://islamic-daily-drive.islamicdailydrive.workers.dev/
  Prayer alerts (Fajr/Dhuhr/Asr/Maghrib/Isha) + morning Hijri date alert.
  Worker cron `*/5 * * * *`. Times from Aladhan API, method 3 (MWL), school 0 —
  same defaults as the website. Subscriber location from phone GPS on enable;
  fallback Ilorin (8.4966, 4.5421), Africa/Lagos. Shop is now All 19
  (herbs book + sample live, verified 29 Dec 2026).
- POYMTECH Free Courses — https://poymtech-free-courses.islamicdailydrive.workers.dev/
  Daily-update alert, cron `30 7 * * *` UTC = 08:30 Lagos (after 08:00 update).
  Page/assets fetched from public GitHub repo
  poymtechsolution/poymtech-free-courses (daily update syncs it; live within
  ~5 min cache), KV fallback copy `free:content:index`. 18,831 verified live.
- POYMTECH Teachers — https://poymtech-teachers.islamicdailydrive.workers.dev/
  Daily-update alert, cron `30 7 * * *` UTC. Page HTML in KV
  `teachers:content:index`.
- POYMTECH Converter — https://poymtech-converter.islamicdailydrive.workers.dev/
  Daily-update alert, cron `30 7 * * *` UTC. Page/assets embedded in worker.

Each site: 🔔 "Phone alerts" button (bottom right) → Turn on → Allow →
test notification sent immediately; Send test / Turn off buttons after.
Routes: `/sw.js`, `/manifest.webmanifest`, `/icon-512.png`,
`/api/push/health`, `/api/push/subscribe|unsubscribe|test`.

## Infrastructure (do not break on redeploy)
- Shared KV namespace `poymtech-notifications`
  (id in `kv-id.txt`), binding `PUSH_KV` on all four workers.
  Keys prefixed per site: `<site>:sub:<hash>`, `<site>:state:*`,
  `<site>:content:index`.
- One VAPID keypair for the four sites. Public key in `vapid-public.txt`
  (also in each worker + health endpoint). Private key ONLY as Worker
  secret `VAPID_PRIVATE_JWK` on each worker — never in files/chat.
- Redeploy with `deploy_worker.py` (one approval per site): it PUTs the
  script with `keep_bindings:["secret_text"]` + PUSH_KV binding and re-sets
  the cron trigger. Any other deploy method must preserve all three.
- **Account cron limit: Workers Free = 5 cron triggers total, now FULL**
  (NaijaOpportunity, Islamic, Free Courses, Teachers, Converter).
  No new worker cron without removing one or upgrading the plan.

## Daily updates → phone alert
Update-alert sites announce only when `UPDATE_STATE.version` in
`build_sites.py` changes: bump version + title/body, rebuild, redeploy that
site; next 08:30 Lagos cron sends ONE batched alert to subscribers.
First run after a fresh KV only records the version (no spam).
- Free Courses: daily 08:00 Muse cron verifies/adds courses, syncs GitHub
  (site updates automatically), then bump version + redeploy for the alert.
- NaijaOpportunity: daily ~07:39 Muse cron (jobs/scholarships/grants,
  verified official listings only) — its own push sends new/closing alerts.
- Teachers: daily curriculum watch inside the 09:00 website check;
  bump version + redeploy only on a real verified change.
- Islamic/Converter: no daily content cron; covered by 09:00 check
  (all 5 sites + `/api/push/health`, `/sw.js`, manifest).

## Updating Islamic / Teachers page content (KV-seeded)
Their index.html lives in KV, not in the worker. To publish a new page:
1. Edit `islamic-daily-drive-all19/index.html` or
   `poymtech-teachers-lesson-notes/index.html`.
2. Upload the file(s) with remote-storage (1-hour link, distinct names),
   deploy a temporary seeder worker bound to PUSH_KV that fetches the
   link(s), title-checks, writes `<site>:content:index`, then DELETE the
   seeder (frees the cron slot). Pattern: `seeder-worker.js` (update URLs).
3. Verify live title/content + `/api/push/health`.
GitHub sync still owed: islamic-daily-drive-website repo is older (All 17);
sync All-19 index there when GitHub access is available, then Islamic could
switch to GitHub-fetch like Free Courses.

## Build / deploy commands
```
cd ~/workspace/your_files/poymtech-notifications
python3 build_sites.py $(cat vapid-public.txt)            # all four
python3 deploy_worker.py islamic-daily-drive ../islamic-daily-drive-all19/worker.js "*/5 * * * *" $(cat kv-id.txt)
python3 deploy_worker.py poymtech-free-courses ../poymtech-free-courses/worker.js "30 7 * * *" $(cat kv-id.txt)
python3 deploy_worker.py poymtech-teachers ../poymtech-teachers-lesson-notes/worker.js "30 7 * * *" $(cat kv-id.txt)
python3 deploy_worker.py poymtech-converter ../poymtech-converter/worker.js "30 7 * * *" $(cat kv-id.txt)
```
Free Courses / Converter `build-worker.py` now delegate here (old builders
kept inside as reference strings — running them would remove notifications).

## Honest limits
- Alerts only reach phones that tapped Turn on + Allow on that site
  (each site separately). Blocked permission must be fixed in browser settings.
- Prayer alert fires within ~10 minutes after the prayer time (5-min cron),
  not to the second. Local masjid timetable may differ by minutes.
- Hijri alert from 05:00 local, calculated date; local moon sighting may differ.
- Needs a real phone test by Basheer per site (enable + test in notification bar);
  server health + local worker tests passed, no real-device subscription yet.
- Push depends on the phone browser's push service (FCM/Mozilla/Apple);
  expired subscriptions are removed automatically.
