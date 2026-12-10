; Inno Setup script for the Windows installer. build.ps1 -Release passes the version and compiles it:
;   ISCC.exe /DAppVersion=1.0.0 installer\kitsune-pixel.iss
; Installs for the current user (no admin), so the app can update itself in place and keep its data in %APPDATA%.

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

[Setup]
AppId={{6F3C1B8E-2B7A-4E8C-9D2F-4A1E7C5B9F10}
AppName=Kitsune Pixel
AppVersion={#AppVersion}
AppVerName=Kitsune Pixel {#AppVersion}
AppPublisher=K1tsune12
AppPublisherURL=https://github.com/K1tsune12/kitsune-pixel
AppSupportURL=https://github.com/K1tsune12/kitsune-pixel/issues
DefaultDirName={localappdata}\Programs\Kitsune Pixel
DefaultGroupName=Kitsune Pixel
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist\release
OutputBaseFilename=KitsunePixel-{#AppVersion}-Setup
SetupIconFile=..\build\icon.ico
UninstallDisplayIcon={app}\Kitsune Pixel.exe
UninstallDisplayName=Kitsune Pixel
LicenseFile=..\LICENSE
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "ptbr"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"
Name: "en"; MessagesFile: "compiler:Default.isl"
Name: "es"; MessagesFile: "compiler:Languages\Spanish.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "..\dist\Kitsune Pixel\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\LICENSE"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\Kitsune Pixel"; Filename: "{app}\Kitsune Pixel.exe"
Name: "{autodesktop}\Kitsune Pixel"; Filename: "{app}\Kitsune Pixel.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\Kitsune Pixel.exe"; Description: "{cm:LaunchProgram,Kitsune Pixel}"; Flags: nowait postinstall skipifsilent

[UninstallRun]
; the app may be sitting in the tray: close it so its files can go
Filename: "{sys}\taskkill.exe"; Parameters: "/IM ""Kitsune Pixel.exe"" /F"; Flags: runhidden; RunOnceId: "CloseApp"

[Registry]
; "Start with Windows" writes this value; it goes with the app
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: none; ValueName: "Kitsune Pixel"; Flags: uninsdeletevalue dontcreatekey
