; RadRiskMap 0.7.1 - Windows installer (Inno Setup 6.6+)
; Designer / publisher: Edrees F. Hery
;
; Build:  bash build_exe/build_installer.sh          (PyInstaller one-folder build + this script)
;         "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" installer\RadRiskMap.iss
;                                                    (only the installer, from an existing build)
; Input:  build_exe\dist_onedir\RadRiskMap\  (RadRiskMap.exe + _internal\)  -> {app}
; Output: installer\Output\RadRiskMap_Setup_0.7.1.exe
;
; IAEA references: build_installer.sh copies the six PDFs from a local folder into
; build_exe\references\ and passes /DWithReferences; they are never kept in the repository.
;
; The user's encrypted databases (%APPDATA%\RadRiskMap\*.rrm) and backups are NEVER removed by the
; uninstaller: they hold security-sensitive records that only the user may decide to delete.
;
; This file is UTF-8 with BOM (Arabic custom messages).

#define AppName      "RadRiskMap"
#define AppVersion   "0.7.1"
#define AppPublisher "Edrees F. Hery"
#define AppExe       "RadRiskMap.exe"
#define ProgID       "RadRiskMap.Database"
#define AppUserModel "RadRiskMap.RadRiskMap"
#define DistGui      "..\build_exe\dist_onedir\RadRiskMap"

#if !FileExists(AddBackslash(SourcePath) + DistGui + "\" + AppExe)
  #error "Build missing - run: bash build_exe/build_installer.sh"
#endif

[Setup]
AppId={{9A00C5B5-7F92-498F-B2A7-260CFBA7D259}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher={#AppPublisher}
AppCopyright=© 2026 {#AppPublisher}
AppComments=National radiological risk map (Libya)
UninstallDisplayName={#AppName} {#AppVersion}
UninstallDisplayIcon={app}\{#AppExe}
VersionInfoVersion={#AppVersion}.0
VersionInfoProductName={#AppName}
VersionInfoProductVersion={#AppVersion}
VersionInfoProductTextVersion={#AppVersion}
VersionInfoCompany={#AppPublisher}
VersionInfoCopyright=© 2026 {#AppPublisher}
VersionInfoDescription={#AppName} {#AppVersion} Setup
; --- all users, 64-bit, Program Files
PrivilegesRequired=admin
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
DisableWelcomePage=no
DisableDirPage=no
UsePreviousAppDir=yes
UsePreviousTasks=yes
ChangesAssociations=yes
CloseApplications=yes
; --- languages: the user chooses at start, Arabic is preselected
ShowLanguageDialog=yes
LanguageDetectionMethod=none
; --- look
WizardStyle=modern
SetupIconFile=..\radriskmap\gui\assets\radriskmap.ico
WizardImageFile=images\wizard_164x314.bmp,images\wizard_192x386.bmp,images\wizard_246x459.bmp,images\wizard_273x556.bmp,images\wizard_328x604.bmp,images\wizard_355x700.bmp,images\wizard_410x797.bmp
WizardSmallImageFile=images\wizard_small_55x55.bmp,images\wizard_small_64x68.bmp,images\wizard_small_83x80.bmp,images\wizard_small_92x97.bmp,images\wizard_small_110x106.bmp,images\wizard_small_119x123.bmp,images\wizard_small_138x140.bmp
WizardImageBackColor=clWhite
; --- output
OutputDir=Output
OutputBaseFilename=RadRiskMap_Setup_{#AppVersion}
Compression=lzma2/ultra64
SolidCompression=yes
LZMAUseSeparateProcess=yes
SetupLogging=yes

[Languages]
Name: "arabic";  MessagesFile: "compiler:Languages\Arabic.isl";  LicenseFile: "LICENSE_ar.txt"
Name: "english"; MessagesFile: "compiler:Default.isl";           LicenseFile: "LICENSE_en.txt"

[Messages]
english.FinishedLabel=Setup has finished installing [name] on your computer.%n%nOn first start the program asks you to create the administrator account of the encrypted database. Keep that password safe, and set a recovery question afterwards (File > Recovery Question): without one, a forgotten password cannot be recovered.
arabic.FinishedLabel=اكتمل تثبيت [name] على جهازك.%n%nعند التشغيل الأول يطلب البرنامج إنشاء حساب المدير لقاعدة البيانات المشفّرة. احتفظ بكلمة المرور في مكان آمن، ثم اضبط سؤال الاسترجاع (ملف ← سؤال استرجاع كلمة المرور): فبدونه لا يمكن استرجاع كلمة المرور إذا نسيتها.

[CustomMessages]
english.TypeFull=Full installation
english.TypeCompact=Compact installation (program only)
english.TypeCustom=Custom installation
english.CompMain=Main program (RadRiskMap)
english.CompSamples=Samples (Excel templates, sample reports)
english.CompReferences=IAEA references (six PDF publications, opened from Help)
english.References=IAEA references
english.GroupAssoc=File associations:
english.TaskAssoc=Open RadRiskMap databases (.rrm) with RadRiskMap
english.ProgIdName=RadRiskMap encrypted database
english.ManualAR=User Manual (Arabic)
english.ManualEN=User Manual (English)
english.ReleaseNotes=Release Notes
english.Samples=Samples
english.Licenses=Licenses
english.ViewReleaseNotes=View release notes
english.AppDescription=National radiological risk map (Libya)
english.DataKept=Your encrypted databases and backups were NOT removed:%n%n  %1%n  and your backup folder.%n%nDelete them yourself only if you are sure they are no longer needed.

arabic.TypeFull=تثبيت كامل
arabic.TypeCompact=تثبيت محدود (البرنامج فقط)
arabic.TypeCustom=تثبيت مخصص
arabic.CompMain=البرنامج الرئيسي (RadRiskMap)
arabic.CompSamples=نماذج (قوالب Excel وتقارير نموذجية)
arabic.CompReferences=مراجع الوكالة الدولية للطاقة الذرية (ست منشورات PDF تُفتح من قائمة المساعدة)
arabic.References=مراجع الوكالة الدولية للطاقة الذرية
arabic.GroupAssoc=ربط أنواع الملفات:
arabic.TaskAssoc=فتح قواعد بيانات RadRiskMap (.rrm) باستخدام RadRiskMap
arabic.ProgIdName=قاعدة بيانات RadRiskMap مشفّرة
arabic.ManualAR=دليل المستخدم (عربي)
arabic.ManualEN=دليل المستخدم (إنجليزي)
arabic.ReleaseNotes=ملاحظات الإصدار
arabic.Samples=نماذج
arabic.Licenses=التراخيص
arabic.ViewReleaseNotes=عرض ملاحظات الإصدار
arabic.AppDescription=الخريطة الوطنية للمخاطر الإشعاعية — ليبيا
arabic.DataKept=لم يتم حذف قواعد البيانات المشفّرة ولا النسخ الاحتياطية:%n%n  %1%n  ومجلد النسخ الاحتياطية.%n%nلا تحذفها إلا إذا كنت متأكداً من عدم الحاجة إليها.

[Types]
Name: "full";    Description: "{cm:TypeFull}"
Name: "compact"; Description: "{cm:TypeCompact}"
Name: "custom";  Description: "{cm:TypeCustom}"; Flags: iscustom

[Components]
Name: "main";    Description: "{cm:CompMain}";    Types: full compact custom; Flags: fixed
Name: "samples"; Description: "{cm:CompSamples}"; Types: full
#ifdef WithReferences
Name: "references"; Description: "{cm:CompReferences}"; Types: full custom
#endif

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"
Name: "assoc";       Description: "{cm:TaskAssoc}";         GroupDescription: "{cm:GroupAssoc}"

[Files]
; one-folder PyInstaller build (the LGPL Qt libraries stay replaceable files in _internal)
Source: "{#DistGui}\*"; DestDir: "{app}"; Components: main; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "LICENSE_en.txt";       DestDir: "{app}"; Components: main; Flags: ignoreversion
Source: "LICENSE_ar.txt";       DestDir: "{app}"; Components: main; Flags: ignoreversion
Source: "RELEASE_NOTES_en.txt"; DestDir: "{app}"; Components: main; Flags: ignoreversion
Source: "RELEASE_NOTES_ar.txt"; DestDir: "{app}"; Components: main; Flags: ignoreversion
Source: "licenses\*";           DestDir: "{app}\licenses"; Components: main; Flags: ignoreversion
Source: "..\docs\samples\*";    DestDir: "{app}\Samples"; Components: samples; Flags: ignoreversion
; manuals: found by Help > User Manual in {app}\docs (radriskmap.gui.manual.docs_dir)
Source: "..\docs\RadRiskMap_User_Manual_AR.pdf"; DestDir: "{app}\docs"; Components: main; Flags: ignoreversion
Source: "..\docs\RadRiskMap_User_Manual_EN.pdf"; DestDir: "{app}\docs"; Components: main; Flags: ignoreversion
#ifdef WithReferences
; IAEA publications: found by Help > IAEA references in {app}\References (radriskmap.gui.help_dialogs)
Source: "..\build_exe\references\*.pdf"; DestDir: "{app}\References"; Components: references; Flags: ignoreversion
#endif

[InstallDelete]
; files of an older build that the new one no longer contains (keeps _internal consistent on upgrade)
Type: filesandordirs; Name: "{app}\_internal"
; its name said RAIS, but it is a table of any program: Register_SAMPLE.csv now
Type: files; Name: "{app}\Samples\RAIS_export_SAMPLE.csv"

[Icons]
Name: "{group}\{#AppName}";        Filename: "{app}\{#AppExe}"; AppUserModelID: "{#AppUserModel}"; Comment: "{cm:AppDescription}"
Name: "{group}\{cm:ManualAR}";     Filename: "{app}\docs\RadRiskMap_User_Manual_AR.pdf"
Name: "{group}\{cm:ManualEN}";     Filename: "{app}\docs\RadRiskMap_User_Manual_EN.pdf"
Name: "{group}\{cm:ReleaseNotes}"; Filename: "{app}\RELEASE_NOTES_en.txt"; Languages: english
Name: "{group}\{cm:ReleaseNotes}"; Filename: "{app}\RELEASE_NOTES_ar.txt"; Languages: arabic
Name: "{group}\{cm:Samples}";      Filename: "{app}\Samples"; Components: samples
Name: "{group}\{cm:Licenses}";     Filename: "{app}\licenses"
#ifdef WithReferences
Name: "{group}\{cm:References}";   Filename: "{app}\References"; Components: references
#endif
Name: "{group}\{cm:UninstallProgram,{#AppName}}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}";  Filename: "{app}\{#AppExe}"; AppUserModelID: "{#AppUserModel}"; Comment: "{cm:AppDescription}"; Tasks: desktopicon

[Registry]
; ---- ProgID RadRiskMap.Database (ours alone -> removed on uninstall)
Root: HKA; Subkey: "Software\Classes\{#ProgID}"; ValueType: string; ValueName: ""; ValueData: "{cm:ProgIdName}"; Flags: uninsdeletekey; Tasks: assoc
Root: HKA; Subkey: "Software\Classes\{#ProgID}\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: """{app}\{#AppExe}"",0"; Tasks: assoc
Root: HKA; Subkey: "Software\Classes\{#ProgID}\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\{#AppExe}"" ""%1"""; Tasks: assoc
; ---- .rrm is RadRiskMap's own extension
Root: HKA; Subkey: "Software\Classes\.rrm"; ValueType: string; ValueName: ""; ValueData: "{#ProgID}"; Flags: uninsdeletevalue uninsdeletekeyifempty; Tasks: assoc
Root: HKA; Subkey: "Software\Classes\.rrm\OpenWithProgids"; ValueType: string; ValueName: "{#ProgID}"; ValueData: ""; Flags: uninsdeletevalue uninsdeletekeyifempty; Tasks: assoc
; ---- "Open with" entry
Root: HKA; Subkey: "Software\Classes\Applications\{#AppExe}"; ValueType: string; ValueName: "FriendlyAppName"; ValueData: "{#AppName}"; Flags: uninsdeletekey; Tasks: assoc
Root: HKA; Subkey: "Software\Classes\Applications\{#AppExe}\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\{#AppExe}"" ""%1"""; Tasks: assoc
Root: HKA; Subkey: "Software\Classes\Applications\{#AppExe}\SupportedTypes"; ValueType: string; ValueName: ".rrm"; ValueData: ""; Tasks: assoc
; ---- App Paths: "RadRiskMap" works in Win+R
Root: HKA; Subkey: "Software\Microsoft\Windows\CurrentVersion\App Paths\{#AppExe}"; ValueType: string; ValueName: ""; ValueData: "{app}\{#AppExe}"; Flags: uninsdeletekey
Root: HKA; Subkey: "Software\Microsoft\Windows\CurrentVersion\App Paths\{#AppExe}"; ValueType: string; ValueName: "Path"; ValueData: "{app}"

[Run]
Filename: "{app}\{#AppExe}"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent
Filename: "{app}\RELEASE_NOTES_ar.txt"; Description: "{cm:ViewReleaseNotes}"; Flags: postinstall shellexec skipifsilent nowait unchecked; Languages: arabic
Filename: "{app}\RELEASE_NOTES_en.txt"; Description: "{cm:ViewReleaseNotes}"; Flags: postinstall shellexec skipifsilent nowait unchecked; Languages: english

[Code]
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  DataDir: String;
begin
  { never delete the user's databases or backups; just say where they are }
  if CurUninstallStep = usPostUninstall then
  begin
    DataDir := ExpandConstant('{userappdata}\{#AppName}');
    if DirExists(DataDir) then
      SuppressibleMsgBox(FmtMessage(CustomMessage('DataKept'), [DataDir]), mbInformation, MB_OK, IDOK);
  end;
end;
