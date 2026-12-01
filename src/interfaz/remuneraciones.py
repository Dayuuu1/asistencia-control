"""Remuneraciones: pre-planilla del período a partir de la asistencia, bonos y descuentos, y boletas.

Es un cálculo referencial para preparar la planilla (no reemplaza la PLAME). Los sueldos solo los ven los
roles Administrador y Recursos humanos.
"""

from datetime import date

import flet as ft

from nucleo import boletas, config, exportar, planilla
from nucleo.utils import abrir_con_sistema, fecha_media, nombre_archivo, para_buscar, plural

from . import estilo
from .estilo import (Marca, SelectorFecha, Tabla, accion, actualizar, boton, campo, celda_persona, con_evento,
                     desplegable, secundario, tarea)


class Remuneraciones:
    def __init__(self, app):
        self.app = app
        self.db = app.db
        self.filas = []
        hoy_ = app.hoy()
        self.anio = desplegable(None, [(a, str(a)) for a in range(hoy_.year - 4, hoy_.year + 1)], hoy_.year, ancho=110,
                                on_change=lambda _: self.calcular())
        self.mes = desplegable(None, [(i + 1, m) for i, m in enumerate(planilla.MESES_TITULO)], hoy_.month, ancho=150,
                               on_change=lambda _: self.calcular())
        self.parte = ft.SegmentedButton(
            segments=[ft.Segment(value=v, label=ft.Text(t, size=12.5)) for v, t in
                      (("mes", "Mes completo"), ("q1", "1.ª quincena"), ("q2", "2.ª quincena"))],
            selected=["mes"], show_selected_icon=False, on_change=con_evento(lambda e: self.calcular()),
            style=ft.ButtonStyle(shape=ft.RoundedRectangleBorder(radius=8)))
        self.buscar = campo(None, pista="Buscar trabajador", icono=ft.Icons.SEARCH, ancho=240,
                            on_change=con_evento(lambda e: self.pintar()))
        self.subtitulo = secundario("", 13)
        self.cargando = estilo.girando(18)
        self.cargando.visible = False
        self.kpis = {
            "bruto": estilo.kpi("Total bruto", "—", ft.Icons.ACCOUNT_BALANCE_WALLET_OUTLINED, Marca.primario),
            "asistencia": estilo.kpi("Descuentos por asistencia", "—", ft.Icons.EVENT_BUSY, estilo.ROJO),
            "extra": estilo.kpi("Horas extra", "—", ft.Icons.MORE_TIME, estilo.AMBAR),
            "neto": estilo.kpi("Neto estimado", "—", ft.Icons.PAYMENTS_OUTLINED, estilo.VERDE),
        }
        self.tabla = Tabla([("Trabajador", None), ("Básico", 96, "der"), ("Faltas", 96, "der"),
                            ("Tardanza", 92, "der"), ("H. extra", 88, "der"), ("Otros", 88, "der"),
                            ("Bruto", 100, "der"), ("Pensión", 96, "der"), ("Neto", 108, "der")],
                           al_tocar=self.detalle, alto_fila=56,
                           vacio=estilo.estado_vacio(ft.Icons.PAYMENTS_OUTLINED, "Sin datos",
                                                     "No hay trabajadores en el período elegido."))
        self.control = ft.Container(ft.Column([
            estilo.encabezado("Remuneraciones", self.subtitulo, [
                self.cargando,
                boton("Bono o descuento", ft.Icons.ADD_CARD, accion(self.movimiento, None)),
                boton("Excel", ft.Icons.TABLE_VIEW_OUTLINED, tarea(self._exportar, "xlsx")),
                boton("PDF", ft.Icons.PICTURE_AS_PDF_OUTLINED, tarea(self._exportar, "pdf")),
                boton("Boletas", ft.Icons.RECEIPT_LONG_OUTLINED, tarea(self._boletas, None), "primario")]),
            ft.Row([self.mes, self.anio, self.parte, ft.Container(expand=True), self.buscar], spacing=10),
            ft.Row(list(self.kpis.values()), spacing=14),
            self.tabla.control,
            ft.Row([ft.Icon(ft.Icons.INFO_OUTLINE, size=16, color=ft.Colors.ON_SURFACE_VARIANT),
                    secundario("Cálculo referencial a partir de la asistencia: no reemplaza la planilla electrónica "
                               "(PLAME) ni incluye renta de 5.ª categoría, CTS, gratificaciones ni vacaciones. Los "
                               "porcentajes se configuran en Ajustes › Remuneraciones.", 12, expand=True)], spacing=8),
        ], spacing=14, expand=True), padding=ft.Padding.symmetric(horizontal=28, vertical=24), expand=True)

    # ── Período ──

    def periodo(self):
        return planilla.periodo(int(self.anio.value), int(self.mes.value), (self.parte.selected or ["mes"])[0])

    def dinero(self, valor, vacio="—"):
        if not valor:
            return vacio
        moneda = self.app.ajustes.get("moneda") or "S/"
        return f"−{moneda} {-valor:,.2f}" if valor < 0 else f"{moneda} {valor:,.2f}"

    def al_mostrar(self):
        self.calcular()

    def refrescar(self):
        self.calcular()

    def calcular(self):
        desde, hasta, texto_ = self.periodo()
        hoy_ = self.app.hoy()
        self.subtitulo.value = (f"Pre-planilla de {texto_.lower() if texto_[0].isdigit() else texto_} · del "
                                f"{fecha_media(desde)} al {fecha_media(hasta)}"
                                + (" · con la asistencia registrada hasta hoy" if hasta > hoy_ >= desde else ""))
        self.cargando.visible = True
        actualizar(self.subtitulo, self.cargando)
        if desde > hoy_:
            self._listo([])
            return
        self.app.en_segundo_plano(lambda: planilla.calcular(self.db, desde, hasta), self._listo, self._fallo)

    def _fallo(self, error):
        self.cargando.visible = False
        actualizar(self.cargando)
        self.app.aviso(f"No se pudo calcular la pre-planilla: {error}", tipo="error")

    def _listo(self, filas):
        self.filas = filas
        self.cargando.visible = False
        actualizar(self.cargando)
        t = planilla.totales(filas)
        estilo.fijar_kpi(self.kpis["bruto"], self.dinero(t["bruto"], "0.00"),
                         plural(len(filas), "trabajador", "trabajadores"))
        estilo.fijar_kpi(self.kpis["asistencia"], self.dinero(t["desc_faltas"] + t["desc_tardanza"], "0.00"),
                         f"faltas {self.dinero(t['desc_faltas'], '0')} · tardanzas {self.dinero(t['desc_tardanza'], '0')}")
        minutos = sum(f.min_extra_1 + f.min_extra_2 for f in filas)
        estilo.fijar_kpi(self.kpis["extra"], self.dinero(t["pago_extra"], "0.00"), f"{minutos / 60:.1f} horas")
        estilo.fijar_kpi(self.kpis["neto"], self.dinero(t["neto"], "0.00"),
                         f"EsSalud (empleador) {self.dinero(t['essalud'], '0')}")
        actualizar(*self.kpis.values())
        self.pintar()

    def pintar(self):
        texto_ = para_buscar(self.buscar.value or "")
        filas = []
        for f in self.filas:
            e = f.empleado
            if texto_ and texto_ not in para_buscar(f"{e['nombres']} {e['apellidos']} {e['num_doc']} {e['codigo']}"):
                continue
            detalle = f"{self.dinero(f.remuneracion, '')} {config.TIPOS_PAGO.get(f.tipo_pago, '').lower()}".strip()
            persona = celda_persona(e["nombres"], e["apellidos"], detalle if not f.sin_remuneracion else
                                    "Sin remuneración en su ficha")
            otros = f.total_ingresos - f.total_descuentos

            def monto(valor, color=None, extra=""):
                return ft.Column([ft.Text(self.dinero(valor), size=13, color=color,
                                          weight=ft.FontWeight.W_600 if valor else None),
                                  secundario(extra, 11)] if extra else
                                 [ft.Text(self.dinero(valor), size=13, color=color)],
                                 spacing=0, horizontal_alignment=ft.CrossAxisAlignment.END, tight=True)
            filas.append((f, [
                persona if not f.sin_remuneracion else ft.Row([persona, estilo.insignia("Configurar", estilo.AMBAR)],
                                                              spacing=6),
                monto(f.basico),
                monto(-f.desc_faltas if f.desc_faltas else 0, estilo.ROJO, f"{f.faltas} día(s)" if f.faltas else ""),
                monto(-f.desc_tardanza if f.desc_tardanza else 0, estilo.ROJO,
                      f"{f.min_tardanza} min" if f.min_tardanza else ""),
                monto(f.pago_extra, None, f"{(f.min_extra_1 + f.min_extra_2) / 60:.1f} h" if f.pago_extra else ""),
                monto(otros, estilo.ROJO if otros < 0 else None),
                monto(f.bruto),
                monto(-f.aporte_pension if f.aporte_pension else 0, None, f.pension),
                ft.Text(self.dinero(f.neto, "0.00"), size=14, weight=ft.FontWeight.W_700,
                        color=estilo.ROJO if f.neto < 0 else None),
            ]))
        self.tabla.filas(filas)

    # ── Detalle ──

    def detalle(self, fila):
        app = self.app
        e = fila.empleado
        desde, hasta, texto_ = self.periodo()

        def linea(nombre, valor, negativo=False, fuerte=False):
            return ft.Row([ft.Text(nombre, size=13, expand=True, weight=ft.FontWeight.W_600 if fuerte else None),
                           ft.Text(("− " if negativo and valor else "") + self.dinero(valor, "0.00"), size=13,
                                   weight=ft.FontWeight.W_700 if fuerte else None,
                                   color=estilo.ROJO if negativo and valor else None)])
        ingresos = [linea("Remuneración básica", fila.basico)]
        if fila.asignacion:
            ingresos.append(linea("Asignación familiar", fila.asignacion))
        if fila.pago_extra:
            ingresos.append(linea(f"Horas extra ({fila.min_extra_1 / 60:.2f} h al 25 %, "
                                  f"{fila.min_extra_2 / 60:.2f} h al 35 %)", fila.pago_extra))
        ingresos += [linea(c.nombre + (f" · {c.detalle}" if c.detalle else ""), c.monto) for c in fila.ingresos]
        descuentos = []
        if fila.desc_faltas:
            descuentos.append(linea(f"Inasistencias ({fila.faltas} día(s))", fila.desc_faltas, True))
        if fila.desc_tardanza:
            descuentos.append(linea(f"Tardanzas ({fila.min_tardanza} min)", fila.desc_tardanza, True))
        if fila.aporte_pension:
            descuentos.append(linea(f"{fila.pension} ({fila.pct_pension:g} %)", fila.aporte_pension, True))
        descuentos += [linea(c.nombre + (f" · {c.detalle}" if c.detalle else ""), c.monto, True)
                       for c in fila.descuentos]
        movimientos = self.db.movimientos(desde, hasta, e["id"])
        lista_mov = [ft.Row([
            estilo.insignia("Ingreso" if m["tipo"] == "ingreso" else "Descuento",
                            estilo.VERDE if m["tipo"] == "ingreso" else estilo.ROJO),
            ft.Text(f"{m['concepto']} · {self.dinero(m['monto'])}", size=12.5, expand=True),
            secundario(fecha_media(date.fromisoformat(m["fecha"])), 11.5),
            estilo.boton_icono(ft.Icons.DELETE_OUTLINE, "Quitar", accion(self._quitar_movimiento, m, fila), 17)],
            spacing=8) for m in movimientos]
        contenido = ft.Column([
            ft.Row([estilo.avatar(e["nombres"], e["apellidos"], self.db.foto(e["id"]) if e.get("tiene_foto") else None,
                                  44),
                    ft.Column([ft.Text(f"{e['nombres']} {e['apellidos']}", size=16, weight=ft.FontWeight.W_700),
                               secundario(f"{texto_} · {config.TIPOS_PAGO.get(fila.tipo_pago, '')} "
                                          f"{self.dinero(fila.remuneracion, 'sin remuneración')} · valor día "
                                          f"{self.dinero(fila.valor_dia, '—')} · valor hora "
                                          f"{self.dinero(fila.valor_hora, '—')}", 12)], spacing=1, expand=True)],
                   spacing=12),
            *[estilo.insignia(o, estilo.AMBAR, ft.Icons.WARNING_AMBER_ROUNDED) for o in fila.observaciones],
            estilo.etiqueta("Ingresos"), *ingresos,
            estilo.separador(), linea("Total de ingresos", fila.basico + fila.asignacion + fila.pago_extra +
                                      fila.total_ingresos, fuerte=True),
            estilo.etiqueta("Descuentos"), *(descuentos or [secundario("Sin descuentos.", 12.5)]),
            estilo.separador(), linea("NETO A PAGAR", fila.neto, fuerte=True),
            secundario(f"Aporte del empleador (EsSalud): {self.dinero(fila.essalud, '0.00')}", 12),
            estilo.etiqueta("Bonos y descuentos del período"),
            *(lista_mov or [secundario("No hay bonos ni descuentos registrados en el período.", 12.5)]),
        ], spacing=8, tight=True, scroll=ft.ScrollMode.AUTO)
        acciones = [
            boton("Ficha y remuneración", ft.Icons.BADGE_OUTLINED, accion(self._ficha, e), "fantasma"),
            boton("Bono o descuento", ft.Icons.ADD_CARD, accion(lambda: (app.cerrar_dialogo(), self.movimiento(e)))),
            boton("Boleta PDF", ft.Icons.RECEIPT_LONG_OUTLINED, tarea(self._boletas, [fila]), "tonal"),
            boton("Cerrar", on_click=accion(app.cerrar_dialogo), tipo="primario"),
        ]
        app.dialogo("Detalle de remuneración", ft.Container(contenido, height=520), acciones, ancho=640,
                    icono=ft.Icons.PAYMENTS_OUTLINED)

    def _ficha(self, empleado):
        from .personal import FichaEmpleado
        self.app.cerrar_dialogo()
        ficha = FichaEmpleado(self.app, self.db.empleado(empleado["id"]), self.calcular)
        ficha.pestana = "pago"
        ficha.abrir()

    def _quitar_movimiento(self, movimiento, fila):
        self.db.borrar_movimiento(movimiento["id"])
        self.app.evento("movimiento.borrar", f"{movimiento['codigo']}: {movimiento['concepto']} {movimiento['monto']}")
        self.app.cerrar_dialogo()
        self.calcular()
        self.app.aviso("Movimiento quitado", tipo="ok")

    # ── Bono o descuento ──

    def movimiento(self, empleado):
        app = self.app
        desde, hasta, _ = self.periodo()
        hoy_ = app.hoy()
        empleados = self.db.empleados(activos=True)
        selector = ft.Dropdown(
            label="Trabajador *", value=str(empleado["id"]) if empleado else None, editable=True, enable_filter=True,
            options=[ft.DropdownOption(key=str(x["id"]), text=f"{x['apellidos']}, {x['nombres']} ({x['codigo']})")
                     for x in empleados], expand=True, dense=True, text_size=13.5, border_radius=8, menu_height=320)
        tipo = ft.SegmentedButton(segments=[ft.Segment(value="ingreso", label=ft.Text("Ingreso (bono)", size=12.5)),
                                            ft.Segment(value="descuento", label=ft.Text("Descuento", size=12.5))],
                                  selected=["ingreso"], show_selected_icon=False,
                                  style=ft.ButtonStyle(shape=ft.RoundedRectangleBorder(radius=8)))
        concepto = desplegable("Concepto *", [(c, c) for c in config.CONCEPTOS["ingreso"]],
                               config.CONCEPTOS["ingreso"][0], ancho=260)
        moneda = app.ajustes.get("moneda") or "S/"
        monto = campo(f"Monto ({moneda}) *", ancho=160, max_length=12, prefix=f"{moneda} ",
                      input_filter=ft.InputFilter(regex_string=r"^[0-9]*[.,]?[0-9]{0,2}$"))
        fecha = SelectorFecha(lambda: app.page, min(max(hoy_, desde), hasta), etiqueta_="Fecha", ancho=170)
        detalle = campo("Detalle (opcional)", expand=True, max_length=150)
        error = ft.Text("", color=estilo.ROJO, size=12.5, visible=False)

        def cambiar_tipo(_=None):
            opciones = config.CONCEPTOS[tipo.selected[0]]
            concepto.options = [ft.DropdownOption(key=c, text=c) for c in opciones]
            concepto.value = opciones[0]
            actualizar(concepto)
        tipo.on_change = estilo.seguro(cambiar_tipo)

        async def guardar(_=None):
            try:
                valor = round(float((monto.value or "").replace(",", ".")), 2)
            except ValueError:
                valor = 0
            problema = ("Elige al trabajador" if not selector.value else
                        "Escribe un monto mayor que cero" if valor <= 0 else None)
            if problema:
                error.value, error.visible = problema, True
                actualizar(error)
                return
            self.db.guardar_movimiento(int(selector.value), fecha.valor, tipo.selected[0], concepto.value, valor,
                                       (detalle.value or "").strip(), app.usuario["usuario"])
            app.evento("movimiento.crear", f"Trabajador {selector.value}: {tipo.selected[0]} {concepto.value} {valor}")
            app.cerrar_dialogo()
            self.calcular()
            app.aviso("Movimiento registrado", tipo="ok")

        app.dialogo("Bono o descuento", ft.Column([
            secundario("Se suma o se resta en la pre-planilla del período que contiene la fecha (por ejemplo: "
                       "bonificaciones, comisiones, adelantos o préstamos).", 12.5),
            selector, tipo, ft.Row([concepto, monto, fecha.control], spacing=10), detalle, error,
        ], tight=True, spacing=14), [
            boton("Cancelar", on_click=accion(app.cerrar_dialogo), tipo="fantasma"),
            boton("Guardar", ft.Icons.CHECK, guardar, "primario")], ancho=640, icono=ft.Icons.ADD_CARD)

    # ── Exportar ──

    async def _exportar(self, formato):
        if not self.filas:
            self.app.aviso("No hay datos en el período", tipo="aviso")
            return
        desde, hasta, texto_ = self.periodo()
        ruta = await self.app.guardar_como(f"Guardar pre-planilla ({formato.upper()})",
                                           f"{nombre_archivo('Preplanilla ' + texto_)}.{formato}", [formato])
        if not ruta:
            return
        reporte = planilla.reporte(self.filas, texto_, desde, hasta)
        empresa, logo, usuario = self.app.ajustes, self.app.logo(), self.app.usuario["usuario"]

        def listo(_):
            self.app.evento("planilla.exportar", f"{texto_} → {formato.upper()}")
            self.app.aviso("Pre-planilla guardada", tipo="ok", accion_texto="Abrir",
                           al_accion=lambda: abrir_con_sistema(ruta), duracion=7000)
        self.app.en_segundo_plano(lambda: exportar.exportar(reporte, formato, ruta, empresa, logo, usuario), listo)

    async def _boletas(self, filas):
        filas = filas or [f for f in self.filas if not f.sin_remuneracion]
        if not filas:
            self.app.aviso("No hay trabajadores con remuneración en el período", tipo="aviso")
            return
        _, _, texto_ = self.periodo()
        nombre = (f"Boleta {filas[0].empleado['apellidos']} {texto_}" if len(filas) == 1 else f"Boletas {texto_}")
        ruta = await self.app.guardar_como("Guardar boletas (PDF)", f"{nombre_archivo(nombre)}.pdf", ["pdf"])
        if not ruta:
            return
        empresa, logo, usuario = self.app.ajustes, self.app.logo(), self.app.usuario["usuario"]

        def listo(_):
            self.app.evento("planilla.boletas", f"{texto_}: {len(filas)} boleta(s)")
            self.app.aviso(f"{plural(len(filas), 'boleta guardada', 'boletas guardadas')}", tipo="ok",
                           accion_texto="Abrir", al_accion=lambda: abrir_con_sistema(ruta), duracion=7000)
        self.app.en_segundo_plano(lambda: boletas.boletas_pdf(filas, ruta, empresa, logo, texto_, usuario), listo)
