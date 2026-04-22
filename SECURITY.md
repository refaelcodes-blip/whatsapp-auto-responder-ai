# Security Notes

This repository is a sanitized portfolio template. Do not commit runtime secrets or account-specific exports.

Never commit:
- `.env` or `.env.local`
- `tokens.txt` or access-token text files
- n8n credential exports
- QR codes from Evolution API / WhatsApp pairing
- runtime logs with real phone numbers or message content

Before publishing changes, run a local secret scan and verify that `whatsapp-auto-responder.json` contains only placeholder credential IDs.
