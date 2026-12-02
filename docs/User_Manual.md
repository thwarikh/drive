# Telegram Drive — User Manual

## Using the `T:\` Virtual Drive
- Open **File Explorer** and select **Telegram Drive (T:)**.
- **Browse folders:** Directory listings load from local SQLite metadata synced with Cloudflare D1—files are **not** downloaded when opening folders.
- **Open a file:** Opening a file downloads it on demand via the Local Bot API Server into `%LOCALAPPDATA%\TelegramDrive\Cache\` and launches your default Windows application.
- **Upload files:** Drag and drop or copy/paste files into `T:\`. Files are staged safely, hashed (SHA-256), uploaded to your private Telegram Channel (up to 2,000 MB), and synced to other PCs within ~5 seconds.
- **Soft Delete & Recycle Bin:** Deleting a file moves it to the logical Recycle Bin without deleting the Telegram message. Use the **Recycle Bin** page to **Restore** or **Purge** permanently.
- **System Tray:** Closing the main window minimizes Telegram Drive to the system tray. Right-click the tray icon to mount/unmount `T:`, trigger Sync Now, or exit cleanly.
