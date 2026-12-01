"""Personal: lista, ficha del trabajador, PIN, huellas e importación desde Excel/CSV."""

import re
from datetime import date, timedelta

import flet as ft

from nucleo import config, importar
from nucleo.asistencia import Programacion, programado
from nucleo.basedatos import DatoDuplicado
from nucleo.utils import abrir_con_sistema, fecha_desde, para_buscar, plural

from . import estilo
from .estilo import (Marca, Tabla, accion, actualizar, boton, campo, celda_persona, celda_texto, con_evento,
                     desplegable, secundario, tarea)
from .medios import preparar_foto


class Personal:
    def __init__(self, app):
        self.app = app
        self.db = app.db
        self.empleados = []
        self.subtitulo = secundario("", 13)
        self.buscar = campo(None, pista="Buscar por nombre, documento o código", icono=ft.Icons.SEARCH,
                            expand=True, on_change=con_evento(lambda e: self.pintar()))
        self.area = desplegable(None, [], "", ancho=210, on_change=con_evento(lambda e: self.pintar()))
        self.estado = ft.SegmentedButton(
            segments=[ft.Segment(value=v, label=ft.Text(t, size=12.5)) for v, t in
                      (("activos", "Activos"), ("sin_huella", "Sin huella"), ("inactivos", "Inactivos"),
                       ("todos", "Todos"))],
            selected=["activos"], show_selected_icon=False, on_change=con_evento(lambda e: self.pintar()),
            style=ft.ButtonStyle(shape=ft.RoundedRectangleBorder(radius=8)))
        self.tabla = Tabla([("Trabajador", None), ("Código", 80), ("Área", 150), ("Cargo", 150), ("Horario", 150),
                            ("Huellas", 90, "centro"), ("Estado", 90, "centro"), ("", 44, "centro")],
                           al_tocar=self.editar, alto_fila=58,
                           vacio=estilo.estado_vacio(ft.Icons.GROUPS_OUTLINED, "Sin trabajadores",
                                                     "Agrega a tu personal uno por uno o impórtalo desde Excel.",
                                                     [boton("Nuevo trabajador", ft.Icons.PERSON_ADD_ALT,
                                                            accion(self.editar, None), "primario")]))
        importar_menu = ft.PopupMenuButton(
            content=ft.Container(ft.Row([ft.Icon(ft.Icons.UPLOAD_FILE_OUTLINED, size=18),
                                         ft.Text("Importar", size=13.5)], spacing=8, tight=True),
                                 padding=ft.Padding.symmetric(horizontal=14, vertical=9), border_radius=8,
                                 border=ft.Border.all(1, ft.Colors.OUTLINE)),
            items=[ft.PopupMenuItem(content="Importar desde Excel o CSV…", icon=ft.Icons.UPLOAD_FILE_OUTLINED,
                                    on_click=tarea(self._importar)),
                   ft.PopupMenuItem(content="Descargar plantilla de Excel", icon=ft.Icons.DOWNLOAD_OUTLINED,
                                    on_click=tarea(self._plantilla))])
        self.control = ft.Container(ft.Column([
            estilo.encabezado("Personal", self.subtitulo, [
                importar_menu, boton("Nuevo trabajador", ft.Icons.PERSON_ADD_ALT, accion(self.editar, None),
                                     "primario")]),
            ft.Row([self.buscar, self.area, self.estado], spacing=10),
            self.tabla.control,
        ], spacing=16, expand=True), padding=ft.Padding.symmetric(horizontal=28, vertical=24), expand=True)

    def al_mostrar(self):
        self.refrescar()

    def refrescar(self):
        self.empleados = self.db.empleados()
        hoy_ = self.app.hoy()
        programa = Programacion(self.db, hoy_, hoy_)
        self.turno_hoy = {e["id"]: programa.horario(e, hoy_) for e in self.empleados}
        areas = self.db.areas()
        self.area.options = [ft.DropdownOption(key="", text="Todas las áreas")] + [
            ft.DropdownOption(key=str(a["id"]), text=a["nombre"]) for a in areas]
        if self.area.value not in {o.key for o in self.area.options}:
            self.area.value = ""
        activos = sum(1 for e in self.empleados if e["activo"])
        sin_huella = sum(1 for e in self.empleados if e["activo"] and not e["huellas"])
        self.subtitulo.value = (f"{plural(activos, 'trabajador activo', 'trabajadores activos')}"
                                + (f" · {sin_huella} sin huella" if sin_huella else ""))
        actualizar(self.area, self.subtitulo)
        self.pintar()

    def pintar(self):
        texto_ = para_buscar(self.buscar.value or "")
        area = self.area.value or ""
        filtro = (self.estado.selected or ["activos"])[0]
        filas = []
        for e in self.empleados:
            if filtro == "activos" and not e["activo"] or filtro == "inactivos" and e["activo"]:
                continue
            if filtro == "sin_huella" and (e["huellas"] or not e["activo"]):
                continue
            if area and str(e["area_id"]) != area:
                continue
            if texto_ and texto_ not in para_buscar(f"{e['nombres']} {e['apellidos']} {e['num_doc']} {e['codigo']}"):
                continue
            huellas = estilo.insignia(str(e["huellas"]), estilo.VERDE if e["huellas"] else estilo.ROJO,
                                      ft.Icons.FINGERPRINT)
            estado = estilo.insignia("Activo" if e["activo"] else "Inactivo", estilo.VERDE if e["activo"] else estilo.GRIS)
            menu = ft.PopupMenuButton(icon=ft.Icons.MORE_VERT, icon_size=18, tooltip="Acciones", items=[
                ft.PopupMenuItem(content="Editar ficha", icon=ft.Icons.EDIT_OUTLINED, on_click=accion(self.editar, e)),
                ft.PopupMenuItem(content="Huellas digitales", icon=ft.Icons.FINGERPRINT,
                                 on_click=accion(self.huellas, e)),
                ft.PopupMenuItem(content="Asignar PIN", icon=ft.Icons.DIALPAD, on_click=accion(self._pin, e)),
                ft.PopupMenuItem(content="Desactivar" if e["activo"] else "Activar",
                                 icon=ft.Icons.PERSON_OFF_OUTLINED if e["activo"] else ft.Icons.PERSON_OUTLINE,
                                 on_click=accion(self._alternar, e)),
                ft.PopupMenuItem(content="Eliminar", icon=ft.Icons.DELETE_OUTLINE, on_click=accion(self._eliminar, e)),
            ])
            filas.append((e, [
                celda_persona(e["nombres"], e["apellidos"],
                              f"{config.TIPOS_DOCUMENTO.get(e['tipo_doc'], e['tipo_doc'])} {e['num_doc']}",
                              self.db.foto(e["id"]) if e["tiene_foto"] else None),
                celda_texto(e["codigo"], secundario_=True), celda_texto(e["area"]), celda_texto(e["cargo"]),
                self._celda_horario(e),
                huellas, estado, menu]))
        self.tabla.filas(filas)

    def _celda_horario(self, e):
        """El turno que le toca hoy (puede venir de la programación de turnos) y, si difiere, el de base."""
        hoy_ = self.turno_hoy.get(e["id"])
        if not hoy_:
            return celda_texto("Sin horario", color=estilo.AMBAR)
        color = hoy_.get("color") or Marca.primario
        texto_ = ft.Row([estilo.punto(color, 8), celda_texto(hoy_["nombre"])], spacing=6, tight=True)
        if e["horario_id"] and hoy_["id"] != e["horario_id"]:
            return ft.Column([texto_, secundario(f"Base: {e['horario']}", 11, max_lines=1)], spacing=0, tight=True)
        return texto_

    # ── Ficha ──

    def editar(self, empleado):
        FichaEmpleado(self.app, empleado, self.refrescar).abrir()

    def huellas(self, empleado):
        from .enrolar import DialogoHuellas
        DialogoHuellas(self.app, empleado, self.refrescar).abrir()

    def _pin(self, empleado):
        app = self.app
        pin = campo("PIN de 4 a 6 dígitos", contrasena=True, max_length=6, counter="", autofocus=True,
                    input_filter=ft.NumbersOnlyInputFilter())

        async def guardar(_=None):
            valor = pin.value or ""
            if valor and not re.fullmatch(r"\d{4,6}", valor):
                pin.error = "Debe tener de 4 a 6 dígitos"
                actualizar(pin)
                return
            if valor and len(set(valor)) == 1 or valor in ("1234", "12345", "123456", "4321"):
                pin.error = "Es demasiado fácil de adivinar"
                actualizar(pin)
                return
            self.db.fijar_pin(empleado["id"], valor or None)
            app.evento("empleado.pin", f"{empleado['codigo']}: {'asignado' if valor else 'quitado'}")
            app.cerrar_dialogo()
            app.aviso("PIN guardado" if valor else "PIN quitado", tipo="ok")
            self.refrescar()

        app.dialogo(f"PIN de {empleado['nombres']}", ft.Column([
            secundario("Permite marcar con el número de documento y este PIN cuando la huella no se puede leer "
                       "(dedos gastados o lastimados). Queda registrado como marcación con PIN. Déjalo vacío para "
                       "quitarlo.", 12.5), pin], tight=True, spacing=12), [
            boton("Cancelar", on_click=accion(app.cerrar_dialogo), tipo="fantasma"),
            boton("Guardar", ft.Icons.CHECK, guardar, "primario")], ancho=420, icono=ft.Icons.DIALPAD)

    def _alternar(self, empleado):
        activo = not empleado["activo"]

        def aplicar():
            self.db.cambiar_estado(empleado["id"], activo)
            self.app.evento("empleado.activar" if activo else "empleado.desactivar", empleado["codigo"])
            self.app.servicio.recargar_plantillas()
            self.refrescar()
            self.app.aviso("Trabajador activado" if activo else "Trabajador desactivado", tipo="ok")
        if activo:
            aplicar()
        else:
            self.app.confirmar("¿Desactivar al trabajador?",
                               f"{empleado['nombres']} {empleado['apellidos']} ya no podrá marcar. Su historial de "
                               "asistencia se conserva y puedes volver a activarlo cuando quieras.", "Desactivar",
                               aplicar, icono=ft.Icons.PERSON_OFF_OUTLINED)

    def _eliminar(self, empleado):
        if self.db.tiene_marcaciones(empleado["id"]):
            self.app.dialogo("No se puede eliminar", ft.Text(
                "Este trabajador tiene marcaciones. La ley exige conservar el registro de asistencia durante 5 años, "
                "así que solo puede desactivarse.", size=13.5), [
                boton("Entendido", on_click=accion(self.app.cerrar_dialogo), tipo="primario")],
                icono=ft.Icons.INFO_OUTLINE)
            return

        def borrar():
            self.db.borrar_empleado(empleado["id"])
            self.app.evento("empleado.borrar", f"{empleado['codigo']} {empleado['apellidos']}")
            self.app.servicio.recargar_plantillas()
            self.refrescar()
            self.app.aviso("Trabajador eliminado", tipo="ok")
        self.app.confirmar("¿Eliminar al trabajador?", f"Se borran la ficha y las huellas de {empleado['nombres']} "
                           f"{empleado['apellidos']}. No tiene marcaciones.", "Eliminar", borrar,
                           icono=ft.Icons.DELETE_OUTLINE)

    # ── Importar ──

    async def _plantilla(self):
        ruta = await self.app.guardar_como("Guardar plantilla", "plantilla_personal.xlsx", ["xlsx"])
        if ruta:
            importar.plantilla(ruta)
            self.app.aviso("Plantilla guardada", tipo="ok", accion_texto="Abrir",
                           al_accion=lambda: abrir_con_sistema(ruta))

    async def _importar(self):
        ruta = await self.app.elegir_archivo("Importar personal", ["xlsx", "csv"])
        if not ruta:
            return
        try:
            filas = importar.leer(ruta)
            creados, actualizados, errores = importar.importar(self.db, filas)
        except Exception as e:
            self.app.aviso(f"No se pudo importar: {e}", tipo="error", duracion=7000)
            return
        self.app.evento("empleado.importar", f"{creados} nuevos, {actualizados} actualizados, {len(errores)} errores")
        self.refrescar()
        detalle = [ft.Text(f"{creados} trabajadores nuevos y {actualizados} actualizados.", size=13.5)]
        if errores:
            detalle.append(estilo.etiqueta(f"{len(errores)} filas con observaciones"))
            detalle.append(ft.Container(ft.Column([secundario(f"Fila {n}: {m}", 12.5) for n, m in errores[:100]],
                                                  spacing=4, scroll=ft.ScrollMode.AUTO), height=200))
        self.app.dialogo("Importación terminada", ft.Column(detalle, tight=True, spacing=10), [
            boton("Cerrar", on_click=accion(self.app.cerrar_dialogo), tipo="primario")],
            icono=ft.Icons.TASK_ALT, color_icono=estilo.VERDE, ancho=520)


def dialogo_nueva_area(app, al_crear):
    """Pide el nombre de un área, la crea (o reutiliza si ya existe) y llama a `al_crear(area_id)`."""
    nombre = campo("Nombre del área *", autofocus=True, max_length=60,
                   hint_text="Ej.: Administración, Producción, Logística")

    async def guardar(_=None):
        valor = " ".join((nombre.value or "").split())
        if len(valor) < 2:
            nombre.error = "Escribe el nombre del área"
            actualizar(nombre)
            return
        existia = any(a["nombre"].lower() == valor.lower() for a in app.db.areas())
        area_id = app.db.area_id(valor)
        if not existia:
            app.evento("area.crear", valor)
        app.cerrar_dialogo()
        al_crear(area_id)

    nombre.on_submit = tarea(guardar)
    app.dialogo("Nueva área", ft.Column([nombre], tight=True), [
        boton("Cancelar", on_click=accion(app.cerrar_dialogo), tipo="fantasma"),
        boton("Agregar", ft.Icons.ADD, guardar, "primario")], ancho=380, icono=ft.Icons.CORPORATE_FARE)


class FichaEmpleado:
    """Expediente del trabajador en tres pestañas: datos personales, laboral y remuneración."""

    PESTANAS = [("personal", "Datos personales", ft.Icons.PERSON_OUTLINE),
                ("laboral", "Laboral", ft.Icons.WORK_OUTLINE),
                ("pago", "Remuneración", ft.Icons.PAYMENTS_OUTLINED)]

    def __init__(self, app, empleado, al_guardar):
        self.app = app
        self.db = app.db
        self.empleado = empleado
        self.al_guardar = al_guardar
        e = empleado or {}
        self.foto = self.db.foto(e["id"]) if e.get("tiene_foto") else None
        self.foto_cambiada = False
        fecha = lambda clave: fecha_desde(e.get(clave)) if e.get(clave) else None  # noqa: E731
        pagina = lambda: app.page  # noqa: E731

        # Datos personales
        self.codigo = campo("Código *", e.get("codigo") or self.db.siguiente_codigo(), ancho=120, max_length=20)
        self.tipo_doc = desplegable("Tipo de documento", list(config.TIPOS_DOCUMENTO.items()),
                                    e.get("tipo_doc") or "DNI", ancho=200)
        self.num_doc = campo("N.° de documento *", e.get("num_doc") or "", expand=True, max_length=15,
                             input_filter=ft.InputFilter(regex_string=r"^[0-9A-Za-z]*$"))
        self.nombres = campo("Nombres *", e.get("nombres") or "", expand=True, max_length=60,
                             capitalization=ft.TextCapitalization.WORDS)
        self.apellidos = campo("Apellidos *", e.get("apellidos") or "", expand=True, max_length=60,
                               capitalization=ft.TextCapitalization.WORDS)
        self.nacimiento = estilo.SelectorFecha(pagina, fecha("fecha_nacimiento"), etiqueta_="Fecha de nacimiento",
                                               ancho=190, opcional=True)
        self.telefono = campo("Teléfono", e.get("telefono") or "", expand=True, max_length=20,
                              input_filter=ft.InputFilter(regex_string=r"^[0-9+ -]*$"))
        self.correo = campo("Correo", e.get("correo") or "", expand=True, max_length=80)
        self.direccion = campo("Dirección", e.get("direccion") or "", expand=True, max_length=150)
        self.contacto = campo("Contacto de emergencia", e.get("contacto_emergencia") or "", expand=True,
                              max_length=80, hint_text="Nombre y parentesco")
        self.telefono_emergencia = campo("Teléfono de emergencia", e.get("telefono_emergencia") or "", ancho=220,
                                         max_length=20, input_filter=ft.InputFilter(regex_string=r"^[0-9+ -]*$"))

        # Laboral
        self.area = desplegable("Área", [], str(e["area_id"]) if e.get("area_id") else "", expand=True)
        self.boton_area = estilo.boton_icono(ft.Icons.ADD_CIRCLE_OUTLINE, "Agregar un área nueva",
                                             accion(self._nueva_area), 22, Marca.acento_claro)
        self._opciones_area()
        self.cargo = campo("Cargo", e.get("cargo") or "", expand=True, max_length=60)
        horarios = [(h["id"], h["nombre"]) for h in self.db.horarios()]
        self._horario_inicial = e.get("horario_id")
        self.horario = desplegable("Horario de base", [("", "Sin horario")] + horarios,
                                   e.get("horario_id") if e else (horarios[0][0] if horarios else ""), expand=True,
                                   on_change=lambda _: self._calcular())
        self.ingreso = estilo.SelectorFecha(pagina, fecha("fecha_ingreso") or app.hoy(),
                                            etiqueta_="Fecha de ingreso", ancho=190)
        self.tipo_contrato = desplegable("Tipo de contrato", [("", "Sin especificar")] +
                                         list(config.TIPOS_CONTRATO.items()), e.get("tipo_contrato") or "",
                                         expand=True)
        self.fin_contrato = estilo.SelectorFecha(pagina, fecha("fin_contrato"), etiqueta_="Fin de contrato",
                                                 ancho=190, opcional=True)

        # Remuneración
        moneda = app.ajustes.get("moneda") or "S/"
        self.tipo_pago = desplegable("Tipo de pago", list(config.TIPOS_PAGO.items()), e.get("tipo_pago") or "mensual",
                                     ancho=200, on_change=lambda _: self._calcular())
        monto = e.get("remuneracion") or 0
        self.remuneracion = campo(f"Monto ({moneda})", f"{monto:.2f}" if monto else "", ancho=200, max_length=12,
                                  input_filter=ft.InputFilter(regex_string=r"^[0-9]*[.,]?[0-9]{0,2}$"),
                                  on_change=con_evento(lambda _: self._calcular()), prefix=f"{moneda} ")
        self.asignacion = ft.Switch(label="Asignación familiar (10 % de la RMV)",
                                    value=bool(e.get("asignacion_familiar")))
        self.pension = desplegable("Sistema de pensiones", list(config.PENSIONES.items()), e.get("pension") or "",
                                   ancho=220)
        self.calculo = secundario("", 12.5)

        self.error = ft.Text("", color=estilo.ROJO, size=12.5, visible=False)
        self.foto_caja = ft.Container()
        self.pestana = "personal"
        self.selector = ft.SegmentedButton(
            segments=[ft.Segment(value=k, label=ft.Text(t, size=12.5), icon=ft.Icon(i, size=16))
                      for k, t, i in self.PESTANAS],
            selected=[self.pestana], show_selected_icon=False, on_change=con_evento(self._cambiar_pestana),
            style=ft.ButtonStyle(shape=ft.RoundedRectangleBorder(radius=8)))
        self.cuerpo = ft.Container(height=330)
        self._pintar_foto()
        self._calcular()

    # ── Pestañas ──

    def _paneles(self):
        nuevo = self.empleado is None
        nota_horario = ("Si cambias el horario, los días anteriores conservan el que tenían. Para turnos por fechas "
                        "o rotaciones usa Horarios › Programación de turnos.")
        return {
            "personal": ft.Column([
                ft.Row([self.codigo, self.tipo_doc, self.num_doc], spacing=10),
                ft.Row([self.nombres, self.apellidos], spacing=10),
                ft.Row([self.nacimiento.control, self.telefono, self.correo], spacing=10),
                ft.Row([self.direccion]),
                ft.Row([self.contacto, self.telefono_emergencia], spacing=10),
            ], spacing=14),
            "laboral": ft.Column([
                ft.Row([ft.Row([self.area, self.boton_area], spacing=2, expand=True), self.cargo], spacing=10,
                       vertical_alignment=ft.CrossAxisAlignment.START),
                ft.Row([self.horario, self.ingreso.control], spacing=10),
                ft.Row([self.tipo_contrato, self.fin_contrato.control], spacing=10),
                secundario("La fecha de fin de contrato genera un aviso en el panel 30 días antes." +
                           ("" if nuevo else " " + nota_horario), 12),
            ], spacing=14),
            "pago": ft.Column([
                ft.Row([self.tipo_pago, self.remuneracion, self.pension], spacing=10),
                self.asignacion,
                ft.Container(self.calculo, padding=12, border_radius=10,
                             bgcolor=estilo.suave(Marca.primario, 0.08)),
                secundario("Con estos datos se calcula la pre-planilla (Remuneraciones): descuentos por faltas y "
                           "tardanzas, horas extra y aportes. Es un cálculo referencial.", 12),
            ], spacing=14),
        }

    def _cambiar_pestana(self, e):
        self.pestana = e.control.selected[0]
        self._mostrar_pestana()

    def _mostrar_pestana(self):
        self.selector.selected = [self.pestana]
        self.cuerpo.content = self._paneles()[self.pestana]
        actualizar(self.selector, self.cuerpo)

    # ── Área ──

    def _opciones_area(self):
        areas = self.db.areas()
        self.area.options = [ft.DropdownOption(key="", text="Sin área")] + [
            ft.DropdownOption(key=str(a["id"]), text=a["nombre"]) for a in areas]
        self.area.helper_text = None if areas else "Aún no hay áreas: crea la primera con el botón +"

    def _nueva_area(self):
        dialogo_nueva_area(self.app, self._area_creada)

    def _area_creada(self, area_id):
        self._opciones_area()
        self.area.value = str(area_id)
        actualizar(self.area)

    # ── Remuneración ──

    def _monto(self):
        try:
            return round(float((self.remuneracion.value or "0").replace(",", ".")), 2)
        except ValueError:
            return None

    def _calcular(self):
        """Muestra el valor día y hora que se usará en los descuentos y horas extra."""
        moneda = self.app.ajustes.get("moneda") or "S/"
        monto = self._monto() or 0
        horario = self.db.horario(int(self.horario.value)) if self.horario.value else None
        jornadas = [p.minutos_jornada() for p in (programado(horario, date(2000, 1, 3) + timedelta(days=d))
                                                  for d in range(7)) if p and p.minutos_jornada()]
        jornada = (sum(jornadas) / len(jornadas)) if jornadas else 480
        if not monto:
            self.calculo.value = "Sin remuneración: no aparecerá con montos en la pre-planilla."
        elif self.tipo_pago.value == "hora":
            self.calculo.value = (f"Se paga {moneda} {monto:,.2f} por hora trabajada. Las horas extra suman el recargo "
                                  "de 25 % y 35 %.")
        else:
            mensual = monto * 30 if self.tipo_pago.value == "diario" else monto
            dia = mensual / 30
            hora = dia / (jornada / 60)
            self.calculo.value = (f"Equivale a {moneda} {mensual:,.2f} al mes · valor día {moneda} {dia:,.2f} · valor "
                                  f"hora {moneda} {hora:,.2f} (jornada de {jornada / 60:g} h)")
        actualizar(self.calculo)

    # ── Foto ──

    def _pintar_foto(self):
        e = self.empleado or {}
        self.foto_caja.content = estilo.avatar(self.nombres.value or e.get("nombres") or "?",
                                               self.apellidos.value or e.get("apellidos") or "", self.foto, 110)
        actualizar(self.foto_caja)

    async def _elegir_foto(self):
        ruta = await self.app.elegir_archivo("Foto del trabajador", ["jpg", "jpeg", "png", "webp", "bmp"])
        if not ruta:
            return
        try:
            self.foto = preparar_foto(ruta)
            self.foto_cambiada = True
        except Exception as e:
            self.app.aviso(f"No se pudo leer la imagen: {e}", tipo="error")
            return
        self._pintar_foto()

    def _quitar_foto(self):
        self.foto, self.foto_cambiada = None, True
        self._pintar_foto()

    # ── Abrir y guardar ──

    def abrir(self):
        app = self.app
        nuevo = self.empleado is None
        columna_foto = ft.Column([
            self.foto_caja,
            boton("Foto…", ft.Icons.ADD_A_PHOTO_OUTLINED, tarea(self._elegir_foto), tipo="fantasma", alto=32),
            boton("Quitar", on_click=accion(self._quitar_foto), tipo="fantasma", alto=30),
        ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=6, width=130, tight=True)
        formulario = ft.Column([self.selector, self.cuerpo, self.error], spacing=14, expand=True, tight=True)
        acciones = [boton("Cancelar", on_click=accion(app.cerrar_dialogo), tipo="fantasma")]
        if not nuevo:
            acciones.insert(0, boton("Huellas digitales", ft.Icons.FINGERPRINT, accion(self._a_huellas), "tonal"))
        acciones.append(boton("Guardar y registrar huellas" if nuevo else "Guardar", ft.Icons.CHECK,
                              tarea(self._guardar), "primario"))
        self._mostrar_pestana()
        app.dialogo("Nuevo trabajador" if nuevo else "Ficha del trabajador",
                    ft.Row([columna_foto, formulario], spacing=20, vertical_alignment=ft.CrossAxisAlignment.START),
                    acciones, ancho=860, icono=ft.Icons.BADGE_OUTLINED)

    def _validar(self):
        """Marca en rojo cada campo con problemas y va a su pestaña. Devuelve el mensaje o None."""
        codigo, doc = (self.codigo.value or "").strip(), (self.num_doc.value or "").strip().upper()
        tipo = self.tipo_doc.value or "DNI"
        correo = (self.correo.value or "").strip()
        monto = self._monto()
        revisiones = [
            ("personal", self.codigo, "Obligatorio" if not codigo else None),
            ("personal", self.num_doc, "Obligatorio" if not doc else
             "El DNI tiene 8 dígitos" if tipo == "DNI" and not re.fullmatch(r"\d{8}", doc) else
             "De 8 a 12 caracteres" if tipo == "CE" and not re.fullmatch(r"[0-9A-Z]{8,12}", doc) else None),
            ("personal", self.nombres, "Obligatorio" if len((self.nombres.value or "").strip()) < 2 else None),
            ("personal", self.apellidos, "Obligatorio" if len((self.apellidos.value or "").strip()) < 2 else None),
            ("personal", self.correo, "Correo no válido" if correo and not re.fullmatch(
                r"[^@\s]+@[^@\s]+\.[^@\s]+", correo) else None),
            ("laboral", self.fin_contrato.campo,
             "Antes del ingreso" if self.fin_contrato.valor and self.fin_contrato.valor < self.ingreso.valor else None),
            ("pago", self.remuneracion, "Monto no válido" if monto is None else None),
        ]
        for _, control, mensaje in revisiones:
            control.error = mensaje
        actualizar(*(c for _, c, _ in revisiones))
        errores = [(p, m) for p, _, m in revisiones if m]
        if not errores:
            return None
        if self.pestana not in {p for p, _ in errores}:
            self.pestana = errores[0][0]
            self._mostrar_pestana()
        return ("Completa los campos marcados con *" if any(m == "Obligatorio" for _, m in errores) else
                "Revisa los campos marcados en rojo")

    async def _guardar(self):
        problema = self._validar()
        self.error.value, self.error.visible = problema or "", bool(problema)
        actualizar(self.error)
        if problema:
            return
        nuevo = self.empleado is None
        horario_nuevo = int(self.horario.value) if self.horario.value else None
        datos = {
            "codigo": self.codigo.value.strip(), "tipo_doc": self.tipo_doc.value or "DNI",
            "num_doc": self.num_doc.value.strip().upper(), "nombres": " ".join(self.nombres.value.split()),
            "apellidos": " ".join(self.apellidos.value.split()), "cargo": (self.cargo.value or "").strip(),
            "area_id": int(self.area.value) if self.area.value else None, "horario_id": horario_nuevo,
            "telefono": (self.telefono.value or "").strip(), "correo": (self.correo.value or "").strip(),
            "fecha_ingreso": str(self.ingreso.valor),
            "fecha_nacimiento": str(self.nacimiento.valor) if self.nacimiento.valor else None,
            "direccion": (self.direccion.value or "").strip(),
            "contacto_emergencia": (self.contacto.value or "").strip(),
            "telefono_emergencia": (self.telefono_emergencia.value or "").strip(),
            "tipo_contrato": self.tipo_contrato.value or "",
            "fin_contrato": str(self.fin_contrato.valor) if self.fin_contrato.valor else None,
            "tipo_pago": self.tipo_pago.value or "mensual", "remuneracion": self._monto() or 0,
            "asignacion_familiar": 1 if self.asignacion.value else 0, "pension": self.pension.value or "",
        }
        try:
            empleado_id = self.db.guardar_empleado(datos, None if nuevo else self.empleado["id"])
        except DatoDuplicado as e:
            self.error.value, self.error.visible = str(e), True
            actualizar(self.error)
            return
        hoy_ = self.app.hoy()
        if not nuevo and self._horario_inicial and horario_nuevo != self._horario_inicial \
                and self.ingreso.valor < hoy_:
            # Los días anteriores conservan el horario que tenían (no se recalcula el pasado).
            self.db.cambiar_horario_base(empleado_id, self._horario_inicial, str(self.ingreso.valor),
                                         hoy_ - timedelta(days=1), self.app.usuario["usuario"])
            self.app.evento("horario.cambio", f"{datos['codigo']}: desde hoy {self.horario.value or 'sin horario'}")
        if self.foto_cambiada:
            self.db.fijar_foto(empleado_id, self.foto)
        self.app.evento("empleado.crear" if nuevo else "empleado.editar", f"{datos['codigo']} {datos['apellidos']}, "
                                                                            f"{datos['nombres']}")
        self.app.cerrar_dialogo()
        self.al_guardar()
        if nuevo:
            from .enrolar import DialogoHuellas
            DialogoHuellas(self.app, self.db.empleado(empleado_id), self.al_guardar).abrir()
        else:
            self.app.aviso("Cambios guardados", tipo="ok")

    def _a_huellas(self):
        from .enrolar import DialogoHuellas
        self.app.cerrar_dialogo()
        DialogoHuellas(self.app, self.db.empleado(self.empleado["id"]), self.al_guardar).abrir()
