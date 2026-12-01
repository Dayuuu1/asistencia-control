"""Asistencia: el día de cada trabajador, correcciones con motivo, justificaciones y feriados.

Las correcciones nunca cambian una marca: se agrega una marca «manual» o se anula una existente, siempre con
motivo y usuario (quedan en el registro de marcaciones y en la bitácora).
"""

from datetime import timedelta

import flet as ft

from nucleo import config, feriados
from nucleo.asistencia import COLORES_TIPO, ESTADOS, calcular_periodo
from nucleo.utils import (DIAS_CORTOS, ahora, combinar, duracion, fecha_desde, fecha_larga, fecha_media, fh_desde,
                          hora_desde, para_buscar)

from . import estilo
from .estilo import (Marca, SelectorFecha, Tabla, accion, actualizar, boton, campo, campo_hora, celda_persona,
                     celda_texto, con_evento, desplegable, secundario)


def _hora(valor):
    return valor.strftime("%H:%M") if valor else "—"


class Asistencia:
    def __init__(self, app):
        self.app = app
        self.db = app.db
        self.resultados = []
        self.vista = "dia"
        self.fecha = SelectorFecha(lambda: app.page, app.hoy(), self._cambiar_fecha, ancho=160)
        self.subtitulo = secundario("", 13)
        self.buscar = campo(None, pista="Buscar trabajador", icono=ft.Icons.SEARCH, ancho=240,
                            on_change=con_evento(lambda e: self._pintar_dia()))
        self.area = desplegable(None, [], "", ancho=190, on_change=con_evento(lambda e: self._pintar_dia()))
        self.filtro = "todos"
        self.chips = ft.Row(spacing=6, wrap=True)
        self.tabla = Tabla([("Trabajador", None), ("Horario", 130, "centro"), ("Entrada", 70, "centro"),
                            ("Sal. ref.", 70, "centro"), ("Ret. ref.", 70, "centro"), ("Salida", 70, "centro"),
                            ("Trabajado", 90, "centro"), ("Tardanza", 80, "centro"), ("Estado", 120, "centro")],
                           al_tocar=self.detalle, alto_fila=54,
                           vacio=estilo.estado_vacio(ft.Icons.EVENT_BUSY_OUTLINED, "Sin registros",
                                                     "No hay trabajadores que coincidan con el filtro."))
        self.cuerpo = ft.Container(expand=True)
        self.selector_vista = ft.SegmentedButton(
            segments=[ft.Segment(value="dia", label=ft.Text("Del día", size=12.5),
                                 icon=ft.Icon(ft.Icons.TODAY_OUTLINED, size=16)),
                      ft.Segment(value="justificaciones", label=ft.Text("Justificaciones", size=12.5),
                                 icon=ft.Icon(ft.Icons.ASSIGNMENT_OUTLINED, size=16)),
                      ft.Segment(value="feriados", label=ft.Text("Feriados", size=12.5),
                                 icon=ft.Icon(ft.Icons.CELEBRATION_OUTLINED, size=16))],
            selected=["dia"], show_selected_icon=False, on_change=con_evento(self._cambiar_vista),
            style=ft.ButtonStyle(shape=ft.RoundedRectangleBorder(radius=8)))
        acciones = []
        if app.puede("editar"):
            acciones = [boton("Justificar", ft.Icons.ASSIGNMENT_OUTLINED, accion(self.justificar, None, None)),
                        boton("Marcación manual", ft.Icons.MORE_TIME, accion(self.marca_manual, None, None),
                              "primario")]
        self.vista_dia = ft.Column([
            ft.Row([estilo.boton_icono(ft.Icons.CHEVRON_LEFT, "Día anterior", accion(self._mover, -1)),
                    self.fecha.control,
                    estilo.boton_icono(ft.Icons.CHEVRON_RIGHT, "Día siguiente", accion(self._mover, 1)),
                    boton("Hoy", on_click=accion(self._hoy), tipo="fantasma"), ft.Container(expand=True),
                    self.area, self.buscar], spacing=6),
            self.chips, self.tabla.control], spacing=12, expand=True)
        self.control = ft.Container(ft.Column([
            estilo.encabezado("Asistencia", self.subtitulo, acciones),
            self.selector_vista, self.cuerpo,
        ], spacing=14, expand=True), padding=ft.Padding.symmetric(horizontal=28, vertical=24), expand=True)

    def al_mostrar(self):
        areas = self.db.areas()
        self.area.options = [ft.DropdownOption(key="", text="Todas las áreas")] + [
            ft.DropdownOption(key=str(a["id"]), text=a["nombre"]) for a in areas]
        if self.area.value is None:
            self.area.value = ""
        actualizar(self.area)
        self._mostrar_vista()

    def refrescar(self):
        if self.vista == "dia":
            self._cargar_dia()

    def _cambiar_vista(self, e):
        self.vista = e.control.selected[0]
        self._mostrar_vista()

    def _mostrar_vista(self):
        if self.vista == "dia":
            self.cuerpo.content = self.vista_dia
            self._cargar_dia()
        elif self.vista == "justificaciones":
            self.cuerpo.content = self._vista_justificaciones()
        else:
            self.cuerpo.content = self._vista_feriados()
        actualizar(self.cuerpo)

    # ── Del día ──

    def _cambiar_fecha(self, _):
        self._cargar_dia()

    def _mover(self, dias):
        self.fecha.fijar(self.fecha.valor + timedelta(days=dias))

    def _hoy(self):
        self.fecha.fijar(self.app.hoy())

    def _cargar_dia(self):
        dia = self.fecha.valor
        self.subtitulo.value = fecha_larga(dia).capitalize()
        feriado = self.db.feriados(dia, dia)
        if feriado:
            self.subtitulo.value += f" · Feriado: {feriado[0]['nombre']}"
        actualizar(self.subtitulo)
        if dia > self.app.hoy():
            self.resultados = []
        else:
            self.resultados = calcular_periodo(self.db, dia, dia)
        self._pintar_dia()

    def _pintar_dia(self):
        cuenta = {}
        for r in self.resultados:
            cuenta[r.estado] = cuenta.get(r.estado, 0) + 1
        chips = [("todos", "Todos", len(self.resultados), Marca.primario)]
        for clave in ("puntual", "tardanza", "en_jornada", "en_refrigerio", "pendiente", "falta", "incompleto",
                      "justificado", "feriado", "descanso", "sin_horario"):
            if cuenta.get(clave):
                chips.append((clave, ESTADOS[clave][0], cuenta[clave], ESTADOS[clave][1]))
        self.chips.controls = [
            ft.Container(ft.Row([ft.Text(t, size=12.5, weight=ft.FontWeight.W_600 if c == self.filtro else None,
                                         color="#FFFFFF" if c == self.filtro else None),
                                 ft.Container(ft.Text(str(n), size=11, weight=ft.FontWeight.W_700,
                                                      color=color if c != self.filtro else "#FFFFFF"),
                                              padding=ft.Padding.symmetric(horizontal=6), border_radius=8,
                                              bgcolor=estilo.suave("#FFFFFF" if c == self.filtro else color, 0.2))],
                                spacing=6, tight=True),
                         padding=ft.Padding.symmetric(horizontal=12, vertical=6), border_radius=20,
                         bgcolor=estilo.fondo_blanco(color) if c == self.filtro else estilo.suave(color, 0.10),
                         on_click=accion(self._filtrar, c), ink=True)
            for c, t, n, color in chips]
        texto_ = para_buscar(self.buscar.value or "")
        area = self.area.value or ""
        filas = []
        for r in sorted(self.resultados, key=lambda r: (r.empleado["apellidos"], r.empleado["nombres"])):
            e = r.empleado
            if self.filtro != "todos" and r.estado != self.filtro:
                continue
            if area and str(e["area_id"]) != area:
                continue
            if texto_ and texto_ not in para_buscar(f"{e['nombres']} {e['apellidos']} {e['num_doc']} {e['codigo']}"):
                continue
            estado = estilo.insignia(r.etiqueta, r.color)
            if r.manuales:
                estado = ft.Row([estado, ft.Icon(ft.Icons.EDIT_NOTE, size=16, color=estilo.GRIS,
                                                 tooltip="Tiene marcaciones manuales")], spacing=2, tight=True)
            filas.append((r, [
                celda_persona(e["nombres"], e["apellidos"], f"{e['codigo']} · {e.get('area') or 'Sin área'}"),
                celda_texto(r.programado.texto(False) if r.programado else "—", 12, secundario_=True),
                celda_texto(_hora(r.entrada), peso=ft.FontWeight.W_600,
                            color=estilo.AMBAR if r.tardanza else None),
                celda_texto(_hora(r.salida_ref)), celda_texto(_hora(r.retorno_ref)),
                celda_texto(_hora(r.salida), peso=ft.FontWeight.W_600),
                celda_texto(duracion(r.trabajado)), celda_texto(duracion(r.tardanza),
                                                                color=estilo.AMBAR if r.tardanza else None),
                estado]))
        self.tabla.filas(filas)
        actualizar(self.chips)

    def _filtrar(self, clave):
        self.filtro = clave
        self._pintar_dia()

    def tecla(self, e):
        if self.vista == "dia" and e.alt and e.key in ("Arrow Left", "Arrow Right"):
            self._mover(-1 if e.key == "Arrow Left" else 1)

    # ── Detalle ──

    def detalle(self, r):
        app = self.app
        e = r.empleado
        todas = self.db.marcaciones(r.fecha, r.fecha, e["id"])
        filas = []
        for m in todas:
            anulada = m["anulada_motivo"] is not None
            momento = fh_desde(m["fecha_hora"])
            notas = []
            if m["metodo"] == "manual":
                notas.append(f"Manual · {m['usuario']}: {m['motivo']}")
            if anulada:
                notas.append(f"Anulada por {m['anulada_por']}: {m['anulada_motivo']}")
            acciones_m = []
            if app.puede("editar") and not anulada:
                acciones_m.append(estilo.boton_icono(ft.Icons.BLOCK, "Anular esta marcación",
                                                     accion(self._anular, m, r), 17, estilo.ROJO))
            filas.append(ft.Container(ft.Row([
                ft.Text(momento.strftime("%H:%M:%S"), size=14, weight=ft.FontWeight.W_700, width=78,
                        style=ft.TextStyle(decoration=ft.TextDecoration.LINE_THROUGH) if anulada else None),
                estilo.insignia(config.TIPOS_MARCA[m["tipo"]], _color_tipo(m["tipo"]) if not anulada else estilo.GRIS),
                ft.Column([secundario(f"{config.METODOS.get(m['metodo'], m['metodo'])} · {m['terminal'] or ''}"
                                      + (f" · {momento:%d/%m}" if momento.date() != r.fecha else ""), 12),
                           *[secundario(n, 11.5) for n in notas]], spacing=1, expand=True),
                *acciones_m], spacing=12), padding=ft.Padding.symmetric(vertical=8),
                border=ft.Border(bottom=ft.BorderSide(1, ft.Colors.OUTLINE_VARIANT)), opacity=0.6 if anulada else 1))
        resumen = ft.Row([
            estilo.insignia(r.etiqueta, r.color),
            secundario(f"Trabajado: {duracion(r.trabajado, '0 min')}", 12.5),
            secundario(f"Tardanza: {duracion(r.tardanza, '0 min')}", 12.5),
            secundario(f"Extra: {duracion(r.extra, '0 min')}", 12.5),
        ], spacing=14, wrap=True)
        contenido = ft.Column([
            ft.Row([estilo.avatar(e["nombres"], e["apellidos"], self.db.foto(e["id"]) if e.get("tiene_foto") else None,
                                  48),
                    ft.Column([ft.Text(f"{e['nombres']} {e['apellidos']}", size=16, weight=ft.FontWeight.W_700),
                               secundario(f"{fecha_larga(r.fecha).capitalize()} · "
                                          f"{r.programado.texto() if r.programado else 'Sin horario este día'}", 12.5)],
                              spacing=2, expand=True)], spacing=12),
            resumen,
            *[secundario(f"• {o}", 12.5) for o in ([r.detalle] if r.detalle else []) + r.observaciones],
            estilo.etiqueta("Marcaciones"),
            ft.Column(filas or [secundario("No marcó este día.", 13)], spacing=0, scroll=ft.ScrollMode.AUTO,
                      height=min(300, 60 * max(1, len(filas)) + 10)),
        ], spacing=12, tight=True)
        acciones = [boton("Cerrar", on_click=accion(app.cerrar_dialogo), tipo="fantasma")]
        if app.puede("editar"):
            acciones = [boton("Justificar", ft.Icons.ASSIGNMENT_OUTLINED,
                              accion(lambda: (app.cerrar_dialogo(), self.justificar(e, r.fecha)))),
                        boton("Agregar marcación", ft.Icons.MORE_TIME,
                              accion(lambda: (app.cerrar_dialogo(), self.marca_manual(e, r.fecha))), "tonal"),
                        *acciones]
        app.dialogo("Detalle de la jornada", contenido, acciones, ancho=640, icono=ft.Icons.EVENT_NOTE_OUTLINED)

    def _anular(self, marca, r):
        def aplicar(motivo):
            try:
                self.db.anular_marcacion(marca["id"], self.app.usuario["usuario"], motivo)
            except ValueError as e:
                self.app.aviso(str(e), tipo="error")
                return
            self.app.evento("marcacion.anular", f"N.° {marca['id']} ({marca['codigo']} {marca['fecha_hora']}): {motivo}")
            self.app.cerrar_dialogo()
            self._cargar_dia()
            self.app.aviso("Marcación anulada (sigue visible en el registro de auditoría)", tipo="ok")
            nuevo = next((x for x in self.resultados if x.empleado["id"] == r.empleado["id"]), None)
            if nuevo:
                self.detalle(nuevo)
        self.app.pedir_motivo("Anular marcación",
                              f"{config.TIPOS_MARCA[marca['tipo']]} de las {marca['fecha_hora'][11:16]}. La marca no se "
                              "borra: queda anulada con tu usuario y el motivo.", aplicar, "Anular")

    # ── Marcación manual ──

    def marca_manual(self, empleado, fecha):
        app = self.app
        fecha = fecha or self.fecha.valor
        empleados = self.db.empleados(activos=True)
        selector = ft.Dropdown(
            label="Trabajador *", value=str(empleado["id"]) if empleado else None, editable=True, enable_filter=True,
            options=[ft.DropdownOption(key=str(x["id"]), text=f"{x['apellidos']}, {x['nombres']} ({x['codigo']})")
                     for x in empleados], expand=True, dense=True, text_size=13.5, border_radius=8, menu_height=320)
        dia = SelectorFecha(lambda: app.page, fecha, etiqueta_="Jornada", ancho=170)
        tipo = desplegable("Tipo *", list(config.TIPOS_MARCA.items()), "entrada", ancho=230)
        hora = campo_hora("", ancho=110, label="Hora *")
        dia_siguiente = ft.Checkbox(label="Al día siguiente (turno nocturno)", value=False)
        motivo = campo("Motivo *", multiline=True, min_lines=2, max_lines=3, max_length=300,
                       hint_text="Ej.: El lector no reconoció su huella; se verificó su ingreso con el vigilante.")
        error = ft.Text("", color=estilo.ROJO, size=12.5, visible=False)

        async def guardar(_=None):
            try:
                valor_hora = hora_desde(hora.value)
            except ValueError:
                valor_hora = None
            problema = None
            if not selector.value:
                problema = "Elige al trabajador"
            elif not valor_hora:
                problema = "Escribe la hora (HH:MM)"
            elif len((motivo.value or "").strip()) < 5:
                problema = "Escribe el motivo de la corrección"
            momento = combinar(dia.valor, valor_hora, 1 if dia_siguiente.value else 0) if valor_hora else None
            if not problema and momento > ahora():
                problema = "No se pueden registrar marcas en el futuro"
            if problema:
                error.value, error.visible = problema, True
                actualizar(error)
                return
            res = app.registrador.marcar(int(selector.value), metodo="manual", tipo=tipo.value, momento=momento,
                                         usuario=app.usuario["usuario"], motivo=motivo.value.strip(),
                                         jornada=dia.valor)
            if not res.ok:
                error.value, error.visible = res.mensaje, True
                actualizar(error)
                return
            app.evento("marcacion.manual", f"{res.empleado['codigo']} {config.TIPOS_MARCA[res.tipo]} "
                                           f"{momento:%d/%m/%Y %H:%M}: {motivo.value.strip()}")
            app.cerrar_dialogo()
            self.fecha.fijar(dia.valor, avisar=False)
            self._cargar_dia()
            app.aviso("Marcación manual registrada", tipo="ok")

        app.dialogo("Marcación manual", ft.Column([
            secundario("Para corregir una marca olvidada o no leída. Queda identificada como manual, con tu usuario "
                       "y el motivo, en el registro y en los reportes.", 12.5),
            selector, ft.Row([dia.control, tipo, hora], spacing=10), dia_siguiente, motivo, error,
        ], tight=True, spacing=14), [
            boton("Cancelar", on_click=accion(app.cerrar_dialogo), tipo="fantasma"),
            boton("Registrar", ft.Icons.CHECK, guardar, "primario")], ancho=600, icono=ft.Icons.MORE_TIME)

    # ── Justificaciones ──

    def justificar(self, empleado, fecha):
        app = self.app
        fecha = fecha or self.fecha.valor
        empleados = self.db.empleados(activos=True)
        selector = ft.Dropdown(
            label="Trabajador *", value=str(empleado["id"]) if empleado else None, editable=True, enable_filter=True,
            options=[ft.DropdownOption(key=str(x["id"]), text=f"{x['apellidos']}, {x['nombres']} ({x['codigo']})")
                     for x in empleados], expand=True, dense=True, text_size=13.5, border_radius=8, menu_height=320)
        tipo = desplegable("Tipo *", list(config.JUSTIFICACIONES.items()), "permiso", ancho=230)
        desde = SelectorFecha(lambda: app.page, fecha, etiqueta_="Desde", ancho=170)
        hasta = SelectorFecha(lambda: app.page, fecha, etiqueta_="Hasta", ancho=170)
        detalle = campo("Detalle o documento de sustento", multiline=True, min_lines=2, max_lines=3, max_length=300)
        error = ft.Text("", color=estilo.ROJO, size=12.5, visible=False)

        async def guardar(_=None):
            problema = None
            if not selector.value:
                problema = "Elige al trabajador"
            elif hasta.valor < desde.valor:
                problema = "La fecha final es anterior a la inicial"
            elif (hasta.valor - desde.valor).days > 366:
                problema = "El rango no puede pasar de un año"
            if problema:
                error.value, error.visible = problema, True
                actualizar(error)
                return
            self.db.guardar_justificacion(int(selector.value), desde.valor, hasta.valor, tipo.value,
                                          (detalle.value or "").strip(), app.usuario["usuario"])
            app.evento("justificacion.crear", f"Trabajador {selector.value}: {config.JUSTIFICACIONES[tipo.value]} "
                                              f"{desde.valor} a {hasta.valor}")
            app.cerrar_dialogo()
            self._mostrar_vista()
            app.aviso("Justificación registrada", tipo="ok")

        app.dialogo("Justificar ausencia", ft.Column([
            secundario("Los días justificados no cuentan como falta (vacaciones, descanso médico, licencias…).", 12.5),
            selector, ft.Row([tipo, desde.control, hasta.control], spacing=10), detalle, error,
        ], tight=True, spacing=14), [
            boton("Cancelar", on_click=accion(app.cerrar_dialogo), tipo="fantasma"),
            boton("Guardar", ft.Icons.CHECK, guardar, "primario")], ancho=640, icono=ft.Icons.ASSIGNMENT_OUTLINED)

    def _vista_justificaciones(self):
        hoy_ = self.app.hoy()
        tabla = Tabla([("Trabajador", None), ("Tipo", 170), ("Desde", 100, "centro"), ("Hasta", 100, "centro"),
                       ("Días", 60, "centro"), ("Detalle", 220), ("Registró", 110), ("", 44, "centro")],
                      vacio=estilo.estado_vacio(ft.Icons.ASSIGNMENT_OUTLINED, "Sin justificaciones",
                                                "Registra vacaciones, descansos médicos o permisos para que esos días "
                                                "no cuenten como falta."))
        filas = []
        for j in self.db.justificaciones(hoy_ - timedelta(days=365), hoy_ + timedelta(days=365)):
            desde, hasta = fecha_desde(j["desde"]), fecha_desde(j["hasta"])
            borrar = estilo.boton_icono(ft.Icons.DELETE_OUTLINE, "Quitar", accion(self._borrar_justificacion, j), 17) \
                if self.app.puede("editar") else ft.Container()
            filas.append((j, [celda_persona(j["nombres"], j["apellidos"], j["codigo"], tam=30),
                              estilo.insignia(config.JUSTIFICACIONES.get(j["tipo"], j["tipo"]), estilo.VERDE),
                              celda_texto(fecha_media(desde), 12), celda_texto(fecha_media(hasta), 12),
                              celda_texto(str((hasta - desde).days + 1)), celda_texto(j["detalle"], 12,
                                                                                      secundario_=True),
                              celda_texto(j["usuario"], 12, secundario_=True), borrar]))
        tabla.filas(filas)
        return ft.Column([secundario("Último año y próximos meses.", 12.5), tabla.control], spacing=10, expand=True)

    def _borrar_justificacion(self, j):
        def borrar():
            self.db.borrar_justificacion(j["id"])
            self.app.evento("justificacion.borrar", f"{j['codigo']} {j['tipo']} {j['desde']} a {j['hasta']}")
            self._mostrar_vista()
        self.app.confirmar("¿Quitar la justificación?", "Esos días volverán a calcularse según las marcas.",
                           "Quitar", borrar, icono=ft.Icons.DELETE_OUTLINE)

    # ── Feriados ──

    def _vista_feriados(self):
        anio = self.fecha.valor.year
        lista = ft.Column(spacing=0, scroll=ft.ScrollMode.AUTO, expand=True)
        filas = []
        for f in self.db.feriados(f"{anio}-01-01", f"{anio}-12-31"):
            dia = fecha_desde(f["fecha"])
            filas.append(ft.Container(ft.Row([
                ft.Container(ft.Column([ft.Text(str(dia.day), size=18, weight=ft.FontWeight.W_700),
                                        secundario(DIAS_CORTOS[dia.weekday()], 11)], spacing=0,
                                       horizontal_alignment=ft.CrossAxisAlignment.CENTER), width=52),
                ft.Column([ft.Text(f["nombre"], size=13.5, weight=ft.FontWeight.W_600),
                           secundario(fecha_larga(dia), 12)], spacing=1, expand=True),
                estilo.boton_icono(ft.Icons.DELETE_OUTLINE, "Quitar", accion(self._borrar_feriado, f["fecha"]), 17)
                if self.app.puede("editar") else ft.Container(),
            ], spacing=12), padding=ft.Padding.symmetric(horizontal=16, vertical=8),
                border=ft.Border(bottom=ft.BorderSide(1, ft.Colors.OUTLINE_VARIANT))))
        lista.controls = filas or [estilo.estado_vacio(ft.Icons.CELEBRATION_OUTLINED, f"Sin feriados en {anio}",
                                                       "Carga los feriados nacionales o agrega los días no laborables "
                                                       "que correspondan.", alto=300)]
        acciones = []
        if self.app.puede("editar"):
            acciones = [boton(f"Cargar feriados del Perú {anio}", ft.Icons.DOWNLOAD_DONE,
                              accion(self._cargar_feriados, anio)),
                        boton("Agregar día", ft.Icons.ADD, accion(self._nuevo_feriado), "primario")]
        return ft.Column([
            ft.Row([ft.Text(f"Feriados y días no laborables de {anio}", size=15, weight=ft.FontWeight.W_700),
                    secundario("(cambia el año con la fecha de «Del día»)", 12), ft.Container(expand=True), *acciones],
                   spacing=10),
            ft.Container(lista, expand=True, bgcolor=ft.Colors.SURFACE, border_radius=10,
                         border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT)),
        ], spacing=12, expand=True)

    def _cargar_feriados(self, anio):
        for fecha, nombre in feriados.peru(anio):
            self.db.guardar_feriado(fecha, nombre)
        self.app.evento("feriado.cargar", str(anio))
        self._mostrar_vista()
        self.app.aviso(f"Feriados de {anio} cargados", tipo="ok")

    def _nuevo_feriado(self):
        app = self.app
        fecha = SelectorFecha(lambda: app.page, self.fecha.valor, etiqueta_="Fecha", ancho=170)
        nombre = campo("Nombre *", expand=True, max_length=80, hint_text="Ej.: Día no laborable (D.S. N.° …)")

        async def guardar(_=None):
            if len((nombre.value or "").strip()) < 3:
                nombre.error = "Escribe el nombre"
                actualizar(nombre)
                return
            self.db.guardar_feriado(fecha.valor, nombre.value.strip())
            app.evento("feriado.guardar", f"{fecha.valor}: {nombre.value.strip()}")
            app.cerrar_dialogo()
            self._mostrar_vista()
        app.dialogo("Agregar feriado o día no laborable", ft.Row([fecha.control, nombre], spacing=10), [
            boton("Cancelar", on_click=accion(app.cerrar_dialogo), tipo="fantasma"),
            boton("Guardar", ft.Icons.CHECK, guardar, "primario")], ancho=560, icono=ft.Icons.CELEBRATION_OUTLINED)

    def _borrar_feriado(self, fecha):
        self.db.borrar_feriado(fecha)
        self.app.evento("feriado.borrar", fecha)
        self._mostrar_vista()


def _color_tipo(tipo):
    return COLORES_TIPO.get(tipo, Marca.primario)
