"""Horarios: turnos por día de la semana con refrigerio y tolerancia; también turnos nocturnos."""

from datetime import date, timedelta

import flet as ft

from nucleo.asistencia import PLANTILLAS, Programacion, programado, validar_dia
from nucleo.basedatos import DatoDuplicado
from nucleo.utils import (DIAS, DIAS_CORTOS, duracion, fecha_desde, fecha_media, hora_desde, hora_texto,
                          inicio_semana, plural)

from . import estilo
from .estilo import Marca, accion, actualizar, boton, campo, campo_hora, con_evento, desplegable, secundario, tarjeta


def resumen_horario(h):
    """«Lun–Vie 08:00–17:00 · ref. 13:00–14:00» (agrupa días iguales)."""
    grupos = []
    for dia in range(7):
        d = h["dias"].get(dia)
        clave = (d["entrada"], d["salida"], d.get("ref_inicio"), d.get("ref_fin")) if d else None
        if grupos and grupos[-1][1] == clave and grupos[-1][0][-1] == dia - 1:
            grupos[-1][0].append(dia)
        else:
            grupos.append(([dia], clave))
    partes = []
    for dias, clave in grupos:
        if not clave:
            continue
        nombre = DIAS_CORTOS[dias[0]] if len(dias) == 1 else f"{DIAS_CORTOS[dias[0]]}–{DIAS_CORTOS[dias[-1]]}"
        texto_ = f"{nombre} {clave[0]}–{clave[1]}"
        if clave[2]:
            texto_ += f" (ref. {clave[2]}–{clave[3]})"
        partes.append(texto_)
    return " · ".join(partes) or "Sin días laborables"


class FilaDia:
    def __init__(self, dia, datos, al_cambiar):
        self.dia = dia
        self.al_cambiar = al_cambiar
        d = datos or {}
        cambio = con_evento(lambda e: self._cambio())
        self.laborable = ft.Switch(value=bool(datos), on_change=cambio, scale=0.85)
        self.entrada = campo_hora(d.get("entrada", "08:00"), on_change=cambio)
        self.salida = campo_hora(d.get("salida", "17:00"), on_change=cambio)
        self.con_ref = ft.Checkbox(value=bool(d.get("ref_inicio")) if datos else True, on_change=cambio)
        self.ref_inicio = campo_hora(d.get("ref_inicio") or "13:00", on_change=cambio)
        self.ref_fin = campo_hora(d.get("ref_fin") or "14:00", on_change=cambio)
        self.horas = ft.Text("", size=12.5, width=100, no_wrap=True)
        self.control = ft.Container(ft.Row([
            ft.Container(self.laborable, width=54),
            ft.Text(DIAS[dia].capitalize(), size=13.5, weight=ft.FontWeight.W_600, width=82),
            self.entrada, ft.Text("a", size=12.5), self.salida,
            ft.Container(width=12), self.con_ref, ft.Text("Refrigerio", size=12.5),
            self.ref_inicio, ft.Text("a", size=12.5), self.ref_fin,
            ft.Container(expand=True), self.horas,
        ], spacing=6, vertical_alignment=ft.CrossAxisAlignment.CENTER),
            padding=ft.Padding.symmetric(horizontal=14, vertical=8),
            border=ft.Border(bottom=ft.BorderSide(1, ft.Colors.OUTLINE_VARIANT)))
        self._pintar()

    def datos(self):
        if not self.laborable.value:
            return None
        d = {"entrada": self.entrada.value, "salida": self.salida.value}
        if self.con_ref.value:
            d.update(ref_inicio=self.ref_inicio.value, ref_fin=self.ref_fin.value)
        return d

    def fijar(self, datos):
        self.laborable.value = bool(datos)
        if datos:
            self.entrada.value, self.salida.value = datos["entrada"], datos["salida"]
            self.con_ref.value = bool(datos.get("ref_inicio"))
            if datos.get("ref_inicio"):
                self.ref_inicio.value, self.ref_fin.value = datos["ref_inicio"], datos["ref_fin"]
        self._pintar()

    def problema(self):
        d = self.datos()
        if not d:
            return None
        return validar_dia(d["entrada"], d["salida"], d.get("ref_inicio"), d.get("ref_fin"))

    def minutos(self):
        d = self.datos()
        if not d or self.problema():
            return 0
        p = programado({"dias": {0: d}, "tolerancia": 0}, date(2000, 1, 3))
        return p.minutos_jornada()

    def _cambio(self):
        self._pintar()
        self.al_cambiar()

    def _pintar(self):
        activo = bool(self.laborable.value)
        for c in (self.entrada, self.salida, self.con_ref):
            c.disabled = not activo
        for c in (self.ref_inicio, self.ref_fin):
            c.disabled = not activo or not self.con_ref.value
        problema = self.problema()
        if not activo:
            self.horas.value, self.horas.color = "Descanso", ft.Colors.ON_SURFACE_VARIANT
        elif problema:
            self.horas.value, self.horas.color = "Revisar", estilo.ROJO
        else:
            d = self.datos()
            nocturno = hora_desde(d["salida"]) <= hora_desde(d["entrada"])
            self.horas.value = duracion(self.minutos()) + (" · nocturno" if nocturno else "")
            self.horas.color = None
        self.control.tooltip = problema
        actualizar(self.control)


COLORES_TURNO = ["#2563EB", "#D97706", "#7C3AED", "#4F46E5", "#0891B2", "#16A34A", "#DB2777", "#EA580C"]


def chip_turno(horario, prog, compacto=False):
    """Celda de la programación: nombre del turno y su horario del día, con el color del turno."""
    color = (horario or {}).get("color") or Marca.primario
    texto_horas = prog.texto(False) if prog else ""
    return ft.Container(ft.Column([
        ft.Text(horario["nombre"], size=11.5, weight=ft.FontWeight.W_600, max_lines=1,
                overflow=ft.TextOverflow.ELLIPSIS),
        ft.Text(texto_horas, size=10.5, color=ft.Colors.ON_SURFACE_VARIANT, max_lines=1)], spacing=0, tight=True),
        bgcolor=estilo.suave(color, 0.14), border_radius=6, padding=ft.Padding.only(left=8, right=4, top=4, bottom=4),
        border=ft.Border(left=ft.BorderSide(3, color)), expand=True, tooltip=f"{horario['nombre']} {texto_horas}")


class Horarios:
    def __init__(self, app):
        self.app = app
        self.db = app.db
        self.actual = None
        self.color = COLORES_TURNO[0]
        self.vista = "horarios"
        self.lista = ft.Column(spacing=8, scroll=ft.ScrollMode.AUTO, expand=True)
        self.nombre = campo("Nombre del horario *", expand=True, max_length=50)
        self.tolerancia = campo("Tolerancia (min)", "10", ancho=150, max_length=3,
                                input_filter=ft.NumbersOnlyInputFilter())
        self.colores = ft.Row(spacing=6)
        self.total = ft.Text("", size=13, weight=ft.FontWeight.W_600)
        self.dias = [FilaDia(d, None, self._recalcular) for d in range(7)]
        self.personas = secundario("", 12.5)
        self.boton_borrar = boton("Eliminar", ft.Icons.DELETE_OUTLINE, accion(self._borrar), "fantasma")
        editor = tarjeta(ft.Column([
            ft.Row([self.nombre, self.tolerancia], spacing=10),
            ft.Row([secundario("Color del turno", 12.5), self.colores], spacing=12),
            secundario("La tolerancia son los minutos de gracia de la entrada: si se pasan, la tardanza se cuenta "
                       "según Ajustes › Cálculo. Si la salida es más temprano que la entrada, el turno termina al día "
                       "siguiente (nocturno).", 12),
            ft.Container(ft.Column([d.control for d in self.dias], spacing=0), border_radius=10,
                         border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT)),
            ft.Row([boton("Copiar el lunes a los días laborables", ft.Icons.CONTENT_COPY, accion(self._copiar_lunes),
                          "fantasma"),
                    ft.Container(expand=True), ft.Text("Total semanal:", size=13), self.total], spacing=8),
            ft.Row([self.personas, ft.Container(expand=True), self.boton_borrar,
                    boton("Guardar horario", ft.Icons.SAVE_OUTLINED, accion(self._guardar), "primario")], spacing=8),
        ], spacing=14, scroll=ft.ScrollMode.AUTO), expand=True)
        self.vista_horarios = ft.Row([ft.Container(self.lista, width=330), editor], spacing=16, expand=True,
                                     vertical_alignment=ft.CrossAxisAlignment.STRETCH)
        self.programacion = ProgramacionTurnos(app)
        self.cuerpo = ft.Container(self.vista_horarios, expand=True)
        menu_nuevo = ft.PopupMenuButton(
            content=ft.Container(ft.Row([ft.Icon(ft.Icons.ADD, size=18, color="#FFFFFF"),
                                         ft.Text("Nuevo horario", size=13.5, weight=ft.FontWeight.W_600,
                                                 color="#FFFFFF"),
                                         ft.Icon(ft.Icons.ARROW_DROP_DOWN, size=18, color="#FFFFFF")],
                                        spacing=6, tight=True),
                                 bgcolor=Marca.boton, border_radius=8, height=38,
                                 padding=ft.Padding.symmetric(horizontal=14)),
            tooltip="Crear un horario en blanco o desde una plantilla",
            items=[ft.PopupMenuItem(content="En blanco", icon=ft.Icons.ADD, on_click=accion(self._nuevo, None))] + [
                ft.PopupMenuItem(content=f"Plantilla: {p[0]}", icon=ft.Icons.SCHEDULE,
                                 on_click=accion(self._nuevo, clave)) for clave, p in PLANTILLAS.items()])
        self.selector = ft.SegmentedButton(
            segments=[ft.Segment(value="horarios", label=ft.Text("Horarios", size=12.5),
                                 icon=ft.Icon(ft.Icons.SCHEDULE, size=16)),
                      ft.Segment(value="programacion", label=ft.Text("Programación de turnos", size=12.5),
                                 icon=ft.Icon(ft.Icons.CALENDAR_VIEW_WEEK, size=16))],
            selected=["horarios"], show_selected_icon=False, on_change=con_evento(self._cambiar_vista),
            style=ft.ButtonStyle(shape=ft.RoundedRectangleBorder(radius=8)))
        self.control = ft.Container(ft.Column([
            estilo.encabezado("Horarios y turnos", "Turnos de trabajo, refrigerio y tolerancia; y qué turno le toca "
                                                   "a cada trabajador cada semana", [menu_nuevo]),
            self.selector, self.cuerpo,
        ], spacing=14, expand=True), padding=ft.Padding.symmetric(horizontal=28, vertical=24), expand=True)

    def al_mostrar(self):
        if self.vista == "programacion":
            self.programacion.al_mostrar()
            return
        self._pintar_lista()
        horarios = self.db.horarios()
        if self.actual is None:
            self._cargar(horarios[0] if horarios else None)

    def _cambiar_vista(self, e):
        self.vista = e.control.selected[0]
        self.cuerpo.content = self.programacion.control if self.vista == "programacion" else self.vista_horarios
        actualizar(self.cuerpo)
        self.al_mostrar()

    def _pintar_colores(self):
        self.colores.controls = [
            ft.Container(width=24, height=24, border_radius=12, bgcolor=c, on_click=accion(self._elegir_color, c),
                         border=ft.Border.all(2.5, ft.Colors.ON_SURFACE) if c == self.color else None, tooltip=c)
            for c in COLORES_TURNO]
        actualizar(self.colores)

    def _elegir_color(self, color):
        self.color = color
        self._pintar_colores()

    def _pintar_lista(self):
        tarjetas = []
        for h in self.db.horarios():
            elegido = self.actual and self.actual.get("id") == h["id"]
            color = h.get("color") or Marca.primario
            tarjetas.append(ft.Container(ft.Column([
                ft.Row([estilo.icono_caja(ft.Icons.SCHEDULE, color, 32),
                        ft.Text(h["nombre"], size=14, weight=ft.FontWeight.W_700, expand=True),
                        estilo.insignia(f"{h['personas']}", estilo.GRIS, ft.Icons.PERSON_OUTLINE)], spacing=10),
                secundario(resumen_horario(h), 12),
                secundario(f"Tolerancia: {h['tolerancia']} min", 11.5),
            ], spacing=6), padding=14, border_radius=12, on_click=accion(self._cargar, h), ink=True,
                bgcolor=estilo.suave(color, 0.08) if elegido else ft.Colors.SURFACE,
                border=ft.Border.all(1.5 if elegido else 1, color if elegido else ft.Colors.OUTLINE_VARIANT)))
        self.lista.controls = tarjetas or [secundario("Aún no hay horarios.", 13)]
        actualizar(self.lista)

    def _cargar(self, horario, plantilla=None):
        self.actual = horario
        if plantilla:
            nombre, color, tolerancia, dias = PLANTILLAS[plantilla]
            existentes = {h["nombre"].lower() for h in self.db.horarios()}
            self.nombre.value = nombre if nombre.lower() not in existentes else f"{nombre} 2"
            self.tolerancia.value, self.color = str(tolerancia), color
        else:
            self.nombre.value = horario["nombre"] if horario else ""
            self.tolerancia.value = str(horario["tolerancia"]) if horario else "10"
            self.color = (horario or {}).get("color") or COLORES_TURNO[0]
            dias = horario["dias"] if horario else {d: {"entrada": "08:00", "salida": "17:00", "ref_inicio": "13:00",
                                                        "ref_fin": "14:00"} for d in range(5)}
        for fila in self.dias:
            fila.fijar(dias.get(fila.dia))
        self.personas.value = (f"Lo usan {plural(horario['personas'], 'trabajador activo', 'trabajadores activos')} "
                               "como horario de base" if horario else "Horario nuevo: revísalo y guárdalo")
        self.boton_borrar.visible = bool(horario)
        self._recalcular()
        self._pintar_colores()
        actualizar(self.nombre, self.tolerancia, self.personas, self.boton_borrar)
        self._pintar_lista()

    def _nuevo(self, plantilla):
        if self.vista != "horarios":
            self.selector.selected = ["horarios"]
            self.vista = "horarios"
            self.cuerpo.content = self.vista_horarios
            actualizar(self.selector, self.cuerpo)
        self._cargar(None, plantilla)

    def _recalcular(self):
        self.total.value = duracion(sum(d.minutos() for d in self.dias), "0 h")
        actualizar(self.total)

    def _copiar_lunes(self):
        lunes = self.dias[0].datos()
        if not lunes:
            self.app.aviso("Marca el lunes como laborable primero", tipo="aviso")
            return
        for fila in self.dias[1:]:
            if fila.laborable.value:
                fila.fijar(dict(lunes))
        self._recalcular()

    def _guardar(self):
        nombre = (self.nombre.value or "").strip()
        if len(nombre) < 2:
            self.app.aviso("Escribe un nombre para el horario", tipo="aviso")
            return
        for fila in self.dias:
            problema = fila.problema()
            if problema:
                self.app.aviso(f"{DIAS[fila.dia].capitalize()}: {problema}", tipo="error")
                return
        dias = {f.dia: {k: hora_texto(hora_desde(v)) for k, v in f.datos().items() if v}
                for f in self.dias if f.datos()}
        if not dias:
            self.app.aviso("Marca al menos un día laborable", tipo="aviso")
            return
        try:
            horario_id = self.db.guardar_horario(nombre, int(self.tolerancia.value or 0), dias,
                                                 self.actual["id"] if self.actual else None, self.color)
        except DatoDuplicado as e:
            self.app.aviso(str(e), tipo="error")
            return
        self.app.evento("horario.guardar", nombre)
        self.app.aviso("Horario guardado", tipo="ok")
        self._cargar(next(h for h in self.db.horarios() if h["id"] == horario_id))

    def _borrar(self):
        h = self.actual
        if not h:
            return
        texto_ = (f"{plural(h['personas'], 'trabajador queda', 'trabajadores quedan')} sin horario de base y se "
                  "borran sus turnos programados con este horario." if h["personas"] else
                  "Ningún trabajador activo lo usa como horario de base. Se borran también los turnos programados "
                  "con este horario.")

        def borrar():
            self.db.borrar_horario(h["id"])
            self.app.evento("horario.borrar", h["nombre"])
            self.actual = None
            self.al_mostrar()
            self.app.aviso("Horario eliminado", tipo="ok")
        self.app.confirmar(f"¿Eliminar «{h['nombre']}»?", texto_, "Eliminar", borrar, icono=ft.Icons.DELETE_OUTLINE)


class ProgramacionTurnos:
    """Grilla semanal: qué turno tiene cada trabajador cada día; asignación por fechas y rotaciones."""

    def __init__(self, app):
        self.app = app
        self.db = app.db
        self.lunes = inicio_semana(app.hoy())
        self.titulo = ft.Text("", size=15, weight=ft.FontWeight.W_700)
        self.area = desplegable(None, [], "", ancho=210, on_change=lambda _: self.pintar())
        self.cabecera = ft.Row(spacing=6)
        self.filas = ft.ListView(spacing=0, expand=True)
        self.control = ft.Column([
            ft.Row([estilo.boton_icono(ft.Icons.CHEVRON_LEFT, "Semana anterior", accion(self._mover, -7)),
                    self.titulo,
                    estilo.boton_icono(ft.Icons.CHEVRON_RIGHT, "Semana siguiente", accion(self._mover, 7)),
                    boton("Esta semana", on_click=accion(self._hoy), tipo="fantasma"), ft.Container(expand=True),
                    self.area,
                    boton("Asignar turno o rotación", ft.Icons.EVENT_REPEAT, accion(self.asignar), "primario")],
                   spacing=6),
            ft.Container(ft.Column([
                ft.Container(self.cabecera, padding=ft.Padding.symmetric(horizontal=12, vertical=8),
                             bgcolor=ft.Colors.SURFACE_CONTAINER_LOW,
                             border=ft.Border(bottom=ft.BorderSide(1, ft.Colors.OUTLINE_VARIANT))),
                self.filas], spacing=0, expand=True), expand=True, bgcolor=ft.Colors.SURFACE, border_radius=10,
                border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT), clip_behavior=ft.ClipBehavior.ANTI_ALIAS),
            secundario("Clic en un trabajador para ver o quitar sus turnos programados. Un turno programado manda "
                       "sobre el horario de base de su ficha solo en las fechas indicadas.", 12),
        ], spacing=12, expand=True)

    def al_mostrar(self):
        self.area.options = [ft.DropdownOption(key="", text="Todas las áreas")] + [
            ft.DropdownOption(key=str(a["id"]), text=a["nombre"]) for a in self.db.areas()]
        if self.area.value is None:
            self.area.value = ""
        actualizar(self.area)
        self.pintar()

    def _mover(self, dias):
        self.lunes += timedelta(days=dias)
        self.pintar()

    def _hoy(self):
        self.lunes = inicio_semana(self.app.hoy())
        self.pintar()

    def pintar(self):
        dias = [self.lunes + timedelta(days=i) for i in range(7)]
        hoy_ = self.app.hoy()
        self.titulo.value = f"Semana del {dias[0]:%d/%m} al {dias[-1]:%d/%m/%Y}"
        feriados = {f["fecha"]: f["nombre"] for f in self.db.feriados(dias[0], dias[-1])}
        self.cabecera.controls = [ft.Container(estilo.etiqueta("Trabajador"), width=230)] + [
            ft.Container(ft.Column([
                ft.Text(DIAS_CORTOS[d.weekday()], size=12, weight=ft.FontWeight.W_700,
                        color=Marca.acento_claro if d == hoy_ else None),
                secundario(d.strftime("%d/%m") + (" · feriado" if str(d) in feriados else ""), 11)],
                spacing=0, tight=True), expand=True) for d in dias]
        area = self.area.value or ""
        empleados = [e for e in self.db.empleados(activos=True) if not area or str(e["area_id"]) == area]
        programa = Programacion(self.db, dias[0], dias[-1])
        filas = []
        for e in empleados:
            celdas = []
            for d in dias:
                horario = programa.horario(e, d)
                prog = programado(horario, d)
                if str(d) in feriados:
                    celda = ft.Container(secundario("Feriado", 11.5), alignment=ft.Alignment.CENTER, expand=True)
                elif horario is None:
                    celda = ft.Container(secundario("Sin horario", 11.5, color=estilo.AMBAR),
                                         alignment=ft.Alignment.CENTER, expand=True)
                elif prog is None:
                    celda = ft.Container(secundario("Descanso", 11.5), alignment=ft.Alignment.CENTER, expand=True,
                                         bgcolor=ft.Colors.SURFACE_CONTAINER_LOW, border_radius=6)
                else:
                    celda = chip_turno(horario, prog)
                celdas.append(ft.Container(celda, expand=True, height=46))
            filas.append(ft.Container(ft.Row([
                ft.Container(estilo.celda_persona(e["nombres"], e["apellidos"], e.get("area") or e["codigo"], tam=28),
                             width=230, on_click=accion(self._turnos_de, e), ink=True, border_radius=8),
                *celdas], spacing=6), padding=ft.Padding.symmetric(horizontal=12, vertical=5),
                border=ft.Border(bottom=ft.BorderSide(1, ft.Colors.OUTLINE_VARIANT))))
        self.filas.controls = filas or [estilo.estado_vacio(ft.Icons.GROUPS_OUTLINED, "Sin personal",
                                                            "No hay trabajadores activos en el área elegida.",
                                                            alto=260)]
        actualizar(self.titulo, self.cabecera, self.filas)

    # ── Turnos de un trabajador ──

    def _turnos_de(self, empleado):
        app = self.app
        lista = ft.Column(spacing=6, scroll=ft.ScrollMode.AUTO, height=320)

        def pintar():
            asignaciones = self.db.asignaciones(empleado_id=empleado["id"])
            lista.controls = [ft.Container(ft.Row([
                estilo.punto(a.get("color") or Marca.primario, 10),
                ft.Column([ft.Text(a["horario"], size=13, weight=ft.FontWeight.W_600),
                           secundario(f"{fecha_media(fecha_desde(a['desde']))} → "
                                      f"{fecha_media(fecha_desde(a['hasta'])) if a['hasta'] else 'sin fecha de fin'}"
                                      + (f" · {a['motivo']}" if a["motivo"] else ""), 12)], spacing=1, expand=True),
                estilo.boton_icono(ft.Icons.DELETE_OUTLINE, "Quitar este turno", accion(quitar, a), 17)],
                spacing=10), padding=10, border_radius=10, border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT))
                for a in asignaciones] or [secundario("No tiene turnos programados: usa siempre el horario de base "
                                                      f"de su ficha ({empleado.get('horario') or 'sin horario'}).",
                                                      12.5)]
            actualizar(lista)

        def quitar(a):
            self.db.borrar_asignacion(a["id"])
            app.evento("turno.quitar", f"{empleado['codigo']}: {a['horario']} {a['desde']} a {a['hasta'] or '—'}")
            pintar()
            self.pintar()

        pintar()
        app.dialogo(f"Turnos de {empleado['nombres']} {empleado['apellidos']}", ft.Column([
            secundario(f"Horario de base: {empleado.get('horario') or 'sin horario'}. Los turnos de la lista mandan "
                       "en sus fechas; si dos se cruzan, rige el que empieza más tarde.", 12.5), lista],
            tight=True, spacing=12),
            [boton("Cerrar", on_click=accion(app.cerrar_dialogo), tipo="primario")], ancho=560,
            icono=ft.Icons.CALENDAR_VIEW_WEEK)

    # ── Asignar ──

    def asignar(self):
        app = self.app
        horarios = [(h["id"], h["nombre"]) for h in self.db.horarios()]
        if not horarios:
            app.aviso("Primero crea al menos un horario", tipo="aviso")
            return
        empleados = self.db.empleados(activos=True)
        marcas = {e["id"]: ft.Checkbox(label=f"{e['apellidos']}, {e['nombres']} · {e.get('area') or e['codigo']}",
                                       value=False) for e in empleados}
        area_elegir = desplegable("Marcar por área", [("", "—")] + [(a["id"], a["nombre"]) for a in self.db.areas()],
                                  "", ancho=230)

        def marcar_todos(valor):
            for c in marcas.values():
                c.value = valor
            actualizar(*marcas.values())

        def por_area(_):
            if not area_elegir.value:
                return
            for e in empleados:
                if str(e["area_id"]) == area_elegir.value:
                    marcas[e["id"]].value = True
            actualizar(*marcas.values())
        area_elegir.on_select = estilo.seguro(por_area)
        modo = ft.SegmentedButton(segments=[ft.Segment(value="turno", label=ft.Text("Un turno", size=12.5)),
                                            ft.Segment(value="rotacion", label=ft.Text("Rotación semanal", size=12.5))],
                                  selected=["turno"], show_selected_icon=False,
                                  style=ft.ButtonStyle(shape=ft.RoundedRectangleBorder(radius=8)))
        turno_a = desplegable("Turno", horarios, horarios[0][0], expand=True)
        turno_b = desplegable("Semana 2", horarios, horarios[min(1, len(horarios) - 1)][0], expand=True)
        turno_c = desplegable("Semana 3 (opcional)", [("", "—")] + horarios, "", expand=True)
        fila_rotacion = ft.Row([turno_b, turno_c], spacing=10, visible=False)
        desde = estilo.SelectorFecha(lambda: app.page, self.lunes, etiqueta_="Desde", ancho=170)
        hasta = estilo.SelectorFecha(lambda: app.page, self.lunes + timedelta(days=27), etiqueta_="Hasta", ancho=170,
                                     opcional=True)
        motivo = campo("Motivo (opcional)", expand=True, max_length=120, hint_text="Ej.: Rol de turnos de diciembre")
        ayuda = secundario("", 12)
        error = ft.Text("", color=estilo.ROJO, size=12.5, visible=False)

        def cambiar_modo(_=None):
            rotacion = modo.selected[0] == "rotacion"
            turno_a.label = "Semana 1" if rotacion else "Turno"
            fila_rotacion.visible = rotacion
            ayuda.value = ("Cada semana (de 7 días desde la fecha de inicio) toca el turno siguiente: 1, 2, 3, 1, 2…"
                           if rotacion else "Deja «Hasta» vacío para un cambio de turno sin fecha de fin.")
            actualizar(turno_a, fila_rotacion, ayuda)
        modo.on_change = estilo.seguro(cambiar_modo)
        cambiar_modo()

        async def guardar(_=None):
            ids = [i for i, c in marcas.items() if c.value]
            rotacion = modo.selected[0] == "rotacion"
            problema = None
            if not ids:
                problema = "Marca al menos un trabajador"
            elif hasta.valor and hasta.valor < desde.valor:
                problema = "La fecha final es anterior a la inicial"
            elif rotacion and not hasta.valor:
                problema = "Una rotación necesita fecha de fin"
            elif rotacion and (hasta.valor - desde.valor).days > 366:
                problema = "La rotación no puede pasar de un año"
            if problema:
                error.value, error.visible = problema, True
                actualizar(error)
                return
            usuario, texto_motivo = app.usuario["usuario"], (motivo.value or "").strip()
            if rotacion:
                ciclo = [int(turno_a.value), int(turno_b.value)] + ([int(turno_c.value)] if turno_c.value else [])
                inicio, semana = desde.valor, 0
                while inicio <= hasta.valor:
                    fin = min(inicio + timedelta(days=6), hasta.valor)
                    self.db.asignar_horario(ids, ciclo[semana % len(ciclo)], inicio, fin,
                                            texto_motivo or "Rotación semanal", usuario)
                    inicio, semana = fin + timedelta(days=1), semana + 1
            else:
                self.db.asignar_horario(ids, int(turno_a.value), desde.valor, hasta.valor,
                                        texto_motivo or "Turno programado", usuario)
            app.evento("turno.asignar", f"{len(ids)} trabajador(es), {'rotación' if rotacion else 'turno'} desde "
                                        f"{desde.valor} hasta {hasta.valor or 'sin fin'}")
            app.cerrar_dialogo()
            self.pintar()
            app.aviso("Turnos programados", tipo="ok")

        app.dialogo("Asignar turno o rotación", ft.Column([
            modo, ft.Row([turno_a], spacing=10), fila_rotacion,
            ft.Row([desde.control, hasta.control, motivo], spacing=10), ayuda,
            ft.Row([estilo.etiqueta("Trabajadores"), ft.Container(expand=True), area_elegir,
                    boton("Todos", on_click=accion(marcar_todos, True), tipo="fantasma", alto=32),
                    boton("Ninguno", on_click=accion(marcar_todos, False), tipo="fantasma", alto=32)], spacing=6),
            ft.Container(ft.Column(list(marcas.values()), spacing=2, scroll=ft.ScrollMode.AUTO), height=200,
                         border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT), border_radius=10, padding=8),
            error,
        ], tight=True, spacing=12), [
            boton("Cancelar", on_click=accion(app.cerrar_dialogo), tipo="fantasma"),
            boton("Programar", ft.Icons.CHECK, guardar, "primario")], ancho=720, icono=ft.Icons.EVENT_REPEAT)
