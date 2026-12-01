# Seguridad, calidad y normas

Cómo HuellaControl atiende las normas peruanas que aplican a un control de asistencia biométrico y las buenas
prácticas de calidad y seguridad de software. No es una certificación: es el criterio con el que se diseñó, para
que la empresa lo revise con su área legal o de seguridad.

## Registro de control de asistencia — D.S. N.° 004-2006-TR (modificado por el D.S. N.° 011-2006-TR)

| Exigencia | Cómo se cumple |
|---|---|
| Registro permanente, en medio físico o digital, que el trabajador consigna personalmente | Cada marca la hace el trabajador con su huella (o DNI + PIN si su huella no se lee). |
| Datos del empleador (razón social, RUC) y del trabajador (nombre, documento) | Ajustes › Empresa; ficha del trabajador. Aparecen en el reporte «Registro de control de asistencia». |
| Fecha, hora y minutos de ingreso y salida; sobretiempo | Se guardan con segundos. El reporte trae ingreso, refrigerio, salida, horas laboradas, tardanza y sobretiempo por día, con totales y líneas de firma. |
| El empleador no puede modificar ni anular retroactivamente los registros | Las marcaciones nunca se editan ni se borran. Una corrección es una marca **manual** nueva (con usuario y motivo) o una **anulación** en otra tabla (con usuario y motivo). Ambas quedan visibles en el reporte «Marcaciones (auditoría)» y en la bitácora. |
| Conservar los registros 5 años | No se puede eliminar a un trabajador que marcó (solo desactivarlo). El desinstalador no borra los datos salvo doble confirmación. Respaldos cifrados diarios y migración entre equipos. |
| Integridad del registro | Firma HMAC-SHA256 encadenada en cada marcación y en la bitácora, con un «ancla» firmada: Ajustes › Seguridad › Verificar detecta filas alteradas, insertadas o borradas fuera del programa. |

## Horarios y remuneraciones

- **Historial de horarios**: cambiar el horario de un trabajador no recalcula sus días pasados; quedan con el
  horario que tenían (asignación por período). Los turnos programados y las rotaciones también tienen fechas.
- **Sobretiempo (D.S. N.° 007-2002-TR)**: la pre-planilla paga las dos primeras horas extra del día con un
  recargo de 25 % y las siguientes con 35 % sobre el valor hora (configurable, nunca por debajo de lo legal).
- **Asignación familiar (Ley N.° 25129)**: 10 % de la RMV, que se configura en Ajustes porque cambia.
- **Descuentos**: falta injustificada o licencia sin goce = un día de remuneración; tardanza = minutos al valor
  minuto del día. Las justificaciones (vacaciones, descanso médico…) no se descuentan.
- **Alcance**: es un cálculo referencial para preparar la planilla. No calcula renta de 5.ª categoría, CTS,
  gratificaciones ni vacaciones, ni genera la PLAME; las boletas se rotulan como referenciales.
- **Confidencialidad**: sueldos y boletas solo los ven los roles Administrador y Recursos humanos; cada bono,
  descuento, exportación y boleta queda en la bitácora.

## Datos biométricos — Ley N.° 29733 y su reglamento (D.S. N.° 016-2024-JUS)

Las huellas son **datos sensibles**. Medidas técnicas incluidas:

- **Minimización**: nunca se guarda la imagen del dedo, solo la plantilla matemática que genera el SDK (no
  permite reconstruir la imagen). La imagen se muestra en pantalla durante el registro y se descarta.
- **Cifrado en reposo**: plantillas con AES-256-GCM. La clave sale (HKDF) de una clave maestra de 256 bits
  protegida con DPAPI de Windows en el ámbito del equipo: si alguien copia la base de datos a otra PC, no puede
  leer las huellas. Cada plantilla va atada a su trabajador (dato asociado del cifrado): no se pueden
  intercambiar entre personas.
- **Sin red**: el programa no envía nada por internet. Los datos viven en `%LOCALAPPDATA%\HuellaControl`.
- **Transferencias controladas**: la migración se hace con un archivo `.hcbak` cifrado con contraseña
  (scrypt + AES-256-GCM); sin la contraseña no se puede abrir, y si se altera un byte, no abre.
- **Control de acceso y trazabilidad**: cuentas con roles, bitácora de quién hizo qué.

Medidas organizativas que corresponden a la empresa (el software no las puede hacer por ella): informar al
personal y obtener su consentimiento para el tratamiento de su huella, inscribir el banco de datos ante la
Autoridad Nacional de Protección de Datos Personales cuando corresponda, definir quién administra el sistema y
custodiar las contraseñas de los respaldos.

## Seguridad de la aplicación (criterios de OWASP ASVS nivel 1 aplicables a escritorio)

- Contraseñas con **scrypt** (N=2¹⁴, r=8, p=1) y sal aleatoria; comparación en tiempo constante; política mínima
  (8 caracteres, letras y números, no contener el usuario, no ser común).
- **Bloqueo** de la cuenta tras N intentos fallidos durante M minutos (configurable); mensajes que no revelan si
  el usuario existe; intentos fallidos registrados en la bitácora.
- **Roles** (Administrador, Recursos humanos, Consulta) con mínimo privilegio; siempre queda al menos un
  administrador activo.
- **Cierre de sesión por inactividad** (vuelve al modo marcación).
- El modo marcación no expone datos de administración; **cerrar el programa** desde él pide una cuenta de
  administrador.
- **PIN** alternativo con hash scrypt y bloqueo tras 3 intentos fallidos por documento.
- Consultas SQL siempre parametrizadas; validación de DNI, RUC, correo y horas en la interfaz.
- Una sola instancia por equipo (mutex con nombre), para que dos copias no compitan por el lector ni la base.

## Fiabilidad de los datos

- SQLite en modo **WAL** con `synchronous=FULL`: una marca confirmada no se pierde con un corte de luz.
- Claves foráneas activas; escrituras atómicas de archivos (temporal + reemplazo).
- Copia local diaria (se guardan 14) y respaldo externo cifrado diario (se guardan 30).
- Restaurar un respaldo guarda antes una copia de los datos actuales.

## Calidad del producto (modelo ISO/IEC 25010)

| Característica | En HuellaControl |
|---|---|
| Adecuación funcional | Horarios por día, turnos nocturnos, refrigerio, tolerancia, tardanzas, horas extra, justificaciones, feriados, 7 reportes en Excel/PDF/CSV. |
| Fiabilidad | Reconexión automática del lector; WAL; respaldos; verificación de integridad. |
| Seguridad | Ver arriba. |
| Mantenibilidad | Motor sin interfaz (`src/nucleo`) separado de la interfaz (`src/interfaz`); lectores intercambiables; base de datos versionada con migraciones; 60 pruebas automáticas (`pytest`). |
| Usabilidad | Modo marcación legible de lejos, confirmación clara de cada marca, atajos F1–F4, teclado numérico táctil para el PIN, interfaz en español; botones con texto blanco y contraste WCAG AA (≥ 4,5:1) con cualquier color de marca. |
| Portabilidad | Migración entre equipos con un archivo; instalador sin permisos de administrador. |
| Compatibilidad | Interfaz común de lectores para agregar otras marcas (docs/LECTORES.md). |
