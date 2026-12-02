@echo off
schtasks /Delete /TN "TelegramDriveAutoStart" /F 2>nul
reg delete "HKCU\Software\Microsoft\Windows\CurrentVersion\Run" /v "TelegramDrive" /f 2>nul
echo Telegram Drive startup entries removed. Local data in %%LOCALAPPDATA%%\TelegramDrive was preserved.
