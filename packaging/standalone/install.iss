#define Product "CGK Preview"
[Setup]
AppId=Gray2006.CGK.Runtime11
AppName={#Product}
AppVersion=1.4.0
AppPublisher=Gray2006
DefaultDirName={localappdata}\Programs\{#Product}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
SetupArchitecture=x64
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=Output
OutputBaseFilename=CGK-1.4.0-preview-windows-x64
Compression=zip/1
SolidCompression=no
UninstallDisplayIcon={app}\project.ico
WizardStyle=modern
SetupIconFile=payload\project.ico
[Languages]
Name: "chinese"; MessagesFile: "compiler:Languages\ChineseSimplified.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"
[Files]
Source: "payload\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion
[Icons]
Name: "{autoprograms}\{#Product}"; Filename: "{app}\python.exe"; Parameters: "-IB -X utf8 ""{app}\start.py"""; IconFilename: "{app}\project.ico"; WorkingDir: "{userdocs}"
Name: "{autodesktop}\{#Product}"; Filename: "{app}\python.exe"; Parameters: "-IB -X utf8 ""{app}\start.py"""; IconFilename: "{app}\project.ico"; WorkingDir: "{userdocs}"
[Run]
Filename: "{app}\python.exe"; Parameters: "-IB -X utf8 ""{app}\start.py"""; WorkingDir: "{userdocs}"; Description: "{cm:LaunchProgram,CGK}"; Flags: postinstall nowait skipifsilent
