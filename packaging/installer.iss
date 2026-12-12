; Inno Setup script for an optional Windows installer (per-user install, no admin rights).
; Requires Inno Setup 6 (not installed by this project). Build dist\ first with tools\build_exe.ps1, then:
;   "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" packaging\installer.iss
[Setup]
AppName=Optical Laboratory Designer
AppVersion=0.1.0
AppPublisher=Optical Laboratory Designer
DefaultDirName={localappdata}\Programs\OpticalLabDesigner
DefaultGroupName=Optical Laboratory Designer
PrivilegesRequired=lowest
OutputDir=..\dist\installer
OutputBaseFilename=OpticalLabDesigner-0.1.0-setup
SetupIconFile=..\src\optlab\resources\app.ico
Compression=lzma2
SolidCompression=yes
ChangesAssociations=yes

[Files]
Source: "..\dist\OpticalLabDesigner\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{group}\Optical Laboratory Designer"; Filename: "{app}\OpticalLabDesigner.exe"
Name: "{userdesktop}\Optical Laboratory Designer"; Filename: "{app}\OpticalLabDesigner.exe"; Tasks: desktopicon

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: unchecked
Name: "assoc"; Description: "Open .olab project files with Optical Laboratory Designer"; Flags: unchecked

[Registry]
Root: HKCU; Subkey: "Software\Classes\.olab"; ValueType: string; ValueData: "OpticalLabDesigner.Project"; Flags: uninsdeletevalue; Tasks: assoc
Root: HKCU; Subkey: "Software\Classes\OpticalLabDesigner.Project\shell\open\command"; ValueType: string; ValueData: """{app}\OpticalLabDesigner.exe"" ""%1"""; Flags: uninsdeletekey; Tasks: assoc
