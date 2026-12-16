; Built by build.bat. Per-user install, no admin rights needed.
[Setup]
AppId={{6E0B7C52-3C0D-4B0E-9B57-6B8C1C6E7A41}
AppName=MTGA Sidekick
AppVersion={#Version}
DefaultDirName={localappdata}\Programs\MTGA Sidekick
PrivilegesRequired=lowest
DisableDirPage=yes
DisableProgramGroupPage=yes
OutputDir=dist
OutputBaseFilename=MTGA-Sidekick-Setup
SetupIconFile=build\icon.ico
; Makes Windows reload icons it remembers from an older version
ChangesAssociations=yes
UninstallDisplayIcon={app}\MTGA Sidekick.exe
CloseApplications=force
WizardStyle=modern

[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "dist\MTGA Sidekick\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{autoprograms}\MTGA Sidekick"; Filename: "{app}\MTGA Sidekick.exe"

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "MTGA Sidekick"; ValueData: """{app}\MTGA Sidekick.exe"""; Flags: uninsdeletevalue
; Written by the overlay and Task Manager to turn the one above off
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run"; ValueType: none; ValueName: "MTGA Sidekick"; Flags: uninsdeletevalue dontcreatekey

[Run]
Filename: "{app}\MTGA Sidekick.exe"; Flags: nowait

[UninstallRun]
Filename: "{sys}\taskkill.exe"; Parameters: "/f /im ""MTGA Sidekick.exe"""; Flags: runhidden waituntilterminated; RunOnceId: "StopOverlay"

[UninstallDelete]
Type: filesandordirs; Name: "{localappdata}\MTGA Sidekick"
