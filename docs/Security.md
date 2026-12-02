# Telegram Drive — Security Architecture

## 1. Local Credential Protection (Windows DPAPI)
- Telegram Bot Token, `api_id`, `api_hash`, and Cloudflare device access tokens are encrypted at rest using Windows DPAPI (`CryptProtectData` / `CryptUnprotectData` in `windows_client/security/dpapi.py`) bound to the current Windows user account.
- Secrets are stored in `%LOCALAPPDATA%\TelegramDrive\credentials.dpapi` and are never written to `settings.json` or plain-text configuration files.

## 2. Log Redaction
- `SecretRedactingFilter` automatically scrubs Telegram Bot Tokens (including `/bot<token>/...` URLs), `Bearer` tokens, `api_hash` values, and runtime-registered secrets from all Python log records.

## 3. Data Integrity & Crash Recovery
- Uploads stream through `compute_sha256_streaming` in 4 MB chunks without loading large files (up to 2,000 MB) into RAM.
- Telegram message identifiers (`telegram_channel_id`, `telegram_message_id`, `telegram_file_id`, `telegram_file_unique_id`) are committed to local SQLite (`pending_operations`) before Cloudflare metadata commit, preventing duplicate Telegram uploads on crash recovery.
- Cached downloads verify SHA-256 against cloud metadata before becoming readable.
