# Telegram Drive — Installation & Deployment Guide

## 1. Cloudflare Backend Deployment (Shared Metadata)

1. Navigate to `cloud_backend/`:
   ```powershell
   cd cloud_backend
   npm install
   npx wrangler login
   npx wrangler d1 create telegram-drive-db
   ```
2. Copy the returned `database_id` into `cloud_backend/wrangler.toml`.
3. Apply the D1 schema migration and deploy the Worker:
   ```powershell
   npm run db:migrate:remote
   npm run deploy
   ```
4. Note your deployed Worker URL (e.g. `https://telegram-drive-metadata.<subdomain>.workers.dev`).

> **Cloud Notice:** Cloudflare Workers and Cloudflare D1 are external cloud services used exclusively for metadata, folder structure, device authorization, and 5-second incremental synchronization. Actual file contents remain in your private Telegram Channel.

## 2. Telegram Local Bot API Server (2,000 MB Support)

1. Build `telegram-bot-api.exe` for Windows x64 from `tdlib/telegram-bot-api` using Visual Studio (MSVC C++), CMake, and `vcpkg` (`gperf:x64-windows`, `openssl:x64-windows`, `zlib:x64-windows`).
2. Place `telegram-bot-api.exe` (and required DLLs) in `deployment/bin/`.
3. Place the official `winfsp-x64.msi` in `deployment/redist/`.

## 3. Building `TelegramDrive_Setup_x64.exe`

Install Inno Setup 6, then run:
```cmd
deployment\build_windows.bat
```
Output is written to `TelegramDrive_Release\TelegramDrive_Setup_x64.exe` with `SHA256SUMS.txt`.

## 4. Three-Device Setup

1. Run `TelegramDrive_Setup_x64.exe` on PC 1, PC 2, and PC 3 (default drive `T:`, auto-start enabled).
2. On **PC 1**: Open **Telegram Connection**, enter Bot Token, API ID, API Hash, and Private Channel ID, click **Save Credentials (DPAPI)**, then **Test Telegram Connection**.
3. On **PC 1**: Open **Synchronization**, enter your Cloudflare Worker URL, and register your workspace (`POST /api/auth/register`).
4. On **PC 2** and **PC 3**: Enter the same Bot Token, API ID, API Hash, Private Channel ID, and Cloudflare Worker URL, and log in (`POST /api/auth/login`) so each PC receives its own revocable device token.
