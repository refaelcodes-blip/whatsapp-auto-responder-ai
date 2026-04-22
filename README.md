# WhatsApp Auto-Responder with AI

A portfolio project that demonstrates a WhatsApp auto-responder built with **n8n + Evolution API + Google Gemini**. A customer sends a WhatsApp message, the workflow verifies the webhook, detects intent with an LLM, replies with a template or AI-generated text, escalates human-support cases to Telegram, and logs the conversation to Google Sheets plus a local JSONL backup.

**Demonstrates:** messaging integration, REST API usage, webhook verification, conversational AI, intent-based routing, conversation logging, and operator escalation.

---

## Architecture

```text
WhatsApp -> Evolution API -> ngrok/local webhook -> n8n
                                            |-> Verify & Normalize
                                            |-> Gemini intent detection
                                            |-> Route: template / AI / escalation
                                            |       |-> Telegram operator alert
                                            |-> Send WhatsApp reply
                                            |-> Google Sheets conversation log
                                            |-> logs/conversation-log.jsonl backup
```

See [docs/architecture.md](docs/architecture.md) for the full data flow, threat model, and decision log.

---

## Requirements

### Local tools

- Node.js 20+
- n8n 1.x+
- Python 3.10+
- Docker Desktop
- ngrok for public end-to-end testing
- Python packages: `requests` and optionally `python-dotenv`

```bash
pip install requests python-dotenv
```

### External accounts

| Service | Needed for | Link |
|---|---|---|
| Evolution API | Self-hosted WhatsApp REST API and webhooks | https://github.com/EvolutionAPI/evolution-api |
| Google AI Studio | `GEMINI_API_KEY` | https://aistudio.google.com/apikey |
| Telegram BotFather | Operator escalation bot token | https://t.me/BotFather |
| Google Sheets | Conversation log spreadsheet | https://sheets.new |

### Google Sheet structure

Create a sheet tab named **`Conversations`** with this exact header row:

```text
timestamp | chat_id | phone | sender_name | direction | intent | confidence | needs_human | category | response_source | message_text | reply_text
```

---

## Setup

### 1. Configure environment variables

```bash
cp .env.example .env
```

Open `.env` and fill in your own values. Generate a webhook secret with:

```bash
python -c "import secrets; print(secrets.token_hex(16))"
```

Use the result as `WEBHOOK_SECRET_TOKEN`.

### 2. Start Evolution API

Recommended local setup:

```bash
docker compose -f docker-compose.evolution.yml up -d
```

Create an instance and request the QR code:

```bash
curl -X POST http://localhost:8081/instance/create   -H "Content-Type: application/json"   -H "apikey: <EVOLUTION_API_KEY_FROM_ENV>"   -d '{"instanceName":"portfolio-demo","integration":"WHATSAPP-BAILEYS","qrcode":true}'

curl -X GET http://localhost:8081/instance/connect/portfolio-demo   -H "apikey: <EVOLUTION_API_KEY_FROM_ENV>"
```

Scan the QR code from WhatsApp: **Linked devices -> Link a device**.

### 3. Start n8n with env access

PowerShell:

```powershell
Get-Content .env | ForEach-Object { if ($_ -match '^(\w+)=(.*)$') { Set-Item "env:$($matches[1])" $matches[2] } }
n8n start
```

Bash:

```bash
set -a; source .env; set +a; n8n start
```

Open http://localhost:5678.

### 4. Import the workflow

In n8n:

1. Open the menu.
2. Choose **Import from File**.
3. Select `whatsapp-auto-responder.json`.
4. Open the imported workflow.

The workflow contains placeholder credentials. Configure them before activating.

### 5. Configure n8n credentials

| Node | Credential type | What to configure |
|---|---|---|
| Notify Operator (Telegram) | Telegram API | Access token from `TELEGRAM_BOT_TOKEN` |
| Log to Google Sheets | Google Sheets OAuth2 | Google account with access to the spreadsheet |

Gemini and Evolution API do not use n8n credential nodes in this template. They read keys from `$env.GEMINI_API_KEY`, `$env.EVOLUTION_API_BASE_URL`, `$env.EVOLUTION_API_KEY`, `$env.EVOLUTION_INSTANCE_NAME`, `$env.WEBHOOK_SECRET_TOKEN`, `$env.TELEGRAM_OPERATOR_CHAT_ID`, and `$env.GOOGLE_SHEETS_ID`.

### 6. Activate the workflow

Click **Active** in the top-right corner of the n8n workflow. Production webhook requests will use `/webhook/whatsapp-incoming`.

---

## Testing

### A. Local test without real WhatsApp

In n8n, click **Execute workflow**. Then run:

```bash
python send_test_message.py --preset greeting --mode test
python send_test_message.py --preset pricing --mode test
python send_test_message.py --preset hours --mode test
python send_test_message.py --preset support --mode test
python send_test_message.py --preset human_request --mode test
python send_test_message.py "Can you ship this to another city?" --mode test
```

Expected results:

- n8n returns HTTP 200 with `{ "status": "ok" }`.
- The workflow canvas shows the signal passing through the nodes.
- A row is appended to the `Conversations` sheet.
- A JSON line is appended to `logs/conversation-log.jsonl`.
- `support` and `human_request` trigger Telegram escalation if Telegram credentials are configured.

For an activated workflow, use production mode:

```bash
python send_test_message.py --preset greeting --mode prod
```

### B. End-to-end test with real WhatsApp

Start n8n and expose it publicly:

```bash
n8n start
ngrok http 5678
```

Set the Evolution webhook to the ngrok URL:

```bash
curl -X POST http://localhost:8081/webhook/set/portfolio-demo   -H "Content-Type: application/json"   -H "apikey: <EVOLUTION_API_KEY_FROM_ENV>"   -d '{
    "webhook": {
      "enabled": true,
      "url": "https://abcd-1234.ngrok-free.app/webhook/whatsapp-incoming?token=YOUR_WEBHOOK_SECRET_TOKEN",
      "webhookByEvents": true,
      "webhookBase64": false,
      "events": ["MESSAGES_UPSERT"]
    }
  }'
```

Send a WhatsApp message such as `Hello` from another phone to the linked WhatsApp number. The bot should respond within a few seconds and the interaction should appear in Google Sheets.

### C. Escalation test

Send:

```text
I need to talk to a human
```

The customer receives an acknowledgement, and the operator receives a Telegram alert with the customer name, phone, intent, confidence, and original message.

---

## Project Structure

```text
.
|-- whatsapp-auto-responder.json   # n8n workflow import
|-- config.json                     # non-secret configuration
|-- .env.example                    # environment variable template
|-- .gitignore
|-- README.md
|-- response-templates.json         # reply templates mirrored inside the workflow
|-- intent-prompts.md               # Gemini prompt documentation
|-- send_test_message.py            # local webhook simulator
|-- logs/
|   `-- .gitkeep
`-- docs/
    `-- architecture.md
```

---

## Intent Detection

Gemini returns structured JSON:

```json
{"intent":"pricing","reply_text":"...","needs_human":false,"confidence":0.92}
```

Supported intents:

- `greeting`: greeting or opener -> template reply
- `hours`: business-hours question -> template reply
- `pricing`: pricing or quote question -> AI reply
- `other`: anything else -> AI reply or clarification
- `support`: complaint, bug, payment issue -> escalation
- `human_request`: explicit request for a person -> escalation

See [intent-prompts.md](intent-prompts.md).

---

## Troubleshooting

| Symptom | Likely cause | Fix |
|---|---|---|
| `403 Forbidden` from webhook | `WEBHOOK_SECRET_TOKEN` mismatch | Check the `?token=` query value configured in Evolution webhook |
| `GEMINI_API_KEY is undefined` in n8n | n8n was started without env vars | Restart n8n after loading `.env` |
| Gemini returns `finishReason: SAFETY` | Safety filter blocked the prompt | Rephrase the test message or reduce temperature |
| Google Sheets cannot find `Conversations` | Sheet tab is missing or misspelled | Create a tab named exactly `Conversations` |
| Google Sheets writes one `data` column | Header row is wrong | Restore the 12-column header row from this README |
| `Connection Closed` from Evolution API | WhatsApp instance is not connected | Re-scan the Evolution QR code |
| `exists:false` for a number | Test number is not a valid WhatsApp account | Use a real WhatsApp number in international format without `+` |
| ngrok URL changes | Free ngrok tunnel | Update the Evolution webhook or use a reserved domain |

---

## Roadmap Ideas

- Store short conversation context in Redis or n8n static data.
- Add WhatsApp interactive messages for quick replies.
- Add A/B testing for reply templates.
- Add business-hours routing and an `out_of_hours` template.
- Add voice-message transcription before intent detection.
