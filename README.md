# HuellaControl — asistencia por huella y gestión de personal

Programa de escritorio para Windows hecho con [Flet](https://flet.dev) 1.0.5 (Python + Flutter), con la misma
estructura que ShowPDF: un motor sin interfaz (`src/nucleo`) y la interfaz de escritorio (`src/interfaz`).
Se adapta a cualquier empresa o institución (nombre, RUC, logo, color), trabaja con el lector **ZKTeco ZK9500**
(y los demás modelos del SDK ZKFinger) y está preparado para agregar otras marcas. Todo se guarda en el equipo;
para llevar los datos a otra PC se exporta un respaldo cifrado.

## Funciones

**Modo marcación** (la pantalla del personal)
- Reloj grande, marca de la empresa, estado del lector y las últimas marcaciones del día.
- Pone el dedo → tarjeta de confirmación con foto, nombre, tipo de marca, hora y si llegó a tiempo
  («Tardanza de 7 min», «Jornada de hoy: 8 h 05 min»). Luz verde/roja y pitido en el lector.
- Tipo de marca **automático** (entrada → salida a refrigerio → retorno → salida) o elegido antes de marcar
  tocando el botón o con **F1–F4** (Esc vuelve a automático).
- Ignora la marca repetida dentro de N minutos («Ya registraste tu entrada a las 08:01»).
- Marcación alternativa con **DNI + PIN** (teclado numérico táctil) para quien tenga huellas difíciles de leer.
- Pantalla completa opcional; cerrar el programa pide una cuenta de administrador.

**Administración** (con usuario y contraseña)
- **Panel**: presentes, tardanzas, faltas y en refrigerio de hoy; gráfico de los últimos 7 días; últimas
  marcaciones; alertas (personal sin huella o sin horario, lector desconectado, jornadas incompletas, respaldos).
- **Personal**: expediente en tres pestañas — datos personales (documento, nacimiento, contacto de emergencia),
  laboral (área, cargo, horario de base, ingreso, tipo y fin de contrato) y remuneración (mensual, diaria o por
  hora, asignación familiar, ONP/AFP). Búsqueda y filtros; muestra el turno que le toca hoy; activar/desactivar;
  PIN; importación masiva desde Excel o CSV (también sueldo, contrato y fechas).
- **Huellas**: diagrama de las dos manos, 3 lecturas por dedo con la imagen en vivo, verificación de que la
  huella no pertenezca a otra persona, varias huellas por trabajador.
- **Horarios y turnos**: horarios por día con refrigerio, tolerancia y color; turnos nocturnos; plantillas
  (administrativo, mañana, tarde, noche, medio tiempo). **Programación de turnos**: grilla semanal de todo el
  personal, asignación de un turno por fechas y **rotaciones semanales** (mañana → tarde → noche). Al cambiar el
  horario de alguien, sus días pasados conservan el que tenían (historial).
- **Asistencia**: el día de cada trabajador (entrada, refrigerio, salida, horas, tardanza, estado); detalle con
  todas sus marcas; **marcación manual** y **anulación** siempre con motivo (nunca se borra ni edita una marca);
  justificaciones (vacaciones, descanso médico, licencias…) y feriados (carga los nacionales del Perú).
- **Remuneraciones** (pre-planilla referencial del mes o de la quincena): básico, asignación familiar, descuento
  por faltas y tardanzas, horas extra al 25 % y 35 %, bonos, comisiones, adelantos y préstamos, aporte ONP/AFP,
  neto estimado y EsSalud del empleador. Exporta a Excel/PDF y genera **boletas de pago referenciales** en PDF.
  Solo lo ven Administrador y Recursos humanos. No reemplaza la PLAME (no calcula renta de 5.ª, CTS,
  gratificaciones ni vacaciones).
- **Reportes** con logo y datos de la empresa, en **Excel, PDF y CSV**: Registro de control de asistencia
  (formato D.S. 004-2006-TR, con firmas), asistencia detallada, resumen por trabajador, tardanzas, faltas e
  incompletos, horas extra y marcaciones (auditoría).
- **Ajustes**: empresa y marca (con vista previa) y áreas, lector (probar lectura, reconectar, luces y sonido),
  marcación, reglas de cálculo, remuneraciones (RMV, % ONP/AFP/EsSalud, recargos de horas extra), usuarios y
  roles, respaldo y migración, seguridad (verificar integridad, bitácora) y «Acerca de».
- **Panel**: además de la asistencia del día, avisa de contratos vencidos o por vencer (30 días) y cumpleaños.

**Seguridad y normas** — ver [docs/SEGURIDAD_Y_NORMAS.md](docs/SEGURIDAD_Y_NORMAS.md): huellas cifradas con
AES-256-GCM y clave protegida por Windows (DPAPI), contraseñas con scrypt, bloqueo por intentos, roles, cierre por
inactividad, firmas HMAC encadenadas en marcaciones y bitácora, conservación de 5 años, Ley 29733.

## Puesta en marcha con el ZK9500

1. Instala el controlador del lector en la PC: `ZKFinger SDK V10.0-Windows-Lite\setup.exe`.
2. Instala HuellaControl (`dist\HuellaControl-1.0.0-instalador.exe`) o usa el portable.
3. La primera vez se abre el asistente: nombre, RUC, logo y color de la empresa; cuenta de administrador; lector.
4. En **Personal**, registra a los trabajadores (o impórtalos desde Excel) y sus huellas (recomendado: el índice
   de cada mano).
5. Pulsa **Modo marcación**: el equipo queda listo para que el personal marque.

Detalles del lector y cómo agregar otras marcas: [docs/LECTORES.md](docs/LECTORES.md).

## Llevar los datos a otra PC

En la PC de origen: **Ajustes › Respaldo y migración › Exportar respaldo** → archivo `.hcbak` protegido con una
contraseña. En la PC nueva: instala HuellaControl (y el controlador del lector), completa el asistente con
cualquier dato y usa **Restaurar desde archivo**. Se reemplazan todos los datos (antes se guarda una copia de los
que había) y las huellas siguen funcionando, porque la clave viaja dentro del respaldo cifrado.

También conviene activar el **respaldo automático externo** (USB, disco externo o carpeta de red): una copia
cifrada por día, se guardan las últimas 30.

## Estructura

```
src/main.py                Punto de entrada (ventana, instancia única)
src/nucleo/                Motor sin interfaz
  config.py                Rutas, constantes, ajustes por defecto
  basedatos.py             SQLite: esquema, cadena de integridad, usuarios, bitácora
  seguridad.py             scrypt, DPAPI, AES-256-GCM, HMAC
  asistencia.py            Reglas: horario de cada día (turnos por período), tipo de marca, tardanza, horas
  planilla.py, boletas.py  Pre-planilla referencial y boletas de pago en PDF
  reportes.py, exportar.py Reportes y exportación a Excel / PDF / CSV
  respaldo.py              Respaldos cifrados, migración y copias automáticas
  importar.py, feriados.py Importación de personal y feriados del Perú
  lectores/                base.py (interfaz), zkteco.py (SDK ZKFinger), simulado.py, servicio.py (hilo)
src/interfaz/              Interfaz Flet: app, shell, kiosco, panel, personal, enrolar, horarios (y
                           programación de turnos), asistencia, remuneraciones, reportes, ajustes, bienvenida,
                           acceso, estilo, medios
src/assets/                Ícono (lo dibuja arte/generar_icono.py)
tests/                     Pruebas del motor y prueba de humo de la interfaz (pytest)
scripts/datos_demo.py      Carpeta de datos de demostración (lector simulado)
scripts/capturas.py        Recorre la app en el navegador (Edge) y guarda capturas
instalador/                Inno Setup (HuellaControl.iss) e imágenes del asistente
docs/                      Lectores, seguridad y normas
```

## Desarrollo

```powershell
uv venv .venv --python 3.12
uv pip install --python .venv\Scripts\python.exe -e ".[dev]"
.venv\Scripts\python.exe -m pytest                 # 60 pruebas
.venv\Scripts\flet.exe run src\main.py              # abre la app (datos reales en %LOCALAPPDATA%\HuellaControl)
```

Para probar sin tocar los datos reales, usa otra carpeta con `HUELLACONTROL_DATOS`:

```powershell
.venv\Scripts\python.exe scripts\datos_demo.py C:\temp\demo     # 12 trabajadores con sueldos, turnos rotativos, 5 semanas
$env:HUELLACONTROL_DATOS = "C:\temp\demo"; .venv\Scripts\flet.exe run src\main.py
# usuario: admin · contraseña: Demo2026 · lector simulado (panel «Simulador» en el modo marcación)
```

Probar en el navegador: `$env:HUELLACONTROL_WEB = "8550"; .venv\Scripts\python.exe src\main.py` y abrir
http://127.0.0.1:8550 (o `scripts\capturas.py` para capturas automáticas).

## Compilar para Windows

```powershell
winget install JRSoftware.InnoSetup                               # una sola vez
powershell -ExecutionPolicy Bypass -File build_windows.ps1         # instalador y portable en dist\
```

El script corre las pruebas, dibuja las imágenes del instalador y empaqueta con `flet pack`. El instalador se
instala sin permisos de administrador, puede abrir HuellaControl al iniciar Windows y, al desinstalar, conserva
los datos salvo doble confirmación. Sin firma de código, Windows SmartScreen avisa la primera vez
(«Más información › Ejecutar de todas formas»).
