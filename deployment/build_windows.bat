@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0.."

echo [1/4] Checking Python virtual environment...
if not exist ".venv\Scripts\python.exe" (
    echo ERROR: .venv\Scripts\python.exe not found. Run deployment\install_dev.bat first.
    exit /b 1
)

echo [2/4] Building TelegramDrive.exe with PyInstaller...
.venv\Scripts\pyinstaller.exe --noconfirm --clean --windowed --name TelegramDrive ^
    --icon "windows_client\gui\assets\telegram_drive.ico" ^
    --hidden-import=_cffi_backend ^
    --collect-all=winfspy ^
    --collect-all=cffi ^
    --collect-all=telethon ^
    --collect-all=cryptg ^
    --add-data "windows_client;windows_client" ^
    windows_client\run.py
if errorlevel 1 exit /b 1

echo [3/4] Preparing release directory...
if not exist "TelegramDrive_Release" mkdir "TelegramDrive_Release"
if not exist "TelegramDrive_Release\Documentation" mkdir "TelegramDrive_Release\Documentation"
copy /Y "docs\*.md" "TelegramDrive_Release\Documentation\" >nul

echo [4/4] Building Offline EXE Installer via Inno Setup...
set ISCC="C:\Program Files (x86)\Inno Setup 6\ISCC.exe"
if not exist %ISCC% set ISCC="C:\Program Files\Inno Setup 6\ISCC.exe"
if not exist %ISCC% set ISCC="%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"
if not exist %ISCC% (
    echo WARNING: Inno Setup 6 ISCC.exe not found. Install Inno Setup 6 to generate TelegramDrive_Setup_x64.exe.
    exit /b 0
)

if not exist "deployment\redist\winfsp-x64.msi" (
    echo ERROR: deployment\redist\winfsp-x64.msi is missing. Place the WinFsp x64 MSI there before building the offline installer.
    exit /b 1
)

%ISCC% "deployment\installer.iss"
if errorlevel 1 exit /b 1

powershell -NoProfile -Command "Get-FileHash 'TelegramDrive_Release\TelegramDrive_Setup_x64.exe' -Algorithm SHA256 | ForEach-Object { $_.Hash.ToLower() + '  TelegramDrive_Setup_x64.exe' } | Out-File -Encoding ascii 'TelegramDrive_Release\SHA256SUMS.txt'"
echo Build complete: TelegramDrive_Release\TelegramDrive_Setup_x64.exe
