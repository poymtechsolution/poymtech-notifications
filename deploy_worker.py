#!/usr/bin/env python3
"""Deploy one worker.js via Cloudflare connector execute in ONE approval:
gzip+base64 the code into the execute call, decompress in the sandbox,
PUT multipart with PUSH_KV + VAPID secret inherit bindings, set cron trigger.
Usage: deploy_worker.py <worker-name> <worker.js path> <cron> <kv-id>
Prints connector output. Never prints secrets (none are in the code)."""
import base64, gzip, json, subprocess, sys
from pathlib import Path

worker, path, cron, kv_id = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4]
no_secret = len(sys.argv) > 5 and sys.argv[5] == "--no-secret"
bindings = "[{ type: 'kv_namespace', name: 'PUSH_KV', namespace_id: %s }]" % json.dumps(kv_id)
code_b64 = base64.b64encode(gzip.compress(Path(path).read_bytes(), 9)).decode()
js = """async () => {
  const gz = Uint8Array.from(atob(%s), c => c.charCodeAt(0));
  const code = await new Response(new Response(gz.buffer).body
    .pipeThrough(new DecompressionStream('gzip'))).text();
  const metadata = { main_module: 'worker.js', compatibility_date: '2025-01-01',
    keep_bindings: ['secret_text'],
    bindings: %s };
  const form = new FormData();
  form.append('metadata', new Blob([JSON.stringify(metadata)], {type:'application/json'}));
  form.append('worker.js', new Blob([code], {type:'application/javascript+module'}), 'worker.js');
  const put = await cloudflare.request({ method:'PUT',
    path:`/accounts/${accountId}/workers/scripts/%s`, body: form });
  const sched = await cloudflare.request({ method:'PUT',
    path:`/accounts/${accountId}/workers/scripts/%s/schedules`,
    body: [{ cron: %s }] });
  return { deployed: put.success, codeLength: code.length,
           schedules: sched.success, cron: %s };
}""" % (json.dumps(code_b64), bindings, worker, worker,
       json.dumps(cron), json.dumps(cron))
args = json.dumps({"code": js})
print("execute argument bytes:", len(args), file=sys.stderr)
r = subprocess.run(["/opt/hatch/bin/cloudflare", "execute",
                    "--arguments-json", args],
                   capture_output=True, text=True, timeout=300)
print(r.stdout)
print(r.stderr, file=sys.stderr)
sys.exit(r.returncode)
