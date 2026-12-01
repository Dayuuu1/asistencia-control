; Instalador de HuellaControl (Inno Setup 6). Lo compila build_windows.ps1, que pasa rutas y versión con /D:
;   ISCC.exe /DVersion=1.0.0 /DCarpeta=...\HuellaControl /DIcono=...\icon.ico /DSalida=...\dist HuellaControl.iss
;
; - Se instala para el usuario actual (sin permisos de administrador) en %LOCALAPPDATA%\Programs\HuellaControl;
;   el asistente permite elegir «para todos los usuarios».
; - Opcional: iniciar HuellaControl al encender el equipo (lo usual en una PC dedicada a marcar).
; - Si el programa está abierto (mutex HuellaControl-Abierto) pide cerrarlo antes de actualizar o desinstalar.
; - Al desinstalar NO borra los datos salvo que se confirme dos veces: la ley exige conservar el registro de
;   asistencia 5 años (D.S. 004-2006-TR).

#ifndef Version
  #define Version "1.0.0"
#endif
#ifndef Carpeta
  #error Falta /DCarpeta (la carpeta con HuellaControl.exe que arma flet pack --onedir)
#endif
#ifndef Salida
  #define Salida "..\dist"
#endif
#ifndef Editor
  #define Editor "Dev_Dayuuu"
#endif

#define Nombre "HuellaControl"
#define Exe "HuellaControl.exe"

[Setup]
AppId={{89572AE7-31C1-4B19-A224-E8C5AEA147FD}
AppName={#Nombre}
AppVersion={#Version}
AppVerName={#Nombre} {#Version}
AppPublisher={#Editor}
AppCopyright=(c) 2026 {#Editor}
VersionInfoVersion={#Version}.0
VersionInfoCompany={#Editor}
VersionInfoDescription=Instalador de {#Nombre}
VersionInfoProductName={#Nombre}
DefaultDirName={autopf}\{#Nombre}
DefaultGroupName={#Nombre}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
WizardStyle=modern
WizardSizePercent=110
#ifdef Icono
SetupIconFile={#Icono}
#endif
#ifdef ImagenGrande
WizardImageFile={#ImagenGrande}
#endif
#ifdef ImagenChica
WizardSmallImageFile={#ImagenChica}
#endif
UninstallDisplayIcon={app}\{#Exe}
UninstallDisplayName={#Nombre}
OutputDir={#Salida}
OutputBaseFilename={#Nombre}-{#Version}-instalador
Compression=lzma2/ultra64
SolidCompression=yes
LZMAUseSeparateProcess=yes
AppMutex=HuellaControl-Abierto
CloseApplications=yes
RestartApplications=no
ShowLanguageDialog=no

[Languages]
Name: "es"; MessagesFile: "compiler:Languages\Spanish.isl"

[CustomMessages]
es.TareaEscritorio=Crear un acceso directo en el escritorio
es.TareaInicio=Abrir HuellaControl al iniciar sesión en Windows (recomendado en la PC de marcación)
es.GrupoAccesos=Accesos directos:
es.GrupoInicio=Inicio automático:
es.AbrirAhora=Abrir HuellaControl
es.Controlador=Recuerde: para usar un lector ZKTeco (ZK9500, ZK4500, SLK20R, Live20R…) instale en este equipo el controlador del SDK ZKFinger (setup.exe del paquete «ZKFinger SDK»). Sin lector, HuellaControl funciona con el simulador.
es.BorrarDatos=¿Borrar también los datos de HuellaControl de este equipo (personal, huellas, marcaciones, usuarios y ajustes)?%n%nIMPORTANTE: la ley exige conservar el registro de asistencia durante 5 años. Antes de borrar, exporte un respaldo desde Ajustes › Respaldo y migración.%n%nElija «No» para conservarlos (recomendado).
es.BorrarDatos2=Los datos se borrarán de forma definitiva. ¿Exportó un respaldo y desea continuar?

[Tasks]
Name: "escritorio"; Description: "{cm:TareaEscritorio}"; GroupDescription: "{cm:GrupoAccesos}"
Name: "inicio"; Description: "{cm:TareaInicio}"; GroupDescription: "{cm:GrupoInicio}"; Flags: unchecked

[Files]
Source: "{#Carpeta}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[InstallDelete]
; Una actualización no mezcla librerías nuevas con restos de la versión anterior.
Type: filesandordirs; Name: "{app}\_internal"

[Icons]
Name: "{autoprograms}\{#Nombre}"; Filename: "{app}\{#Exe}"; Comment: "Control de asistencia por huella digital"
Name: "{autodesktop}\{#Nombre}"; Filename: "{app}\{#Exe}"; Tasks: escritorio

[Registry]
Root: HKA; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "{#Nombre}"; ValueData: """{app}\{#Exe}"""; Flags: uninsdeletevalue; Tasks: inicio

[Run]
Filename: "{app}\{#Exe}"; Description: "{cm:AbrirAhora}"; Flags: nowait postinstall skipifsilent

[Code]
procedure CurPageChanged(CurPageID: Integer);
begin
  if CurPageID = wpFinished then
    WizardForm.FinishedLabel.Caption := WizardForm.FinishedLabel.Caption + #13#10#13#10 + CustomMessage('Controlador');
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Datos: String;
begin
  if CurUninstallStep = usPostUninstall then
  begin
    Datos := ExpandConstant('{localappdata}\{#Nombre}');
    if DirExists(Datos) and not UninstallSilent then
      if MsgBox(CustomMessage('BorrarDatos'), mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
        if MsgBox(CustomMessage('BorrarDatos2'), mbError, MB_YESNO or MB_DEFBUTTON2) = IDYES then
          DelTree(Datos, True, True, True);
  end;
end;
