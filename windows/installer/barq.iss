; Barq Download – setup for one Windows user (no administrator rights needed).
#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif

[Setup]
AppId={{8F4C2A3E-6B1D-4E7A-9C55-2B7D1E0F9A41}
AppName=Barq Download
AppVersion={#AppVersion}
AppVerName=Barq Download {#AppVersion}
AppPublisher=Barq Download
AppPublisherURL=https://github.com/Abdozakaria222/BarqDownload
AppSupportURL=https://github.com/Abdozakaria222/BarqDownload/releases
DefaultDirName={localappdata}\Programs\Barq Download
DefaultGroupName=Barq Download
DisableProgramGroupPage=yes
DisableDirPage=auto
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=BarqDownload-Setup
SetupIconFile=app.ico
UninstallDisplayIcon={app}\BarqDownload.exe
UninstallDisplayName=Barq Download
Compression=lzma2/ultra64
SolidCompression=yes
LZMAUseSeparateProcess=yes
LZMADictionarySize=65536
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
WizardStyle=modern
ShowLanguageDialog=yes
UsePreviousLanguage=yes
CloseApplications=yes
CloseApplicationsFilter=*.exe
RestartApplications=no
MinVersion=10.0
VersionInfoVersion={#AppVersion}
VersionInfoProductName=Barq Download

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"
Name: "ar"; MessagesFile: "Arabic.isl"
Name: "fr"; MessagesFile: "compiler:Languages\French.isl"
Name: "es"; MessagesFile: "compiler:Languages\Spanish.isl"
Name: "de"; MessagesFile: "compiler:Languages\German.isl"
Name: "pt"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"
Name: "tr"; MessagesFile: "compiler:Languages\Turkish.isl"
Name: "ru"; MessagesFile: "compiler:Languages\Russian.isl"

[CustomMessages]
en.Startup=Start Barq Download with Windows
ar.Startup=تشغيل Barq Download مع بدء ويندوز
fr.Startup=Lancer Barq Download au démarrage de Windows
es.Startup=Iniciar Barq Download con Windows
de.Startup=Barq Download mit Windows starten
pt.Startup=Iniciar o Barq Download com o Windows
tr.Startup=Barq Download'ı Windows ile başlat
ru.Startup=Запускать Barq Download вместе с Windows
en.Firewall=Let torrents through the Windows firewall (asks for permission)
ar.Firewall=السماح للتورنت بالمرور عبر جدار حماية ويندوز (يطلب الإذن)
fr.Firewall=Laisser passer les torrents dans le pare-feu Windows (demande l'autorisation)
es.Firewall=Permitir los torrents en el firewall de Windows (pide permiso)
de.Firewall=Torrents durch die Windows-Firewall lassen (fragt nach Erlaubnis)
pt.Firewall=Permitir torrents no firewall do Windows (pede permissão)
tr.Firewall=Torrentlerin Windows güvenlik duvarından geçmesine izin ver (izin ister)
ru.Firewall=Пропускать торренты через брандмауэр Windows (запросит разрешение)
en.Other=Other:
ar.Other=أخرى:
fr.Other=Autres :
es.Other=Otros:
de.Other=Weitere:
pt.Other=Outros:
tr.Other=Diğer:
ru.Other=Другое:

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"
Name: "startup"; Description: "{cm:Startup}"; GroupDescription: "{cm:Other}"
Name: "firewall"; Description: "{cm:Firewall}"; GroupDescription: "{cm:Other}"; Flags: unchecked

[Files]
Source: "..\dist\BarqDownload\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\build\extension\*"; DestDir: "{app}\extension"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\extension-firefox\*"; DestDir: "{app}\extension-firefox"; Flags: ignoreversion recursesubdirs createallsubdirs

[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"

[Icons]
Name: "{autoprograms}\Barq Download"; Filename: "{app}\BarqDownload.exe"
Name: "{autodesktop}\Barq Download"; Filename: "{app}\BarqDownload.exe"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Software\Barq\BarqDownload"; ValueType: string; ValueName: "Installed"; ValueData: "1"; Flags: uninsdeletekey
Root: HKCU; Subkey: "Software\Barq\BarqDownload"; ValueType: string; ValueName: "Language"; ValueData: "{language}"
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "BarqDownload"; ValueData: """{app}\BarqDownload.exe"" --background"; Tasks: startup; Flags: uninsdeletevalue

[Run]
Filename: "{sys}\netsh.exe"; Parameters: "advfirewall firewall add rule name=""Barq Download (torrents)"" dir=in action=allow program=""{app}\BarqDownload.exe"" enable=yes"; Flags: shellexec runhidden waituntilterminated; Verb: runas; Tasks: firewall
Filename: "{app}\BarqDownload.exe"; Description: "{cm:LaunchProgram,Barq Download}"; Flags: nowait postinstall skipifsilent
Filename: "{app}\BarqDownload.exe"; Flags: nowait; Check: IsRelaunch

[UninstallRun]
Filename: "{app}\BarqDownload.exe"; Parameters: "--uninstall"; Flags: runhidden waituntilterminated; RunOnceId: "BarqCleanup"

[Code]
function IsRelaunch: Boolean;
begin
  Result := WizardSilent and (Pos('/RELAUNCH', UpperCase(GetCmdTail)) > 0);
end;
