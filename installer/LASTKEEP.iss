; Inno Setup 6 - installateur de LASTKEEP.
; Compilation : ISCC.exe /DMyAppVersion=1.0.0 installer\LASTKEEP.iss   (build_windows.bat s'en charge)
#ifndef MyAppVersion
  #define MyAppVersion "1.0.0"
#endif
#define MyAppName "LASTKEEP"
#define MyAppExe "LASTKEEP.exe"

[Setup]
AppId={{BB08E898-9FBF-4388-AFF9-B589E568D9E0}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppName}
VersionInfoVersion={#MyAppVersion}
; Emplacement personnalisable : page « dossier de destination » affichée.
DefaultDirName={autopf}\{#MyAppName}
DisableDirPage=no
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
; Installation par utilisateur par défaut (aucun droit admin) ; choix « pour tous » proposé.
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
SetupIconFile=..\assets\lastkeep.ico
UninstallDisplayIcon={app}\Launcher\LASTKEEP-Launcher.exe
UninstallDisplayName={#MyAppName}
OutputDir=..\dist\LASTKEEP
OutputBaseFilename=LASTKEEP-Setup-{#MyAppVersion}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes

[Languages]
Name: "french"; MessagesFile: "compiler:Languages\French.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[CustomMessages]
french.LaunchDescription=Lancer le launcher LASTKEEP
english.LaunchDescription=Launch the LASTKEEP launcher

[Tasks]
; Raccourci bureau coché par défaut (décochable par le joueur).
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
; Uniquement le build PyInstaller : ni sources, ni outils, ni journaux.
Source: "..\build\pyi\LASTKEEP\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
; Launcher autonome, dans son propre dossier pour isoler ses DLL et ressources.
Source: "..\build\pyi\LASTKEEP\LASTKEEP-Launcher\*"; DestDir: "{app}\Launcher"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#MyAppName}\{#MyAppName}"; Filename: "{app}\Launcher\LASTKEEP-Launcher.exe"; WorkingDir: "{app}"
Name: "{autoprograms}\{#MyAppName}\{#MyAppName} (jeu direct)"; Filename: "{app}\{#MyAppExe}"; WorkingDir: "{app}"
Name: "{autoprograms}\{#MyAppName}\Journaux / Logs"; Filename: "{localappdata}\{#MyAppName}\logs"
Name: "{autoprograms}\{#MyAppName}\Désinstaller {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\Launcher\LASTKEEP-Launcher.exe"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\Launcher\LASTKEEP-Launcher.exe"; Description: "{cm:LaunchDescription}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; Les journaux sont supprimés. Les SAUVEGARDES (%APPDATA%\neon_bastion) ne sont JAMAIS listées ici :
; elles vivent hors du dossier d'installation et survivent à la désinstallation.
Type: filesandordirs; Name: "{localappdata}\{#MyAppName}\logs"
Type: dirifempty; Name: "{localappdata}\{#MyAppName}"

[Code]
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usDone then
    SuppressibleMsgBox(
      'LASTKEEP a été désinstallé.' + #13#10 + #13#10 +
      'Vos sauvegardes ont été conservées dans :' + #13#10 +
      ExpandConstant('{userappdata}\neon_bastion'),
      mbInformation, MB_OK, IDOK);
end;
