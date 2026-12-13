; Built by build.bat. Per-user install, no admin rights needed.
[Setup]
AppId={{6E0B7C52-3C0D-4B0E-9B57-6B8C1C6E7A41}
AppName=MTGA Overlay
AppVersion={#Version}
DefaultDirName={localappdata}\Programs\MTGA Overlay
PrivilegesRequired=lowest
DisableDirPage=yes
DisableProgramGroupPage=yes
OutputDir=dist
OutputBaseFilename=MTGA-Overlay-Setup
UninstallDisplayIcon={app}\MTGA Overlay.exe
CloseApplications=force
WizardStyle=modern

[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "dist\MTGA Overlay\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "MTGA Overlay"; ValueData: """{app}\MTGA Overlay.exe"""; Flags: uninsdeletevalue

[Run]
Filename: "{app}\MTGA Overlay.exe"; Flags: nowait

[UninstallRun]
Filename: "{sys}\taskkill.exe"; Parameters: "/f /im ""MTGA Overlay.exe"""; Flags: runhidden waituntilterminated; RunOnceId: "StopOverlay"

[UninstallDelete]
Type: filesandordirs; Name: "{localappdata}\MTGA Overlay"
