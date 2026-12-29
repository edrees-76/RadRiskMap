; RadRiskMap 0.7.3 - Windows installer (Inno Setup 6.6+)
; Designer / publisher: Edrees F. Hery
;
; Build:  bash build_exe/build_installer.sh          (PyInstaller one-folder build + this script)
;         "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" installer\RadRiskMap.iss
;                                                    (only the installer, from an existing build)
; Input:  build_exe\dist_onedir\RadRiskMap\  (RadRiskMap.exe + _internal\)  -> {app}
; Output: installer\Output\RadRiskMap_Setup_0.7.3.exe
;
; IAEA references: build_installer.sh copies the six PDFs from a local folder into
; build_exe\references\ and passes /DWithReferences; they are never kept in the repository.
;
; The user's encrypted databases (%APPDATA%\RadRiskMap\*.rrm) and backups are NEVER removed by the
; uninstaller: they hold security-sensitive records that only the user may decide to delete.
;
; This file is UTF-8 with BOM (Arabic custom messages).

#define AppName      "RadRiskMap"
#define AppVersion   "0.7.3"
#define AppPublisher "Edrees F. Hery"
#define AppExe       "RadRiskMap.exe"
#define ProgID       "RadRiskMap.Database"
#define AppUserModel "RadRiskMap.RadRiskMap"
#define DistGui      "..\build_exe\dist_onedir\RadRiskMap"

#if !FileExists(AddBackslash(SourcePath) + DistGui + "\" + AppExe)
  #error "Build missing - run: bash build_exe/build_installer.sh"
#endif

; the sign of RAIS (make_wizard_images.py); its pictures are not in the repository
#if FileExists(AddBackslash(SourcePath) + "images\rais_240.bmp")
  #define WithRaisSign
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
english.FinishedLabel=Setup has finished installing [name] on your computer.%n%nOn first start the program asks where to keep the encrypted database, and you create its administrator account. Keep that password safe, and set a recovery question afterwards (File > Recovery Question): without one, a forgotten password cannot be recovered.
arabic.FinishedLabel=اكتمل تثبيت [name] على جهازك.%n%nعند التشغيل الأول تختار مكان قاعدة البيانات المشفّرة، وتنشئ حساب المدير. احتفظ بكلمة المرور في مكان آمن، ثم اضبط سؤال الاسترجاع (ملف ← سؤال استرجاع كلمة المرور): فبدونه لا يمكن استرجاع كلمة المرور إذا نسيتها.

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
english.DataKeptTitle=Your database was not deleted
english.DataKept=It is here:%n%n%1%n%nYour backups were not deleted either. Delete these files yourself only if you are sure that they are no longer needed.
english.DataKeptLast=The last database that was opened is not there now. The disk or the network may not be connected, or the file was moved. Its place was:%n%n%1
english.OpenDataPlace=Open the place of the database
english.CloseMessage=Close
english.RaisSupports=Supports
english.RaisTitle=Working with RAIS+
english.RaisSubTitle=RadRiskMap supports RAIS+, the register program of the IAEA.
english.RaisText=RAIS+ is the program of the International Atomic Energy Agency (IAEA) in which a regulatory authority keeps its official register.%n%n•  Enter the data where you like: in RAIS+, in RadRiskMap, or in both. Then make the two registers equal from the RAIS+ page of the program.%n•  What moves between them: facilities, sealed sources, and the state and place of each source.%n•  The data moves in Excel files that you save and choose. RadRiskMap does not connect to RAIS+ and writes nothing into it, and your register does not change before you agree.%n•  RadRiskMap also works without RAIS+. This installer does not install RAIS+.%n•  The steps are in chapter 8 of the user manual.
english.RaisNote=RadRiskMap is not a product of the IAEA, and the IAEA has not endorsed it. The name and the emblem only say which program is meant.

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
arabic.DataKeptTitle=لم تُحذف قاعدة البيانات
arabic.DataKept=مكانها:%n%n%1%n%nولم تُحذف النسخ الاحتياطية أيضاً. لا تحذف هذه الملفات بنفسك إلا إذا كنت متأكداً من عدم الحاجة إليها.
arabic.DataKeptLast=آخر قاعدة بيانات فُتحت ليست في مكانها الآن. قد يكون القرص أو الشبكة غير موصول، أو نُقل الملف. كان مكانها:%n%n%1
arabic.OpenDataPlace=فتح مكان قاعدة البيانات
arabic.CloseMessage=إغلاق
arabic.RaisSupports=يدعم منظومة
arabic.RaisTitle=العمل مع منظومة RAIS+‎
arabic.RaisSubTitle=يدعم RadRiskMap منظومة RAIS+‎، وهي برنامج السجل الرقابي من الوكالة الدولية للطاقة الذرية.
arabic.RaisText=منظومة RAIS+‎ من الوكالة الدولية للطاقة الذرية، تحفظ فيها الجهة الرقابية سجلها الرسمي.%n%n•  أدخل البيانات حيث تريد: في RAIS+‎، أو في RadRiskMap، أو في البرنامجين معاً. ثم اجعل السجلين متطابقين من صفحة RAIS+‎ في البرنامج.%n•  ما ينتقل بينهما: المنشآت، والمصادر المختومة، وحالة كل مصدر ومكانه.%n•  تنتقل البيانات في ملفات Excel تحفظها أنت وتختارها. لا يتصل RadRiskMap بمنظومة RAIS+‎ ولا يكتب فيها شيئاً، ولا يتغيّر سجلك قبل أن توافق.%n•  يعمل RadRiskMap دون RAIS+‎ أيضاً. وهذا المثبّت لا يثبّت RAIS+‎.%n•  الخطوات في الفصل 8 من دليل المستخدم.
arabic.RaisNote=ليس RadRiskMap من منتجات الوكالة، ولم تعتمده الوكالة. الاسم والشعار للدلالة على البرنامج المقصود فقط.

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
#ifdef WithRaisSign
; shown by the wizard itself; first, so that it is unpacked without delay
Source: "images\rais_*.bmp"; Flags: dontcopy
#endif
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
{ the largest picture of the sign that fits }
function RaisWidth(const Room: Integer): Integer;
var
  Widths: array of Integer;
  I: Integer;
begin
  Widths := [240, 280, 320, 360, 400, 460, 520, 600, 680, 760];
  Result := Widths[0];
  for I := 0 to GetArrayLength(Widths) - 1 do
    if Widths[I] <= Room then
      Result := Widths[I];
end;

{ "Supports" and under it the sign of RAIS, in the middle of the given place; at most Room wide;
  returns the height }
function AddRaisSign(const Page: TWinControl; const Left, Top, Width, Room: Integer): Integer;
var
  Words: TNewStaticText;
#ifdef WithRaisSign
  Sign: TBitmapImage;
  FileName: String;
#endif
begin
  Words := TNewStaticText.Create(WizardForm);
  Words.Parent := Page;
  Words.Caption := CustomMessage('RaisSupports');
#ifndef WithRaisSign
  Words.Caption := Words.Caption + ' RAIS';
#endif
  Words.Left := Left + (Width - Words.Width) div 2;
  Words.Top := Top;
  Result := Words.Height;
#ifdef WithRaisSign
  FileName := 'rais_' + IntToStr(RaisWidth(Room)) + '.bmp';
  if not FileExists(ExpandConstant('{tmp}\') + FileName) then
    ExtractTemporaryFile(FileName);
  Sign := TBitmapImage.Create(WizardForm);
  Sign.Parent := Page;
  Sign.AutoSize := True;
  Sign.Bitmap.LoadFromFile(ExpandConstant('{tmp}\') + FileName);
  Sign.Left := Left + (Width - Sign.Width) div 2;
  Sign.Top := Top + Words.Height + ScaleY(4);
  Result := Result + ScaleY(4) + Sign.Height;
#endif
end;

{ words over the whole width of the page about RAIS+; returns where the next ones start }
function AddRaisText(const Page: TWizardPage; const Top: Integer; const Text: String; const Grey: Boolean): Integer;
var
  Words: TNewStaticText;
begin
  Words := TNewStaticText.Create(Page);
  Words.Parent := Page.Surface;
  Words.AutoSize := False;
  Words.WordWrap := True;
  Words.Left := 0;
  Words.Top := Top;
  Words.Width := Page.SurfaceWidth;
  Words.Caption := Text;
  if Grey then
    Words.Font.Color := clGrayText;
  Words.AdjustHeight;
  Result := Top + Words.Height + ScaleY(10);
end;

procedure InitializeWizard;
var
  Page: TWizardPage;
  Room, High, Next: Integer;
begin
  { Welcome: the sign at the bottom, under the text }
  Room := ScaleY(86);
  WizardForm.WelcomeLabel2.Height := WizardForm.WelcomePage.ClientHeight - WizardForm.WelcomeLabel2.Top - Room - ScaleY(8);
  AddRaisSign(WizardForm.WelcomePage, WizardForm.WelcomeLabel2.Left,
    WizardForm.WelcomePage.ClientHeight - Room, WizardForm.WelcomeLabel2.Width, WizardForm.WelcomeLabel2.Width);

  { after the licence: what the support of RAIS+ means }
  Page := CreateCustomPage(wpLicense, CustomMessage('RaisTitle'), CustomMessage('RaisSubTitle'));
  High := AddRaisSign(Page.Surface, 0, 0, Page.SurfaceWidth, Page.SurfaceWidth * 3 div 4);
  Next := AddRaisText(Page, High + ScaleY(10), CustomMessage('RaisText'), False);
  AddRaisText(Page, Next, CustomMessage('RaisNote'), True);
end;

{ the database that the program opened last, from the settings of one user }
function SavedPlace(const RootKey: Integer; const User: String; var Path: String): Boolean;
begin
  Result := RegQueryStringValue(RootKey, User + 'Software\{#AppName}\{#AppName}\db', 'path', Path) and (Path <> '');
end;

function DatabasePlace: String;
var
  Users: TArrayOfString;
  I: Integer;
begin
  if SavedPlace(HKEY_CURRENT_USER, '', Result) then
    Exit;
  { the password of another administrator was given: look at the users who are logged in }
  if RegGetSubkeyNames(HKEY_USERS, '', Users) then
    for I := 0 to GetArrayLength(Users) - 1 do
      if SavedPlace(HKEY_USERS, Users[I] + '\', Result) then
        Exit;
  Result := '';
end;

{ never delete the user's databases or backups; say where they are, and open the place if asked }
procedure TellDatabasePlace(const Path: String);
var
  Text, Arguments: String;
  Code: Integer;
begin
  if FileExists(Path) then
  begin
    Text := 'DataKept';
    Arguments := '/select,"' + Path + '"';
  end
  else if DirExists(Path) then
  begin
    Text := 'DataKept';
    Arguments := '"' + Path + '"';
  end
  else
  begin
    { also a network drive, which this program cannot see: the Explorer of the user may }
    Text := 'DataKeptLast';
    Arguments := '"' + ExtractFileDir(Path) + '"';
  end;
  if SuppressibleTaskDialogMsgBox(CustomMessage('DataKeptTitle'), FmtMessage(CustomMessage(Text), [Path]),
    mbInformation, MB_YESNO, [CustomMessage('OpenDataPlace'), CustomMessage('CloseMessage')], 0, IDNO) = IDYES then
    Exec(ExpandConstant('{win}\explorer.exe'), Arguments, '', SW_SHOWNORMAL, ewNoWait, Code);
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Path: String;
begin
  if CurUninstallStep = usPostUninstall then
  begin
    Path := DatabasePlace;
    if Path = '' then
    begin
      Path := ExpandConstant('{userappdata}\{#AppName}');
      if not DirExists(Path) then
        Exit;
    end;
    TellDatabasePlace(Path);
  end;
end;
