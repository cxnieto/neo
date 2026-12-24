; NEO installer: per user, no administrator. Your data stays in %LOCALAPPDATA%\NEO on update and uninstall.
#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

[Setup]
AppId={{6E1C0B52-7D0B-4C57-9A2C-4E1F8F0E2A20}
AppName=NEO
AppVersion={#AppVersion}
AppPublisher=Christian Nieto
AppPublisherURL=https://github.com/cxnieto/neo
DefaultDirName={localappdata}\Programs\NEO
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist
OutputBaseFilename=NEO-Setup-{#AppVersion}
SetupIconFile=..\neo.ico
UninstallDisplayIcon={app}\NEO.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes

[Languages]
Name: "es"; MessagesFile: "compiler:Languages\Spanish.isl"
Name: "en"; MessagesFile: "compiler:Default.isl"

[CustomMessages]
es.Autostart=Abrir NEO en la bandeja al iniciar Windows
en.Autostart=Open NEO in the tray when Windows starts
es.Setup=Descargar la voz y los modelos (hace falta la primera vez)
en.Setup=Download the voice and the models (needed the first time)
es.Again=Preparar NEO
en.Again=Set up NEO

[Tasks]
Name: autostart; Description: "{cm:Autostart}"; Flags: unchecked

[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\dist\NEO\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{autoprograms}\NEO"; Filename: "{app}\NEO.exe"
Name: "{autoprograms}\{cm:Again}"; Filename: "{app}\NEO.exe"; Parameters: "--setup"
Name: "{userstartup}\NEO"; Filename: "{app}\NEO.exe"; Parameters: "--hidden"; Tasks: autostart

[Run]
Filename: "{app}\NEO.exe"; Parameters: "--setup"; Description: "{cm:Setup}"; Flags: postinstall nowait skipifsilent
