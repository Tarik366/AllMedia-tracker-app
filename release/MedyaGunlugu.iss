; Medya Günlüğü — Inno Setup 6 Türkçe Kurulum Sihirbazı
; Kullanım: ISCC.exe /DSourceDir="..." /DOutputDir="..." /DAppVersion="2.5.0" MedyaGunlugu.iss

#ifndef AppVersion
  #define AppVersion "2.5.0"
#endif
#ifndef SourceDir
  #define SourceDir "..\dist\MedyaGunlugu"
#endif
#ifndef OutputDir
  #define OutputDir "..\release_out"
#endif

[Setup]
AppId={{8E74A31E-4A9E-46B7-9B2C-6F3A9C5F2101}
AppName=Medya Günlüğü
AppVersion={#AppVersion}
AppVerName=Medya Günlüğü {#AppVersion}
AppPublisher=Medya Günlüğü
AppPublisherURL=https://github.com/vatoz661/AllMedia-tracker-app
AppSupportURL=https://github.com/vatoz661/AllMedia-tracker-app/issues
DefaultDirName={autopf}\MedyaGunlugu
DefaultGroupName=Medya Günlüğü
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir={#OutputDir}
OutputBaseFilename=MedyaGunlugu-Setup-Win64
SetupIconFile=MedyaGunlugu.ico
UninstallDisplayIcon={app}\MedyaGunlugu.exe
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern

[Languages]
Name: "turkish"; MessagesFile: "compiler:Languages\Turkish.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Masaüstünde kısayol oluştur"; GroupDescription: "Kısayollar:"
Name: "widgetdesktopicon"; Description: "Masaüstünde Widget kısayolu oluştur"; GroupDescription: "Kısayollar:"; Flags: unchecked
Name: "widgetstartup"; Description: "Masaüstü Widget'ı Windows açılışında otomatik başlat"; GroupDescription: "Başlangıç:"; Flags: unchecked

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\Medya Günlüğü\Medya Günlüğü"; Filename: "{app}\MedyaGunlugu.exe"
Name: "{autoprograms}\Medya Günlüğü\Medya Günlüğü Widget"; Filename: "{app}\MedyaGunlugu.exe"; Parameters: "--widget"
Name: "{autoprograms}\Medya Günlüğü\Medya Günlüğü Kaldır"; Filename: "{uninstallexe}"
Name: "{autodesktop}\Medya Günlüğü"; Filename: "{app}\MedyaGunlugu.exe"; Tasks: desktopicon
Name: "{autodesktop}\Medya Günlüğü Widget"; Filename: "{app}\MedyaGunlugu.exe"; Parameters: "--widget"; Tasks: widgetdesktopicon
Name: "{userstartup}\Medya Günlüğü Widget"; Filename: "{app}\MedyaGunlugu.exe"; Parameters: "--widget"; Tasks: widgetstartup

[Run]
Filename: "{app}\MedyaGunlugu.exe"; Description: "Medya Günlüğü'nü şimdi başlat"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; Kullanıcı verilerini (%LocalAppData%\MedyaGunlugu\data) korumak için silmiyoruz!
Type: filesandordirs; Name: "{app}\_internal"
