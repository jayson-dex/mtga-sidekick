; Built by build.bat. Per-user install, no admin rights needed.
[Setup]
AppId={{6E0B7C52-3C0D-4B0E-9B57-6B8C1C6E7A41}
AppName=MTGA Sidekick
AppVersion={#Version}
; Not the previous folder: it still has the old name, MTGA Overlay.
UsePreviousAppDir=no
DefaultDirName={localappdata}\Programs\MTGA Sidekick
PrivilegesRequired=lowest
DisableDirPage=yes
DisableProgramGroupPage=yes
OutputDir=dist
OutputBaseFilename=MTGA-Sidekick-Setup
UninstallDisplayIcon={app}\MTGA Sidekick.exe
CloseApplications=force
WizardStyle=modern

[InstallDelete]
; The app was called MTGA Overlay before 0.0.1.
Type: files; Name: "{localappdata}\Programs\MTGA Overlay\MTGA Overlay.exe"
Type: filesandordirs; Name: "{localappdata}\Programs\MTGA Overlay"
Type: filesandordirs; Name: "{localappdata}\MTGA Overlay"
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "dist\MTGA Sidekick\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: none; ValueName: "MTGA Overlay"; Flags: deletevalue
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "MTGA Sidekick"; ValueData: """{app}\MTGA Sidekick.exe"""; Flags: uninsdeletevalue

[Run]
Filename: "{app}\MTGA Sidekick.exe"; Flags: nowait

[UninstallRun]
Filename: "{sys}\taskkill.exe"; Parameters: "/f /im ""MTGA Sidekick.exe"""; Flags: runhidden waituntilterminated; RunOnceId: "StopOverlay"

[UninstallDelete]
Type: filesandordirs; Name: "{localappdata}\MTGA Sidekick"
