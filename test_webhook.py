#!/usr/bin/env python3
"""Local tests for app.py — no Meta credentials needed (DRY_RUN=1).

Starts the server on a test port, then:
 1. GET verification with the right token  -> 200 + challenge
 2. GET verification with the wrong token  -> 403
 3. POST a simulated Meta webhook with OPENWORKER -> reply logged (dry-run)
 4. POST the same message id again        -> ignored (dedupe)
 5. POST a greeting "oi"                  -> menu reply logged
 6. POST a non-text message (image)       -> ignored
Prints PASS/FAIL per check and exits non-zero on failure.
"""
import json
import os
import subprocess
import sys
import time
import urllib.request
import urllib.error

PORT = 18099
BASE = f"http://127.0.0.1:{PORT}"
DIR = os.path.dirname(os.path.abspath(__file__))
LOG = os.path.join(DIR, "messages.jsonl")
SEEN = os.path.join(DIR, "seen_ids.json")
failures = []


def check(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name + (f" — {extra}" if extra and not cond else ""))
    if not cond:
        failures.append(name)


def http(method, path, body=None):
    req = urllib.request.Request(BASE + path, method=method,
                                 data=body.encode() if body else None)
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()


def webhook_payload(msg_id, from_id, text=None, msg_type="text"):
    msg = {"from": from_id, "id": msg_id, "timestamp": "1796830000",
           "type": msg_type}
    if msg_type == "text":
        msg["text"] = {"body": text}
    return json.dumps({"object": "whatsapp_business_account", "entry": [{
        "id": "123", "changes": [{"field": "messages", "value": {
            "messaging_product": "whatsapp",
            "metadata": {"display_phone_number": "5511939267033",
                         "phone_number_id": "test"},
            "messages": [msg]}}]}]})


def main():
    for p in (LOG, SEEN):
        if os.path.exists(p):
            os.remove(p)
    env = dict(os.environ, VERIFY_TOKEN="token-teste", DRY_RUN="1",
               PORT=str(PORT))
    proc = subprocess.Popen([sys.executable, os.path.join(DIR, "app.py")],
                            env=env, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True)
    try:
        for _ in range(50):
            try:
                http("GET", "/webhook?hub.mode=subscribe&hub.verify_token=token-teste&hub.challenge=abc")
                break
            except Exception:
                time.sleep(0.1)

        status, body = http("GET", "/webhook?hub.mode=subscribe&hub.verify_token=token-teste&hub.challenge=desafio123")
        check("GET verification ok returns challenge", status == 200 and body == "desafio123", f"{status} {body}")
        status, _ = http("GET", "/webhook?hub.mode=subscribe&hub.verify_token=errado&hub.challenge=x")
        check("GET verification wrong token -> 403", status == 403, str(status))

        status, _ = http("POST", "/webhook", webhook_payload("wamid.1", "5511999990001", "OPENWORKER"))
        check("POST OPENWORKER -> 200", status == 200, str(status))
        time.sleep(0.5)
        status, _ = http("POST", "/webhook", webhook_payload("wamid.1", "5511999990001", "OPENWORKER"))
        check("POST duplicate id -> 200 (ignored)", status == 200, str(status))
        status, _ = http("POST", "/webhook", webhook_payload("wamid.2", "5511999990002", "oi"))
        check("POST greeting oi -> 200", status == 200, str(status))
        status, _ = http("POST", "/webhook", webhook_payload("wamid.3", "5511999990003", msg_type="image"))
        check("POST image (non-text) -> 200 (ignored)", status == 200, str(status))

        time.sleep(0.5)
        lines = [json.loads(l) for l in open(LOG, encoding="utf-8")]
        inbound = [l for l in lines if l.get("direction") == "in"]
        outbound = [l for l in lines if l.get("direction") == "out"]
        check("2 inbound logged (OPENWORKER + oi)", len(inbound) == 2, str(len(inbound)))
        check("2 outbound logged (link + menu)", len(outbound) == 2, str(len(outbound)))
        check("OPENWORKER reply contains repo link",
              any("github.com/andrewyng/openworker" in o.get("text", "") for o in outbound))
        check("greeting reply contains menu",
              any("1" in o.get("text", "") and "Último projeto" in o.get("text", "") or "Link do último projeto" in o.get("text", "") for o in outbound))
        check("duplicate message not logged twice",
              sum(1 for l in inbound if l.get("message_id") == "wamid.1") == 1)
        check("image message not logged as inbound",
              not any(l.get("message_id") == "wamid.3" for l in inbound))
    finally:
        proc.terminate()
        proc.wait(timeout=5)

    print(f"\n{len(failures)} failure(s)" if failures else "\nAll checks passed.")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
