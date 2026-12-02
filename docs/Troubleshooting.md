# Telegram Drive — Troubleshooting

## `T:\` Drive Does Not Appear in File Explorer
- Verify WinFsp is installed (`C:\Program Files (x86)\WinFsp\bin\winfsp-x64.dll`).
- Ensure `T:` is not already assigned to another drive in Disk Management (change drive letter in **Settings** if needed).
- Ensure Telegram Drive is running in your interactive Windows user session (not as a `LocalSystem` service).

## Telegram Connection Fails or 2,000 MB Upload Fails
- Confirm `telegram-bot-api.exe` is running in `--local` mode with valid `api_id` and `api_hash`.
- Confirm the bot is added as an **Administrator** to your private Telegram Channel.
- Check `%LOCALAPPDATA%\TelegramDrive\Logs\app.log` (all tokens and hashes are automatically redacted).

## Sync Delayed or Stopped
- Verify your Cloudflare Worker URL and internet connection on the **Synchronization** page.
- If a device was revoked from **Devices**, re-login on that PC to issue a new device token.
