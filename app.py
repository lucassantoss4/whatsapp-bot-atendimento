#!/usr/bin/env python3
"""WhatsApp Cloud API webhook — atendimento automático por palavra-chave.

Prototype only. Python standard library only (no Flask/FastAPI dependency).
Receives Meta webhooks, matches keywords (OPENWORKER, ORCA, menu 1-4,
greetings) and replies with the repo link via the Cloud API.

DO NOT put real tokens in this file. Use environment variables:
  WHATSAPP_TOKEN    - permanent token (system user), never the 24h test token
  PHONE_NUMBER_ID   - phone number ID from WhatsApp > API Setup
  VERIFY_TOKEN      - any secret string you invent; must match Meta's setting
  APP_SECRET        - optional, app secret for X-Hub-Signature-256 check
  GRAPH_API_VERSION - default v23.0
  PORT              - default 8000
  DRY_RUN           - set to 1 to log replies without calling Meta (for tests)

Run:  python3 app.py
Test: python3 test_webhook.py   (starts the server with DRY_RUN=1)
"""
import hashlib
import hmac
import json
import os
import re
import unicodedata
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib import request as urlrequest
from urllib.error import HTTPError

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
KEYWORDS_PATH = os.path.join(BASE_DIR, "keywords.json")
LOG_PATH = os.path.join(BASE_DIR, "messages.jsonl")
SEEN_PATH = os.path.join(BASE_DIR, "seen_ids.json")

VERIFY_TOKEN = os.environ.get("VERIFY_TOKEN", "troque-este-token")
WHATSAPP_TOKEN = os.environ.get("WHATSAPP_TOKEN", "")
PHONE_NUMBER_ID = os.environ.get("PHONE_NUMBER_ID", "")
APP_SECRET = os.environ.get("APP_SECRET", "")
GRAPH_API_VERSION = os.environ.get("GRAPH_API_VERSION", "v23.0")
DRY_RUN = os.environ.get("DRY_RUN", "") == "1"
PORT = int(os.environ.get("PORT", "8000"))

GREETINGS = {"OI", "OLA", "HELLO", "HEY", "BOM DIA", "BOA TARDE", "BOA NOITE"}


def load_keywords():
    with open(KEYWORDS_PATH, encoding="utf-8") as f:
        return json.load(f)


def log_event(event):
    event = {"ts": datetime.now(timezone.utc).isoformat(), **event}
    with open(LOG_PATH, "a", encoding="utf-8") as f:
        f.write(json.dumps(event, ensure_ascii=False) + "\n")


def load_seen():
    try:
        with open(SEEN_PATH, encoding="utf-8") as f:
            return set(json.load(f))
    except (FileNotFoundError, json.JSONDecodeError):
        return set()


def save_seen(seen):
    # Keep the file bounded: last 5,000 ids are plenty for dedupe.
    with open(SEEN_PATH, "w", encoding="utf-8") as f:
        json.dump(sorted(seen)[-5000:], f)


def normalize(text):
    """Upper-case, strip accents/punctuation, collapse spaces."""
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = re.sub(r"[^A-Z0-9 ]", " ", text.upper())
    return re.sub(r"\s+", " ", text).strip()


def match_reply(text, keywords):
    """Return the reply text for an inbound message, or None to ignore."""
    norm = normalize(text)
    if not norm:
        return None
    # Exact keyword first (OPENWORKER, ORCA, ...).
    for key, proj in keywords.get("projetos", {}).items():
        if key in norm.split():
            return proj["resposta"]
    # Menu options.
    if norm in ("1", "ULTIMO", "ULTIMO PROJETO"):
        return keywords["menu_1"]
    if norm in ("2", "PROJETOS", "TODOS", "TODOS OS PROJETOS"):
        return keywords["menu_2"]
    if norm in ("3", "PARCERIA", "TRABALHO"):
        return keywords["menu_3"]
    if norm in ("4", "FALAR", "FALAR COM O LUCAS", "HUMANO", "ATENDENTE"):
        return keywords["menu_4"]
    # Greetings -> menu.
    if norm in GREETINGS or norm.startswith("OI "):
        return keywords["saudacao"]
    # Anything else: help, once per message (never silent-ignore a human).
    return keywords["fallback"]


def send_whatsapp(to_wa_id, text):
    """Send a free-form text reply (only valid inside the 24h window)."""
    if DRY_RUN:
        log_event({"direction": "out", "to": to_wa_id, "text": text,
                   "dry_run": True})
        return {"dry_run": True}
    if not WHATSAPP_TOKEN or not PHONE_NUMBER_ID:
        raise RuntimeError("WHATSAPP_TOKEN / PHONE_NUMBER_ID not set")
    url = (f"https://graph.facebook.com/{GRAPH_API_VERSION}/"
           f"{PHONE_NUMBER_ID}/messages")
    payload = json.dumps({
        "messaging_product": "whatsapp",
        "recipient_type": "individual",
        "to": to_wa_id,
        "type": "text",
        "text": {"preview_url": False, "body": text},
    }).encode()
    req = urlrequest.Request(
        url, data=payload,
        headers={"Authorization": f"Bearer {WHATSAPP_TOKEN}",
                 "Content-Type": "application/json"},
        method="POST")
    try:
        with urlrequest.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read())
    except HTTPError as e:
        body = e.read().decode(errors="replace")
        log_event({"direction": "out_error", "to": to_wa_id,
                   "http_status": e.code, "error_body": body})
        # 131047 = outside the 24h customer-service window: free-form text
        # is rejected. Only an approved template may be sent then.
        if "131047" in body:
            log_event({"direction": "out_error", "to": to_wa_id,
                       "note": "window closed (131047): send an approved "
                               "template instead of free-form text"})
        raise


def verify_signature(raw_body, signature_header):
    if not APP_SECRET:
        return True  # no secret configured: accept (log a warning)
    if not signature_header or not signature_header.startswith("sha256="):
        return False
    expected = hmac.new(APP_SECRET.encode(), raw_body,
                        hashlib.sha256).hexdigest()
    return hmac.compare_digest("sha256=" + expected, signature_header)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass  # keep stdout clean; everything goes to messages.jsonl

    def _send(self, code, body=b"", content_type="text/plain"):
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if body:
            self.wfile.write(body)

    def do_GET(self):
        # Meta webhook verification: GET /webhook?hub.mode=subscribe
        # &hub.verify_token=<VERIFY_TOKEN>&hub.challenge=<challenge>
        from urllib.parse import parse_qs, urlparse
        qs = parse_qs(urlparse(self.path).query)
        mode = qs.get("hub.mode", [""])[0]
        token = qs.get("hub.verify_token", [""])[0]
        challenge = qs.get("hub.challenge", [""])[0]
        if mode == "subscribe" and token == VERIFY_TOKEN and challenge:
            self._send(200, challenge.encode())
        else:
            self._send(403, b"verification failed")

    def do_POST(self):
        if not self.path.startswith("/webhook"):
            self._send(404, b"not found")
            return
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length)
        if not verify_signature(raw, self.headers.get("X-Hub-Signature-256")):
            self._send(403, b"bad signature")
            return
        # Meta requires a fast 200; reply first, process after is also fine
        # for this prototype, but we process inline (fast, single reply).
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError:
            self._send(400, b"bad json")
            return
        self._send(200, b"ok")
        self.process_payload(payload)

    def process_payload(self, payload):
        keywords = load_keywords()
        seen = load_seen()
        changed = False
        for entry in payload.get("entry", []):
            for change in entry.get("changes", []):
                value = change.get("value", {})
                for msg in value.get("messages", []):
                    if msg.get("type") != "text":
                        continue  # ignore media, reactions, stickers, etc.
                    msg_id = msg.get("id")
                    if not msg_id or msg_id in seen:
                        continue  # duplicate delivery from Meta
                    seen.add(msg_id)
                    changed = True
                    from_id = msg.get("from", "")
                    text = msg.get("text", {}).get("body", "")
                    log_event({"direction": "in", "from": from_id,
                               "message_id": msg_id, "text": text})
                    reply = match_reply(text, keywords)
                    if reply is None:
                        continue
                    try:
                        send_whatsapp(from_id, reply)
                    except Exception as e:  # noqa: BLE001 - logged, not fatal
                        log_event({"direction": "out_error", "to": from_id,
                                   "message_id": msg_id, "error": str(e)})
        if changed:
            save_seen(seen)


if __name__ == "__main__":
    if not APP_SECRET:
        print("WARNING: APP_SECRET not set — signature check is off. "
              "Set it before going live.")
    if DRY_RUN:
        print("DRY_RUN=1 — replies are logged, not sent to Meta.")
    server = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    print(f"WhatsApp webhook listening on :{PORT}  (GET/POST /webhook)")
    server.serve_forever()
