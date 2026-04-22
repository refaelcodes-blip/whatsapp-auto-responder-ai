"""
WhatsApp webhook simulator for local n8n testing.

Sends an Evolution API-shaped MESSAGES_UPSERT payload to a locally running
n8n webhook, so you can iterate without receiving a real WhatsApp message.

Usage:
    python send_test_message.py "Hello"
    python send_test_message.py "How much does it cost?" --chat 15551234567
    python send_test_message.py --preset human_request
    python send_test_message.py --preset support

Prereqs:
    pip install requests python-dotenv
    n8n running locally, workflow activated or listening on test webhook.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import uuid
from pathlib import Path
from urllib.parse import urlencode

try:
    import requests
except ImportError:
    print("ERROR: 'requests' not installed. Run: pip install requests", file=sys.stderr)
    sys.exit(1)

try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).with_name(".env"))
except ImportError:
    pass

CONFIG_PATH = Path(__file__).with_name("config.json")

PRESETS = {
    "greeting": "Hello!",
    "hours": "What time are you open on Friday?",
    "pricing": "How much is the monthly subscription?",
    "support": "My payment failed, money was charged, and the order did not go through.",
    "human_request": "Please connect me with a human operator.",
    "other": "Can you ship this to another city?",
}


def load_config() -> dict:
    if not CONFIG_PATH.exists():
        print(f"ERROR: config.json not found at {CONFIG_PATH}", file=sys.stderr)
        sys.exit(1)
    return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))


def build_payload(text: str, chat_id: str, instance_name: str) -> dict:
    """Build an Evolution API MESSAGES_UPSERT webhook payload."""
    timestamp = int(time.time())
    remote_jid = f"{chat_id}@s.whatsapp.net"
    return {
        "event": "MESSAGES_UPSERT",
        "instance": instance_name,
        "data": {
            "key": {
                "remoteJid": remote_jid,
                "fromMe": False,
                "id": uuid.uuid4().hex.upper(),
            },
            "pushName": "Test Client",
            "message": {
                "conversation": text,
            },
            "messageType": "conversation",
            "messageTimestamp": timestamp,
        },
        "destination": "http://localhost:5678/webhook/whatsapp-incoming",
        "date_time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(timestamp)),
        "sender": remote_jid,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Simulate an Evolution API webhook to local n8n")
    ap.add_argument("message", nargs="?", help="Message text to send")
    ap.add_argument("--preset", choices=sorted(PRESETS), help="Use a canned test message")
    ap.add_argument("--chat", default="15551234567", help="Client phone (digits only, default 15551234567)")
    ap.add_argument("--host", default=os.getenv("N8N_WEBHOOK_BASE", "http://localhost:5678"))
    ap.add_argument(
        "--mode",
        choices=["test", "prod"],
        default="test",
        help="'test' hits /webhook-test/<path>; 'prod' hits /webhook/<path>",
    )
    ap.add_argument(
        "--secret",
        default=os.getenv("WEBHOOK_SECRET_TOKEN", ""),
        help="Optional secret token sent as ?token= for webhook verification",
    )
    args = ap.parse_args()

    if not args.message and not args.preset:
        ap.error("Provide a message or --preset")

    text = args.message or PRESETS[args.preset]
    cfg = load_config()
    webhook_path = cfg["webhook"]["path"]
    instance_name = os.getenv("EVOLUTION_INSTANCE_NAME", "portfolio-demo")

    path_prefix = "webhook-test" if args.mode == "test" else "webhook"
    url = f"{args.host.rstrip('/')}/{path_prefix}/{webhook_path}"
    if args.secret:
        url = f"{url}?{urlencode({'token': args.secret})}"
    display_url = url.replace(args.secret, "<redacted>") if args.secret else url

    payload = build_payload(text, args.chat, instance_name)

    print(f"-> POST {display_url}")
    print(f"  message: {ascii(text)}  chat: {args.chat}")
    try:
        resp = requests.post(url, json=payload, timeout=30)
    except requests.exceptions.ConnectionError as e:
        print(f"ERROR: cannot reach n8n at {args.host} - is it running? ({e})", file=sys.stderr)
        return 2

    print(f"<- {resp.status_code} {resp.reason}")
    ctype = resp.headers.get("content-type", "")
    if "application/json" in ctype:
        try:
            print(json.dumps(resp.json(), ensure_ascii=True, indent=2))
        except ValueError:
            print(resp.text)
    else:
        print(resp.text[:2000])

    return 0 if resp.ok else 1


if __name__ == "__main__":
    sys.exit(main())
