# Architecture - WhatsApp Auto-Responder with AI

## High-Level Flow

```text
Customer WhatsApp account
        |
        v
Evolution API (self-hosted WhatsApp gateway)
        |
        v
n8n webhook: POST /webhook/whatsapp-incoming?token=<secret>
        |
        v
Verify & Normalize
        |  - checks shared webhook token
        |  - checks Evolution instance name
        |  - normalizes chat_id, phone, sender_name, message_text, message_type
        v
Filter: Text Message?
        |-- false --> Skip Non-Text --> Respond 200
        |
        v
Gemini: Intent + Reply
        |
        v
Parse & Route
        |  - parses Gemini JSON
        |  - applies deterministic templates
        |  - falls back to heuristics if Gemini is unavailable
        v
Route by Intent
        |-- escalation --> Telegram operator alert --> Send WhatsApp Reply
        |-- template -------------------------------> Send WhatsApp Reply
        |-- ai -------------------------------------> Send WhatsApp Reply
        v
Log to Google Sheets
        v
Backup to JSONL
        v
Respond 200 to Evolution API
```

## Workflow Nodes

| # | Node | n8n type | Purpose |
|---|---|---|---|
| 1 | Webhook Incoming | `webhook` | Receives Evolution API webhook calls and waits for the final response node |
| 2 | Verify & Normalize | `code` | Verifies token and instance, then normalizes incoming payload fields |
| 3 | Filter: Text Message? | `if` | Allows inbound text messages only and ignores messages sent by the bot itself |
| 4 | Gemini: Intent + Reply | `httpRequest` | Calls Gemini with a structured JSON response schema |
| 5 | Parse & Route | `code` | Parses LLM JSON, applies fallback heuristics, and prepares response text |
| 6 | Route by Intent | `switch` | Splits flow into escalation, template, and AI reply paths |
| 7 | Notify Operator (Telegram) | `telegram` | Sends operator alert only for escalations |
| 8 | Send WhatsApp Reply | `httpRequest` | Sends the selected reply through Evolution API |
| 9 | Log to Google Sheets | `googleSheets` | Appends the conversation row to the `Conversations` tab |
| 10 | Backup to JSONL | `code` | Appends an offline backup line to `logs/conversation-log.jsonl` |
| 11 | Respond 200 | `respondToWebhook` | Returns `{status:"ok"}` to Evolution API |
| - | Skip Non-Text | `code` | Produces a skipped result for unsupported messages |
| - | Respond Skip | `respondToWebhook` | Returns 200 OK for skipped events |

## Webhook Verification and Threat Model

Evolution API webhooks are protected in this demo by two checks:

1. **Shared query/header secret**: the webhook URL contains `?token=<WEBHOOK_SECRET_TOKEN>`. The `Verify & Normalize` node also accepts `X-Webhook-Secret`.
2. **Instance check**: the workflow compares the incoming `instance` value to `EVOLUTION_INSTANCE_NAME` when present.

If verification fails, the item is marked `__verified=false` and is rejected by the filter node.

Production hardening ideas:

- Put n8n and Evolution API behind a reverse proxy.
- Restrict access to n8n webhooks by network allowlist where possible.
- Add HMAC verification at the proxy layer if the gateway supports it.
- Rotate webhook secrets and Evolution API keys regularly.
- Avoid logging raw payloads that may contain personal data.

## Google Sheets Data Model

The workflow writes one row per processed message to the `Conversations` tab.

| Column | Type | Example |
|---|---|---|
| timestamp | ISO string | `2026-04-22T09:15:42.000Z` |
| chat_id | string | `15551234567@s.whatsapp.net` |
| phone | string | `15551234567` |
| sender_name | string | `Jane Customer` |
| direction | enum | `inbound` |
| intent | enum | `greeting`, `pricing`, `support` |
| confidence | number | `0.92` |
| needs_human | boolean | `FALSE` |
| category | enum | `template`, `ai`, `escalation` |
| response_source | string | `gemini`, `template:greeting`, `heuristic:pricing` |
| message_text | string | Original customer message |
| reply_text | string | Reply sent by the bot |

## JSONL Backup Format

Each line in `logs/conversation-log.jsonl` is one JSON object:

```json
{"ts":"2026-04-22T09:15:42.123Z","event_ts":"2026-04-22T09:15:40.000Z","chat_id":"15551234567@s.whatsapp.net","phone":"15551234567","sender_name":"Jane Customer","direction":"inbound","intent":"pricing","confidence":0.92,"needs_human":false,"category":"ai","response_source":"gemini","message_text":"How much does it cost?","reply_text":"Pricing depends on the plan and number of users."}
```

Useful commands:

```bash
# Last 20 records
tail -n 20 logs/conversation-log.jsonl | jq .

# Escalations only
jq -c 'select(.category=="escalation")' logs/conversation-log.jsonl
```

## Escalation Data Flow

```text
Customer: "I need to talk to a human"
        |
        v
Gemini: {intent:"human_request", needs_human:true, confidence:0.98}
        |
        v
Parse & Route: category="escalation", reply_text=template:escalation_ack
        |
        v
Route by Intent -> Notify Operator (Telegram)
        |
        v
Send WhatsApp Reply -> Log to Google Sheets -> Backup to JSONL
```

The operator receives a Telegram alert and continues the conversation manually in the linked WhatsApp client if needed.

## Decision Log

**Why Gemini?**
Gemini's free tier is enough for a portfolio demo and supports structured JSON responses with a simple REST call.

**Why Evolution API instead of a paid WhatsApp gateway?**
Evolution API is self-hosted, free to run locally, and exposes the REST API and webhook shape needed for this integration demo.

**Why query-secret verification instead of HMAC?**
It works out of the box with a simple webhook URL and clearly demonstrates webhook verification. Production systems should prefer HMAC when available.

**Why a single workflow?**
The whole cycle, receive -> classify -> reply -> log, fits in one webhook request for demo traffic. Splitting it would add complexity without improving the portfolio signal.

**Why JSONL backup?**
JSONL is append-only, easy to inspect, and does not require a database driver. It is sufficient for demo-scale backup logging.
