# Telegram Drive — Developer Guide & Architecture

## 1. Independent-Client Architecture

Each Windows PC operates independently—no VPS or always-on primary PC is required:

```text
Windows PC 1 ─┐
Windows PC 2 ─┼──► Cloudflare Workers + D1 (Shared Metadata & Incremental Sync)
Windows PC 3 ─┘
       │
       └──► Local Bot API Server (localhost) ──► Private Telegram Channel (File Storage)
```

- **Telegram Private Channel:** Stores actual file payloads (up to 2,000 MB per file via `--local` mode).
- **Cloudflare Workers + D1:** External cloud service storing metadata only (`workspaces`, `devices`, `folders`, `files`, `file_versions`, `operations`, `sync_cursors`, `trash`, `locks`, `audit_logs`).
- **Local SQLite (`%LOCALAPPDATA%\TelegramDrive\local.db`):** Stores local directory index, sync cursor, LRU cache metadata, and crash-recoverable `pending_operations`.

## 2. Crash-Recoverable Upload & Sync Flow

1. WinFsp receives writes to a temporary local staging file.
2. Client computes SHA-256 and enqueues a `pending_operations` row (`status = 'pending'`).
3. Client uploads through the Local Bot API Server (`status = 'uploading'`).
4. On Telegram upload success, client immediately persists `telegram_channel_id`, `telegram_message_id`, `telegram_file_id`, `telegram_file_unique_id` in `pending_operations` (`status = 'uploaded_pending_commit'`).
5. Client commits metadata to Cloudflare D1 (`POST /api/files` with `operation_id`). If step 5 fails due to network loss, crash recovery resumes from step 5 without re-uploading to Telegram.
6. Other PCs poll `GET /api/sync?cursor=<last_seq>` every 5 seconds with adaptive backoff and apply incremental `operations` ordered by `seq`.
