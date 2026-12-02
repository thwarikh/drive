# Telegram Drive

**Telegram Drive** is a Windows x64 virtual cloud storage desktop application that mounts a private Telegram Channel as a native Windows drive (`T:\`) using **WinFsp**, **Telegram Local Bot API Server**, **Cloudflare Workers + D1**, and **SQLite**.

> **Cloud Services Notice:** Actual file contents are stored exclusively in your private Telegram Channel. **Cloudflare Workers and Cloudflare D1** are external cloud services used solely for shared metadata, folder structure, device authorization, and multi-device synchronization.

## Project Structure

- `windows_client/` — Windows desktop client (WinFsp virtual filesystem, Local Bot API engine, SQLite local index, LRU cache, DPAPI security, PySide6 GUI)
- `cloud_backend/` — Cloudflare Workers + D1 TypeScript REST API and database migrations
- `deployment/` — PyInstaller build scripts, Inno Setup offline installer (`TelegramDrive_Setup_x64.exe`), and helper scripts
- `docs/` — Installation, User Manual, Developer Guide, Security, and Troubleshooting documentation
