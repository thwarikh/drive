; Telegram Drive - Full Offline Windows x64 Installer (Inno Setup 6)
#define MyAppName "Telegram Drive"
#define MyAppVersion "1.0.0"
#define MyAppPublisher "Telegram Drive"
#define MyAppExeName "TelegramDrive.exe"

[Setup]
AppId={{8F9D4A1C-3E2B-4B7A-9E61-1C5E8A2B7D90}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf64}\Telegram Drive
DefaultGroupName={#MyAppName}
LicenseFile=LICENSE.txt
OutputDir=..\TelegramDrive_Release
OutputBaseFilename=TelegramDrive_Setup_x64
Compression=lzma2/ultra64
SolidCompression=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
WizardStyle=modern
PrivilegesRequired=admin
SetupLogging=yes
SetupIconFile=..\windows_client\gui\assets\telegram_drive.ico
UninstallDisplayIcon={app}\{#MyAppExeName}

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Types]
Name: "full"; Description: "Full Offline Installation (Recommended)"
Name: "custom"; Description: "Custom Installation"; Flags: iscustom

[Components]
Name: "core"; Description: "Telegram Drive Desktop Application"; Types: full custom; Flags: fixed
Name: "botapi"; Description: "Telegram Local Bot API Server (2,000 MB Support)"; Types: full custom; Flags: fixed
Name: "winfsp"; Description: "WinFsp Virtual Filesystem Driver"; Types: full custom

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"
Name: "autostart"; Description: "Start Telegram Drive automatically after Windows login"; GroupDescription: "Startup Configuration:"

[Files]
Source: "..\dist\TelegramDrive\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "bin\telegram-bot-api.exe"; DestDir: "{app}\bin"; Flags: ignoreversion skipifsourcedoesntexist
Source: "bin\*.dll"; DestDir: "{app}\bin"; Flags: ignoreversion skipifsourcedoesntexist
Source: "redist\winfsp-x64.msi"; DestDir: "{tmp}"; Flags: deleteafterinstall; Components: winfsp

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\Uninstall {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "msiexec.exe"; Parameters: "/i ""{tmp}\winfsp-x64.msi"" /qn /norestart"; StatusMsg: "Installing WinFsp Virtual Filesystem Driver..."; Components: winfsp; Check: not IsWinFspInstalled
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "TelegramDrive"; ValueData: """{app}\{#MyAppExeName}"" --tray"; Flags: uninsdeletevalue; Tasks: autostart

[Code]
var
  DrivePage: TInputOptionWizardPage;
  SelectedDrive: String;

procedure InitializeWizard;
begin
  DrivePage := CreateInputOptionPage(
    wpSelectComponents,
    'Virtual Drive Letter Selection',
    'Select the drive letter for Telegram Drive in Windows File Explorer.',
    'Default drive letter is T:. You can change this later in Settings.',
    True,
    False
  );
  DrivePage.Add('T: (Recommended Default)');
  DrivePage.Add('U:');
  DrivePage.Add('V:');
  DrivePage.Add('Z:');
  DrivePage.SelectedValueIndex := 0;
end;

function IsWinFspInstalled: Boolean;
begin
  Result := FileExists(ExpandConstant('{pf32}\WinFsp\bin\winfsp-x64.dll')) or
            FileExists(ExpandConstant('{pf64}\WinFsp\bin\winfsp-x64.dll'));
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  DataDir, SettingsPath, JsonContent: String;
begin
  if CurStep = ssPostInstall then
  begin
    case DrivePage.SelectedValueIndex of
      0: SelectedDrive := 'T:';
      1: SelectedDrive := 'U:';
      2: SelectedDrive := 'V:';
      3: SelectedDrive := 'Z:';
    else
      SelectedDrive := 'T:';
    end;
    DataDir := ExpandConstant('{localappdata}\TelegramDrive');
    ForceDirectories(DataDir);
    SettingsPath := DataDir + '\settings.json';
    if not FileExists(SettingsPath) then
    begin
      JsonContent := '{"drive_letter":"' + SelectedDrive + '","auto_start":true}';
      SaveStringToFile(SettingsPath, JsonContent, False);
    end;
  end;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  DataDir: String;
begin
  if CurUninstallStep = usPostUninstall then
  begin
    DataDir := ExpandConstant('{localappdata}\TelegramDrive');
    if DirExists(DataDir) then
    begin
      if MsgBox('Do you want to remove local cache, logs, and settings at ' + DataDir + '?' #13#10 +
                '(Your files stored in the private Telegram Channel will NOT be deleted.)',
                mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
      begin
        DelTree(DataDir, True, True, True);
      end;
    end;
  end;
end;
