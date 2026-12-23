#!/usr/bin/env python3
"""Deploys the fuel relay to Cloudflare (free plan): KV namespace, worker, secrets, 30-minute schedule, workers.dev address.
Needs ~/.cloudflare/token (Workers + KV edit) and ~/.fuelfinder/client_id + client_secret. Nothing secret is printed.
Usage: python3 relay/deploy.py           (add --run to trigger a first refresh straight away is not possible via API;
                                           the schedule fires within 30 minutes)"""
import json, os, sys, uuid, urllib.request, urllib.error

API = "https://api.cloudflare.com/client/v4"
NAME = "fuel-relay"
HERE = os.path.dirname(os.path.abspath(__file__))
TOKEN = open(os.path.expanduser("~/.cloudflare/token")).read().strip()


def call(m, p, body=None, raw=None, ct="application/json"):
    d = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    rq = urllib.request.Request(API + p, data=d, method=m, headers={"Authorization": f"Bearer {TOKEN}", "Content-Type": ct})
    try:
        with urllib.request.urlopen(rq, timeout=60) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        return json.load(e)


def need(r, what):
    if not r.get("success"):
        print(what, "failed:", json.dumps(r.get("errors"))[:400]); sys.exit(1)
    return r.get("result")


acc = need(call("GET", "/accounts"), "accounts")[0]["id"]
ns = next((n["id"] for n in need(call("GET", f"/accounts/{acc}/storage/kv/namespaces?per_page=100"), "list KV") if n["title"] == "fuel-data"), None)
if not ns:
    ns = need(call("POST", f"/accounts/{acc}/storage/kv/namespaces", {"title": "fuel-data"}), "create KV")["id"]
b = uuid.uuid4().hex
meta = json.dumps({"main_module": "worker.js", "compatibility_date": "2024-09-23",
                   "bindings": [{"type": "kv_namespace", "name": "FUEL", "namespace_id": ns}], "keep_bindings": ["secret_text"]})
code = open(os.path.join(HERE, "worker.js"), "rb").read()
raw = (f'--{b}\r\nContent-Disposition: form-data; name="metadata"\r\nContent-Type: application/json\r\n\r\n{meta}\r\n').encode() + \
      (f'--{b}\r\nContent-Disposition: form-data; name="worker.js"; filename="worker.js"\r\nContent-Type: application/javascript+module\r\n\r\n').encode() + \
      code + f"\r\n--{b}--\r\n".encode()
need(call("PUT", f"/accounts/{acc}/workers/scripts/{NAME}", raw=raw, ct=f"multipart/form-data; boundary={b}"), "upload")
print("worker uploaded")
for n, f in [("FF_ID", "client_id"), ("FF_SECRET", "client_secret")]:
    need(call("PUT", f"/accounts/{acc}/workers/scripts/{NAME}/secrets",
              {"name": n, "text": open(os.path.expanduser(f"~/.fuelfinder/{f}")).read().strip(), "type": "secret_text"}), "secret")
key_file = os.path.expanduser("~/.fuelfinder/run_key")
if not os.path.exists(key_file):
    open(key_file, "w").write(uuid.uuid4().hex + uuid.uuid4().hex); os.chmod(key_file, 0o600)
need(call("PUT", f"/accounts/{acc}/workers/scripts/{NAME}/secrets", {"name": "RUN_KEY", "text": open(key_file).read().strip(), "type": "secret_text"}), "run key")
print("secrets saved")
need(call("PUT", f"/accounts/{acc}/workers/scripts/{NAME}/schedules", [{"cron": "0-3,30-33 * * * *"}, {"cron": "5-10 3 * * *"}]), "schedule")
print("schedule: price slices at :00-:03 and :30-:33, stations 03:05-03:10 UTC")
need(call("POST", f"/accounts/{acc}/workers/scripts/{NAME}/subdomain", {"enabled": True}), "subdomain")
sub = need(call("GET", f"/accounts/{acc}/workers/subdomain"), "subdomain name")["subdomain"]
print(f"RELAY https://{NAME}.{sub}.workers.dev")
