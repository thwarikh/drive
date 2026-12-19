# Changelog

## [1.5.0] - 2026-12-19
### Fixed
- Prevented Windows Explorer header/icon probe reads on `T:` from triggering full-file auto-downloads on startup (`windows_client/cache/manager.py` uses bounded MTProto `download_range` probe caching).
- Fixed mid-transfer hangs/stucks by adding per-part 25s MTProto request timeouts, automatic retries with `FloodWaitError` backoff, and bounded socket teardown timeouts in `windows_client/telegram/mtproto_client.py`.

## [1.4.0] - 2026-12-08
### Changed
- Full modern UI overhaul (`windows_client/gui/theme.py`, `main_window.py`):
  - Elevated Dashboard metric cards, Quick Actions card, and modern section cards on all form pages.
  - Sleek sidebar with icons, no scrollbar clipping, and visible Storage card + version footer.
  - Refined pill search bar, modern table borders, and crisp Light/Dark slate-blue themes.

## [1.3.0] - 2026-12-08
### Fixed & Added
- Fixed duplicate device entries on re-login in Cloudflare backend (`cloud_backend/src/auth.ts`, `routes.ts`) and added **Revoke Selected** action in Connected Devices.
- Fixed primary/secondary/danger button styling inside `ContentSurface` (`windows_client/gui/theme.py`) so all buttons render with proper Google Drive pill fills and contrast.
- Added **Details / Grid** view switcher in `My Drive` (`windows_client/gui/main_window.py`).

## [1.2.0] - 2026-12-08
### Changed
- Redesigned desktop UI (`windows_client/gui/main_window.py`, `theme.py`) to match Google Drive (top Search in Drive bar, `+ New` button, pill navigation sidebar, real-time Storage usage meter, clean rounded content surface, and visible `v1.2.0` version badges).
- Unified Windows 11-style batch transfer progress dialog with 0–100% live `SpeedGraphWidget`.
- Improved MTProto transfer throughput (16 parallel connections with 2x pipelining) and immediate cache eviction on file `close()`.
- Fixed `T:` virtual drive used space reporting using real database file sizes (`get_used_bytes()`).

## [1.1.0] - 2026-12-02
### Added
- Built-in Telethon MTProto Bot Engine (`windows_client/telegram/mtproto_client.py`) supporting 2,000 MB uploads/downloads and partial range streaming using Bot Token + API ID + API Hash without requiring external `telegram-bot-api.exe`.
- Updated `CacheManager`, `AppController`, `MainWindow`, PyInstaller spec, and Inno Setup installer (`TelegramDrive_Setup_x64.exe`).

## [1.0.0] - 2026-12-01
### Added
- PySide6 Windows 11 Desktop GUI with 10 pages and System Tray (`windows_client/gui/main_window.py`, `theme.py`).
- Single-instance lock, per-user Windows Task Scheduler auto-start, and `AppController` (`windows_client/core/autostart.py`, `app_controller.py`, `run.py`).
- PyInstaller executable build (`dist/TelegramDrive/TelegramDrive.exe`), Inno Setup 6 offline installer script (`deployment/installer.iss`), and build/dev/uninstall batch scripts (`deployment/`).
- Complete documentation (`docs/Installation_Guide.md`, `User_Manual.md`, `Developer_Guide.md`, `Security.md`, `Troubleshooting.md`).

## [0.1.0-phase6] - 2026-12-01
### Added
- `TelegramDriveOperations` WinFsp virtual filesystem (`windows_client/filesystem/tg_drive_fs.py`) supporting `T:\` mount, directory listing without downloading contents, streaming staging writes, seekable range reads, rename, move, and soft delete.
- Live `T:\` WinFsp integration test (`windows_client/tests/test_phase6_winfsp.py`).

## [0.1.0-phase5] - 2026-12-01
### Added
- `CloudMetadataClient` (`windows_client/metadata/client.py`) for Cloudflare Workers + D1 REST API.
- `SyncEngine` (`windows_client/metadata/sync_engine.py`) with 5-second incremental polling, adaptive backoff, device revocation handling, and non-destructive conflict naming.
- 3-PC incremental sync lifecycle tests (`windows_client/tests/test_phase5_sync.py`).

## [0.1.0-phase4] - 2026-12-01
### Added
- Cloudflare Workers + D1 TypeScript REST API (`cloud_backend/src/`) implementing auth, devices, folders, files, incremental sync, optimistic concurrency (`409`), idempotency (`operation_id`), and Recycle Bin restore/purge.
- Vitest + `node:sqlite` D1 integration test suite (`cloud_backend/src/index.test.ts`).

## [0.1.0-phase3] - 2026-12-01
### Added
- Windows DPAPI credential encryption/decryption and `SecretRedactingFilter` (`windows_client/security/dpapi.py`).
- Application configuration and `%LOCALAPPDATA%\TelegramDrive\` layout (`windows_client/core/config.py`).
- Telegram Local Bot API Server process manager and `TelegramLocalClient` (`windows_client/telegram/local_bot_api.py`, `client.py`).
- Streaming upload engine with SHA-256 verification, duplicate detection, and crash recovery (`windows_client/telegram/upload_engine.py`).
- On-demand download & LRU cache manager with seekable range reads (`windows_client/cache/manager.py`).
- Security documentation (`docs/Security.md`) and Phase 3 unit tests.

## [0.1.0-phase2] - 2026-12-01
### Added
- Project directory structure (`windows_client`, `cloud_backend`, `deployment`, `docs`).
- Phase 1 Technical Feasibility Validation completed (WinFsp + `winfspy` on `T:\`, Python 3.11 x64, Local Bot API Server constraints documented).
- Cloudflare D1 initial database migration (`0001_initial_schema.sql`) with workspaces, devices, folders, files, file_versions, operations, sync_cursors, trash, locks, and audit_logs.
- Local SQLite database schema and crash-recoverable store (`windows_client/database/`).
- Architecture & database schema documentation in `docs/Developer_Guide.md`.
