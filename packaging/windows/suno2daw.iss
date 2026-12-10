; Windows installer for suno2daw (Inno Setup 6). Built by CI from the folder packaging/portable/build.py
; makes:  iscc /DVersion=<ver> /DStage=<folder> /DOutDir=<dist> packaging\windows\suno2daw.iss
; Installs for the current user only (no admin prompt) into %LOCALAPPDATA%\Programs\suno2daw, puts its
; bin folder on the user PATH, and adds SoundCraft to the Start menu.

#ifndef Version
  #define Version "0.0.0"
#endif

[Setup]
AppId={{6C1F8E0A-3B7D-4E59-9A2C-5D1B2F7E9C41}
AppName=suno2daw
AppVersion={#Version}
AppPublisher=SeeingSites
AppPublisherURL=https://github.com/SeeingSites/suno2daw
DefaultDirName={localappdata}\Programs\suno2daw
DisableProgramGroupPage=yes
DisableDirPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
ChangesEnvironment=yes
LicenseFile=..\..\LICENSE
OutputDir={#OutDir}
OutputBaseFilename=suno2daw-{#Version}-windows-x64-setup
Compression=lzma2/normal
SolidCompression=yes
DiskSpanning=no
UninstallDisplayName=suno2daw {#Version}
WizardStyle=modern

[Files]
Source: "{#Stage}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[UninstallDelete]
; Python writes caches next to its modules while it runs; remove the whole folder, not just what was installed.
Type: filesandordirs; Name: "{app}"

[Icons]
Name: "{userprograms}\SoundCraft (suno2daw)"; Filename: "{app}\soundcraft\soundcraft.exe"
Name: "{userprograms}\suno2daw walkthrough"; Filename: "{app}\WALKTHROUGH.md"

[Registry]
Root: HKCU; Subkey: "Environment"; ValueType: expandsz; ValueName: "Path"; \
  ValueData: "{olddata};{app}\bin"; Check: NeedsAddPath(ExpandConstant('{app}\bin'))

[Run]
Filename: "{app}\bin\suno2daw.cmd"; Parameters: "doctor"; Flags: runhidden; StatusMsg: "Checking the installation..."

[Messages]
FinishedLabel=suno2daw is installed.%n%nOpen a NEW terminal (PowerShell or Command Prompt) and run:%n%n    suno2daw doctor%n    suno2daw run C:\path\to\song.mp3 -o C:\path\to\song

[Code]
function NeedsAddPath(Dir: string): Boolean;
var
  Paths: string;
begin
  if not RegQueryStringValue(HKCU, 'Environment', 'Path', Paths) then
  begin
    Result := True;
    exit;
  end;
  Result := Pos(';' + Uppercase(Dir) + ';', ';' + Uppercase(Paths) + ';') = 0;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Paths, Dir: string;
  P: Integer;
begin
  if CurUninstallStep <> usPostUninstall then exit;
  if not RegQueryStringValue(HKCU, 'Environment', 'Path', Paths) then exit;
  Dir := ';' + ExpandConstant('{app}\bin');
  P := Pos(Uppercase(Dir), Uppercase(Paths));
  if P > 0 then
  begin
    Delete(Paths, P, Length(Dir));
    RegWriteExpandStringValue(HKCU, 'Environment', 'Path', Paths);
  end;
end;
