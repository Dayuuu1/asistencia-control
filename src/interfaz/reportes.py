"""Reportes: elegir el tipo, el período y los filtros, ver la vista previa y exportar a Excel, PDF o CSV."""

from datetime import timedelta

import flet as ft

from nucleo import exportar, reportes
from nucleo.reportes import formatear
from nucleo.utils import abrir_con_sistema, inicio_mes, inicio_semana, nombre_archivo

from . import estilo
from .estilo import Marca, SelectorFecha, Tabla, accion, actualizar, boton, secundario, tarea, tarjeta

MAX_FILAS_VISTA = 400
MAX_DIAS = 366


class Reportes:
    def __init__(self, app):
        self.app = app
        self.db = app.db
        self.tipo = "detallado"
        self.reporte = None
        hoy_ = app.hoy()
        self.desde = SelectorFecha(lambda: app.page, inicio_mes(hoy_), etiqueta_="Desde", ancho=150)
        self.hasta = SelectorFecha(lambda: app.page, hoy_, etiqueta_="Hasta", ancho=150)
        self.tipos = ft.Column(spacing=4)
        self.area = estilo.desplegable("Área", [], "", expand=True)
        self.empleado = ft.Dropdown(label="Trabajador", editable=True, enable_filter=True, expand=True, dense=True,
                                    text_size=13.5, border_radius=8, menu_height=320, value="")
        self.titulo = ft.Text("Vista previa", size=16, weight=ft.FontWeight.W_700)
        self.detalle = secundario("Elige el tipo de reporte y el período, y pulsa «Generar».", 12.5)
        self.cargando = estilo.girando(18)
        self.cargando.visible = False
        self.botones_exportar = [
            boton("Excel", ft.Icons.TABLE_VIEW_OUTLINED, tarea(self._exportar, "xlsx"), disabled=True),
            boton("PDF", ft.Icons.PICTURE_AS_PDF_OUTLINED, tarea(self._exportar, "pdf"), disabled=True),
            boton("CSV", ft.Icons.DESCRIPTION_OUTLINED, tarea(self._exportar, "csv"), disabled=True),
        ]
        self.vista = ft.Container(expand=True, content=estilo.estado_vacio(
            ft.Icons.ASSESSMENT_OUTLINED, "Sin reporte", "La vista previa aparecerá aquí."))
        rapidos = ft.Row(wrap=True, spacing=6, run_spacing=6, controls=[
            self._rapido(t, f) for t, f in (
                ("Hoy", lambda h: (h, h)), ("Ayer", lambda h: (h - timedelta(days=1),) * 2),
                ("Esta semana", lambda h: (inicio_semana(h), h)),
                ("Semana pasada", lambda h: (inicio_semana(h) - timedelta(days=7), inicio_semana(h) - timedelta(days=1))),
                ("Este mes", lambda h: (inicio_mes(h), h)),
                ("Mes pasado", lambda h: (inicio_mes(inicio_mes(h) - timedelta(days=1)), inicio_mes(h) - timedelta(days=1))),
            )])
        configuracion = tarjeta(ft.Column([
            estilo.etiqueta("Tipo de reporte"), self.tipos,
            ft.Container(height=4), estilo.etiqueta("Período"), rapidos,
            ft.Row([self.desde.control, self.hasta.control], spacing=8),
            ft.Container(height=4), estilo.etiqueta("Filtros"), self.area, self.empleado,
            ft.Container(height=6),
            boton("Generar reporte", ft.Icons.PLAY_ARROW, accion(self.generar), "primario", expand=True, alto=42),
        ], spacing=10, scroll=ft.ScrollMode.AUTO), width=360)
        resultado = tarjeta(ft.Column([
            ft.Row([ft.Column([self.titulo, self.detalle], spacing=2, expand=True), self.cargando,
                    *self.botones_exportar], spacing=8),
            self.vista,
        ], spacing=14, expand=True), expand=True)
        self.control = ft.Container(ft.Column([
            estilo.encabezado("Reportes", "Asistencia, tardanzas, faltas, horas extra y el registro legal, listos para "
                                          "imprimir o enviar"),
            ft.Row([configuracion, resultado], spacing=16, expand=True,
                   vertical_alignment=ft.CrossAxisAlignment.STRETCH),
        ], spacing=16, expand=True), padding=ft.Padding.symmetric(horizontal=28, vertical=24), expand=True)
        self._pintar_tipos()

    def _rapido(self, texto_, funcion):
        return ft.Container(ft.Text(texto_, size=12), padding=ft.Padding.symmetric(horizontal=10, vertical=5),
                            border_radius=14, border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT), ink=True,
                            on_click=accion(self._fijar_rango, funcion))

    def _fijar_rango(self, funcion):
        desde, hasta = funcion(self.app.hoy())
        self.desde.fijar(desde, avisar=False)
        self.hasta.fijar(hasta, avisar=False)

    def al_mostrar(self):
        self.area.options = [ft.DropdownOption(key="", text="Todas las áreas")] + [
            ft.DropdownOption(key=str(a["id"]), text=a["nombre"]) for a in self.db.areas()]
        self.empleado.options = [ft.DropdownOption(key="", text="Todos los trabajadores")] + [
            ft.DropdownOption(key=str(e["id"]), text=f"{e['apellidos']}, {e['nombres']} ({e['codigo']})")
            for e in self.db.empleados()]
        actualizar(self.area, self.empleado)

    def _pintar_tipos(self):
        filas = []
        for clave, (titulo_, descripcion) in reportes.TIPOS.items():
            elegido = clave == self.tipo
            filas.append(ft.Container(ft.Row([
                ft.Icon(ft.Icons.RADIO_BUTTON_CHECKED if elegido else ft.Icons.RADIO_BUTTON_UNCHECKED, size=18,
                        color=Marca.primario if elegido else ft.Colors.ON_SURFACE_VARIANT),
                ft.Column([ft.Text(titulo_, size=13, weight=ft.FontWeight.W_600)] +
                          ([secundario(descripcion, 11.5)] if elegido else []), spacing=1, expand=True)], spacing=10,
                vertical_alignment=ft.CrossAxisAlignment.START),
                padding=ft.Padding.symmetric(horizontal=10, vertical=8), border_radius=10, on_click=accion(self._elegir, clave), ink=True,
                bgcolor=estilo.suave(Marca.primario, 0.08) if elegido else None,
                border=ft.Border.all(1, Marca.primario if elegido else ft.Colors.OUTLINE_VARIANT)))
        self.tipos.controls = filas
        actualizar(self.tipos)

    def _elegir(self, clave):
        self.tipo = clave
        self._pintar_tipos()

    # ── Generar ──

    def generar(self):
        desde, hasta = self.desde.valor, self.hasta.valor
        if hasta < desde:
            self.app.aviso("La fecha final es anterior a la inicial", tipo="aviso")
            return
        if (hasta - desde).days >= MAX_DIAS:
            self.app.aviso("El período no puede pasar de un año", tipo="aviso")
            return
        area = int(self.area.value) if self.area.value else None
        empleado = int(self.empleado.value) if self.empleado.value else None
        self.cargando.visible = True
        for b in self.botones_exportar:
            b.disabled = True
        actualizar(self.cargando, *self.botones_exportar)
        tipo = self.tipo
        self.app.en_segundo_plano(lambda: reportes.generar(self.db, tipo, desde, hasta, area, empleado),
                                  self._listo, self._fallo)

    def _fallo(self, error):
        self.cargando.visible = False
        actualizar(self.cargando)
        self.app.aviso(f"No se pudo generar el reporte: {error}", tipo="error")

    def _listo(self, reporte):
        self.reporte = reporte
        self.cargando.visible = False
        self.titulo.value = reporte.titulo
        n = len(reporte.filas)
        self.detalle.value = f"{reporte.periodo} · {n} fila{'s' if n != 1 else ''}" + (
            f" (vista previa de las primeras {MAX_FILAS_VISTA})" if n > MAX_FILAS_VISTA else "")
        for b in self.botones_exportar:
            b.disabled = not reporte.columnas
        columnas = reporte.planas
        # Anchos fijos y desplazamiento horizontal: los reportes con muchas columnas no se aplastan.
        especificacion = [(c.titulo, max(56, c.ancho * 9), {"der": "der", "centro": "centro"}.get(c.alineacion, "izq"))
                          for c in columnas]
        tabla = Tabla(especificacion, alto_fila=40, vacio=estilo.estado_vacio(
            ft.Icons.INBOX_OUTLINED, "Sin datos", "No hay registros para el período y los filtros elegidos."))
        filas = []
        for f in reporte.filas[:MAX_FILAS_VISTA]:
            celdas = []
            for c in columnas:
                valor = formatear(f.get(c.clave), c.tipo)
                if c.tipo == "estado" and f.get("_color"):
                    celdas.append(estilo.insignia(valor, f["_color"], tam=11))
                else:
                    celdas.append(ft.Text(valor, size=12, max_lines=2, overflow=ft.TextOverflow.ELLIPSIS,
                                          tooltip=valor if len(valor) > 30 else None))
            filas.append((f, celdas))
        if reporte.totales and filas:
            celdas = []
            for i, c in enumerate(columnas):
                valor = formatear(reporte.totales[c.clave], c.tipo) if c.clave in reporte.totales else \
                    ("Total" if i == 0 else "")
                celdas.append(ft.Text(valor, size=12, weight=ft.FontWeight.W_700))
            filas.append((None, celdas))
        tabla.filas(filas)
        tabla.control.expand = False
        tabla.control.width = sum(e[1] for e in especificacion) + 12 * len(especificacion) + 32
        self.vista.content = ft.Row([tabla.control], scroll=ft.ScrollMode.AUTO, expand=True,
                                    vertical_alignment=ft.CrossAxisAlignment.STRETCH)
        actualizar(self.titulo, self.detalle, self.cargando, self.vista, *self.botones_exportar)

    # ── Exportar ──

    async def _exportar(self, formato):
        reporte = self.reporte
        if not reporte:
            return
        nombre = nombre_archivo(f"{reporte.titulo} {self.desde.valor:%Y%m%d}-{self.hasta.valor:%Y%m%d}")
        ruta = await self.app.guardar_como(f"Guardar como {formato.upper()}", f"{nombre}.{formato}", [formato])
        if not ruta:
            return
        empresa, logo, usuario = self.app.ajustes, self.app.logo(), self.app.usuario["usuario"]
        self.cargando.visible = True
        actualizar(self.cargando)

        def listo(_):
            self.cargando.visible = False
            actualizar(self.cargando)
            self.app.evento("reporte.exportar", f"{reporte.titulo} ({reporte.periodo}) → {formato.upper()}")
            self.app.aviso("Reporte guardado", tipo="ok", accion_texto="Abrir", al_accion=lambda: abrir_con_sistema(ruta),
                           duracion=7000)
        self.app.en_segundo_plano(lambda: exportar.exportar(reporte, formato, ruta, empresa, logo, usuario), listo,
                                  self._fallo)
