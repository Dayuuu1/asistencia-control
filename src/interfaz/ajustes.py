"""Ajustes: empresa y marca, lector, marcación, cálculo, usuarios, respaldos y seguridad."""

import os
import re

import flet as ft

from nucleo import config, lectores, respaldo
from nucleo.basedatos import DatoDuplicado
from nucleo.seguridad import problema_contrasena
from nucleo.utils import abrir_con_sistema, ahora, fh_desde, formatear_bytes, plural

from . import estilo
from .bienvenida import SelectorColor
from .estilo import (Marca, accion, actualizar, boton, campo, con_evento, desplegable, fila_ajuste, grupo, secundario,
                     tarea)
from .medios import png_huella, preparar_logo

APARTADOS = [
    ("empresa", "Empresa y marca", ft.Icons.BUSINESS_OUTLINED),
    ("lector", "Lector de huellas", ft.Icons.FINGERPRINT),
    ("marcacion", "Marcación", ft.Icons.TOUCH_APP_OUTLINED),
    ("calculo", "Cálculo de asistencia", ft.Icons.CALCULATE_OUTLINED),
    ("remuneraciones", "Remuneraciones", ft.Icons.PAYMENTS_OUTLINED),
    ("usuarios", "Usuarios y roles", ft.Icons.MANAGE_ACCOUNTS_OUTLINED),
    ("respaldo", "Respaldo y migración", ft.Icons.BACKUP_OUTLINED),
    ("seguridad", "Seguridad y auditoría", ft.Icons.SHIELD_OUTLINED),
    ("acerca", "Acerca de", ft.Icons.INFO_OUTLINE),
]


class Ajustes:
    def __init__(self, app):
        self.app = app
        self.db = app.db
        self.apartado = "empresa"
        self.menu = ft.Column(spacing=2)
        self.cuerpo = ft.Container(expand=True)
        self.control = ft.Container(ft.Column([
            estilo.encabezado("Ajustes", "Los cambios quedan registrados en la bitácora"),
            ft.Row([ft.Container(self.menu, width=230), ft.Container(self.cuerpo, expand=True)], spacing=20,
                   expand=True, vertical_alignment=ft.CrossAxisAlignment.START),
        ], spacing=16, expand=True), padding=ft.Padding.symmetric(horizontal=28, vertical=24), expand=True)

    def al_mostrar(self):
        self.mostrar(self.apartado)

    def mostrar(self, clave):
        self.apartado = clave
        self.menu.controls = []
        for k, texto_, icono in APARTADOS:
            activo = k == clave
            self.menu.controls.append(ft.Container(
                ft.Row([ft.Icon(icono, size=19, color=Marca.primario if activo else ft.Colors.ON_SURFACE_VARIANT),
                        ft.Text(texto_, size=13.5, weight=ft.FontWeight.W_600 if activo else None)], spacing=12),
                padding=ft.Padding.symmetric(horizontal=12, vertical=10), border_radius=9, ink=True,
                bgcolor=estilo.suave(Marca.primario, 0.10) if activo else None, on_click=accion(self.mostrar, k)))
        constructor = getattr(self, f"_{clave}")
        self.cuerpo.content = ft.Column([constructor()], scroll=ft.ScrollMode.AUTO, expand=True)
        actualizar(self.menu, self.cuerpo)

    def _guardar(self, **cambios):
        self.db.guardar_ajustes(**cambios)
        self.app.recargar_ajustes()
        claves = ", ".join(k for k in cambios if "clave" not in k)
        self.app.evento("ajustes.cambiar", claves)

    def _interruptor(self, clave, al_cambiar=None):
        async def cambiar(e):
            self._guardar(**{clave: bool(e.control.value)})
            if al_cambiar:
                al_cambiar(bool(e.control.value))
        return ft.Switch(value=bool(self.app.ajustes.get(clave)), on_change=cambiar)

    def _numero(self, clave, opciones, sufijo=""):
        async def cambiar(e):
            self._guardar(**{clave: int(e.control.value)})
        return desplegable(None, [(v, f"{v}{sufijo}") for v in opciones], self.app.ajustes.get(clave),
                           on_change=cambiar, ancho=150)

    # ── Empresa ──

    def _empresa(self):
        aj = self.app.ajustes
        nombre = campo("Nombre de la empresa *", aj.get("empresa_nombre"), expand=True, max_length=80)
        ruc = campo("RUC", aj.get("empresa_ruc"), ancho=180, max_length=11, counter="",
                    input_filter=ft.NumbersOnlyInputFilter())
        direccion = campo("Dirección", aj.get("empresa_direccion"), expand=True, max_length=120)
        lema = campo("Texto bajo el nombre en la pantalla de marcación", aj.get("empresa_lema"), expand=True,
                     max_length=80, hint_text="Ej.: Control de asistencia · Sede central")
        color = SelectorColor(aj.get("color_primario"), lambda _: None)
        tema = ft.SegmentedButton(segments=[ft.Segment(value="light", label=ft.Text("Claro")),
                                            ft.Segment(value="dark", label=ft.Text("Oscuro"))],
                                  selected=[aj.get("tema") or "light"], show_selected_icon=False)
        logo_actual = {"datos": self.app.logo(), "cambio": False}
        vista_logo = ft.Container(width=96, height=96, border_radius=16, bgcolor=ft.Colors.SURFACE_CONTAINER,
                                  alignment=ft.Alignment.CENTER, padding=8)

        def pintar_logo():
            vista_logo.content = ft.Image(src=logo_actual["datos"], fit=ft.BoxFit.CONTAIN) if logo_actual["datos"] \
                else ft.Icon(ft.Icons.IMAGE_OUTLINED, color=ft.Colors.ON_SURFACE_VARIANT, size=36)
            actualizar(vista_logo)
        pintar_logo()

        async def elegir():
            ruta = await self.app.elegir_archivo("Logo de la empresa", ["png", "jpg", "jpeg", "webp", "bmp"])
            if ruta:
                try:
                    logo_actual.update(datos=preparar_logo(ruta), cambio=True)
                except Exception as e:
                    self.app.aviso(f"No se pudo leer la imagen: {e}", tipo="error")
                    return
                pintar_logo()

        def quitar():
            logo_actual.update(datos=None, cambio=True)
            pintar_logo()

        async def guardar(_=None):
            if len((nombre.value or "").strip()) < 2:
                self.app.aviso("Escribe el nombre de la empresa", tipo="aviso")
                return
            if ruc.value and not re.fullmatch(r"(10|15|17|20)\d{9}", ruc.value):
                self.app.aviso("El RUC debe tener 11 dígitos y empezar con 10, 15, 17 o 20", tipo="aviso")
                return
            self._guardar(empresa_nombre=nombre.value.strip(), empresa_ruc=(ruc.value or "").strip(),
                          empresa_direccion=(direccion.value or "").strip(), empresa_lema=(lema.value or "").strip(),
                          color_primario=color.valor, tema=(tema.selected or ["light"])[0])
            if logo_actual["cambio"]:
                self.db.guardar_archivo("logo", logo_actual["datos"], "image/png")
            self.app.aplicar_marca()
            self.app.aviso("Datos de la empresa guardados", tipo="ok")

        return ft.Column([
            estilo.tarjeta(ft.Column([
                ft.Text("Datos de la empresa", size=15, weight=ft.FontWeight.W_700),
                secundario("Aparecen en la pantalla de marcación, en el título de la ventana y en el encabezado de "
                           "los reportes (el RUC es obligatorio en el registro de asistencia del D.S. 004-2006-TR).",
                           12.5),
                ft.Row([nombre, ruc], spacing=10), direccion, lema,
            ], spacing=14)),
            estilo.tarjeta(ft.Column([
                ft.Text("Marca", size=15, weight=ft.FontWeight.W_700),
                ft.Row([vista_logo, ft.Column([
                    ft.Row([boton("Cambiar logo…", ft.Icons.UPLOAD_OUTLINED, tarea(elegir)),
                            boton("Quitar", on_click=accion(quitar), tipo="fantasma")], spacing=6),
                    secundario("PNG con fondo transparente se ve mejor. Se guarda dentro de la base de datos (viaja "
                               "con los respaldos).", 12)], spacing=6, expand=True)], spacing=16),
                estilo.etiqueta("Color principal"), color.control,
                estilo.etiqueta("Tema del panel de administración"), tema,
            ], spacing=12)),
            ft.Row([boton("Guardar cambios", ft.Icons.SAVE_OUTLINED, guardar, "primario")],
                   alignment=ft.MainAxisAlignment.END),
            self._tarjeta_areas(),
        ], spacing=14)

    # ── Áreas ──

    def _tarjeta_areas(self):
        areas = self.db.areas()
        filas = [ft.Container(ft.Row([
            ft.Icon(ft.Icons.CORPORATE_FARE, size=18, color=ft.Colors.ON_SURFACE_VARIANT),
            ft.Text(a["nombre"], size=13.5, weight=ft.FontWeight.W_600, expand=True),
            estilo.insignia(plural(a["personas"], "persona"), estilo.GRIS),
            estilo.boton_icono(ft.Icons.EDIT_OUTLINED, "Renombrar", accion(self._renombrar_area, a), 17),
            estilo.boton_icono(ft.Icons.DELETE_OUTLINE, "Eliminar", accion(self._borrar_area, a), 17),
        ], spacing=10), padding=ft.Padding.symmetric(horizontal=12, vertical=4), border_radius=10,
            border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT)) for a in areas]
        return estilo.tarjeta(ft.Column([
            ft.Row([ft.Column([ft.Text("Áreas de la empresa", size=15, weight=ft.FontWeight.W_700),
                               secundario("Se eligen en la ficha de cada trabajador y sirven para filtrar la "
                                          "asistencia y los reportes.", 12.5)], spacing=2, expand=True),
                    boton("Nueva área", ft.Icons.ADD, accion(self._nueva_area), "tonal")], spacing=10),
            *(filas or [secundario("Todavía no hay áreas. Agrégalas aquí o desde la ficha del trabajador.", 12.5)]),
        ], spacing=8))

    def _nueva_area(self):
        from .personal import dialogo_nueva_area
        dialogo_nueva_area(self.app, lambda _: self.mostrar("empresa"))

    def _renombrar_area(self, area):
        app = self.app
        nombre = campo("Nombre del área *", area["nombre"], autofocus=True, max_length=60)

        async def guardar(_=None):
            valor = " ".join((nombre.value or "").split())
            if len(valor) < 2:
                nombre.error = "Escribe el nombre del área"
                actualizar(nombre)
                return
            try:
                self.db.renombrar_area(area["id"], valor)
            except DatoDuplicado as e:
                nombre.error = str(e)
                actualizar(nombre)
                return
            app.evento("area.renombrar", f"{area['nombre']} → {valor}")
            app.cerrar_dialogo()
            self.mostrar("empresa")
        nombre.on_submit = tarea(guardar)
        app.dialogo("Renombrar área", ft.Column([nombre], tight=True), [
            boton("Cancelar", on_click=accion(app.cerrar_dialogo), tipo="fantasma"),
            boton("Guardar", ft.Icons.CHECK, guardar, "primario")], ancho=380, icono=ft.Icons.CORPORATE_FARE)

    def _borrar_area(self, area):
        def borrar():
            self.db.borrar_area(area["id"])
            self.app.evento("area.borrar", area["nombre"])
            self.mostrar("empresa")
        texto_ = (f"{plural(area['personas'], 'trabajador activo queda', 'trabajadores activos quedan')} sin área "
                  "(su historial no cambia)." if area["personas"] else "Ningún trabajador activo está en esta área.")
        self.app.confirmar(f"¿Eliminar «{area['nombre']}»?", texto_, "Eliminar", borrar, icono=ft.Icons.DELETE_OUTLINE)

    # ── Lector ──

    def _lector(self):
        aj = self.app.ajustes
        self.lector_estado = ft.Container()
        self._pintar_estado_lector()
        grupo_drivers = ft.RadioGroup(value=aj.get("lector_driver"), content=ft.Column(spacing=8),
                                      on_change=con_evento(self._cambiar_driver))
        for driver_id, nombre, modelos, disponible, motivo in lectores.lista():
            grupo_drivers.content.controls.append(ft.Container(ft.Row([
                ft.Radio(value=driver_id),
                ft.Column([ft.Row([ft.Text(nombre, size=13.5, weight=ft.FontWeight.W_600),
                                   estilo.insignia("SDK instalado" if disponible else "SDK no encontrado",
                                                   estilo.VERDE if disponible else estilo.AMBAR)], spacing=8),
                           secundario(modelos if disponible else f"{modelos}. {motivo}", 12)], spacing=2, expand=True),
            ], spacing=10), padding=10, border_radius=10, border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT)))
        return ft.Column([
            self.lector_estado,
            estilo.tarjeta(ft.Column([
                ft.Text("Tipo de lector", size=15, weight=ft.FontWeight.W_700),
                secundario("Cada marca usa su propio SDK y formato de huella: al cambiar de marca hay que volver a "
                           "registrar las huellas con el lector nuevo (las anteriores se conservan). Para agregar otra "
                           "marca, ver docs/LECTORES.md.", 12.5),
                grupo_drivers])),
            grupo([
                fila_ajuste(ft.Icons.VOLUME_UP_OUTLINED, "Sonido del lector", "Pitido al marcar (si el modelo lo tiene)",
                            self._interruptor("lector_sonido", self._senales)),
                fila_ajuste(ft.Icons.LIGHTBULB_OUTLINE, "Luces del lector", "Verde al reconocer, roja al rechazar",
                            self._interruptor("lector_luces", self._senales)),
            ]),
        ], spacing=14)

    def _pintar_estado_lector(self):
        servicio = self.app.servicio
        listo = servicio.estado == "listo"
        info = servicio.info
        color = estilo.VERDE if listo else estilo.AMBAR if servicio.estado == "conectando" else estilo.ROJO
        detalles = []
        if info:
            detalles = [f"Modelo: {info.modelo}", f"Fabricante: {info.fabricante}", f"N.° de serie: {info.serie or '—'}",
                        f"Imagen: {info.ancho}×{info.alto} px, {info.dpi} ppp"]
        detalles.append(f"Huellas cargadas en memoria: {servicio.huellas_cargadas()}")
        self.lector_estado.content = estilo.tarjeta(ft.Row([
            estilo.icono_caja(ft.Icons.USB if listo else ft.Icons.USB_OFF, color, 52),
            ft.Column([ft.Text({"listo": "Lector conectado", "conectando": "Conectando…"}.get(
                servicio.estado, "Lector desconectado"), size=16, weight=ft.FontWeight.W_700),
                secundario(servicio.mensaje if not listo else " · ".join(detalles[:2]), 12.5),
                *[secundario(d, 12) for d in (detalles[2:] if listo else detalles[-1:])]], spacing=2, expand=True),
            ft.Column([boton("Probar lectura", ft.Icons.TOUCH_APP_OUTLINED, accion(self._probar), "tonal",
                             disabled=not listo),
                       boton("Reconectar", ft.Icons.REFRESH, accion(self._reconectar), tipo="fantasma")], spacing=6),
        ], spacing=16))
        actualizar(self.lector_estado)

    def actualizar_lector(self):
        if self.apartado == "lector" and hasattr(self, "lector_estado"):
            self._pintar_estado_lector()

    def _senales(self, _):
        self.app.servicio.configurar_senales(bool(self.app.ajustes.get("lector_sonido")),
                                             bool(self.app.ajustes.get("lector_luces")))

    def _cambiar_driver(self, e):
        driver = e.control.value
        self._guardar(lector_driver=driver)
        self.app.evento("lector.cambiar", driver)
        self.app.servicio.iniciar(driver)
        self.app.aviso(f"Lector cambiado a {lectores.DRIVERS[driver].NOMBRE}", tipo="ok")
        self.mostrar("lector")

    def _reconectar(self):
        self.app.servicio.iniciar()
        self.app.aviso("Reconectando con el lector…", tipo="info")

    def _probar(self):
        app, servicio = self.app, self.app.servicio
        imagen = ft.Container(width=200, height=240, border_radius=12, bgcolor=ft.Colors.SURFACE_CONTAINER_LOW,
                              alignment=ft.Alignment.CENTER,
                              content=ft.Icon(ft.Icons.FINGERPRINT, size=90, color=ft.Colors.OUTLINE))
        resultado = ft.Text("Ponga un dedo en el lector…", size=14, weight=ft.FontWeight.W_600,
                            text_align=ft.TextAlign.CENTER)

        def procesar(captura):
            png = png_huella(captura.imagen, captura.ancho, captura.alto)
            if png:
                imagen.content = ft.Image(src=png, fit=ft.BoxFit.CONTAIN, width=190, height=230)
            encontrado = servicio.identificar(captura.plantilla)
            if encontrado:
                e = self.db.empleado(encontrado[0])
                resultado.value = f"Reconocida: {e['nombres']} {e['apellidos']} (puntuación {encontrado[2]})"
                resultado.color = estilo.VERDE
            else:
                resultado.value = "Lectura correcta, pero la huella no está registrada"
                resultado.color = estilo.AMBAR
            servicio.senal(bool(encontrado))
            actualizar(imagen, resultado)

        anterior = servicio.consumir(lambda c: app.despachar(procesar, c))

        def cerrar():
            servicio.consumir(anterior or app._procesar_captura)
            app.cerrar_dialogo()
        controles = [imagen, resultado, secundario("Esta prueba no registra marcaciones.", 12)]
        if servicio.es_simulado:
            controles.append(boton("Simular dedo", ft.Icons.TOUCH_APP_OUTLINED, accion(servicio.poner_dedo, None)))
        app.dialogo("Probar lectura", ft.Column(controles, horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                                                spacing=12, tight=True),
                    [boton("Cerrar", on_click=accion(cerrar), tipo="primario")], ancho=380,
                    icono=ft.Icons.TOUCH_APP_OUTLINED)

    # ── Marcación ──

    def _marcacion(self):
        async def iniciar_en(e):
            self._guardar(iniciar_en=e.control.selected[0])
        return ft.Column([grupo([
            fila_ajuste(ft.Icons.TIMER_OUTLINED, "Ignorar marcas repetidas",
                        "Si la misma persona vuelve a marcar dentro de este tiempo, no se registra otra vez",
                        self._numero("anti_rebote_min", [1, 2, 3, 5, 10, 15], " min")),
            fila_ajuste(ft.Icons.MESSAGE_OUTLINED, "Duración del mensaje de confirmación", None,
                        self._numero("mensaje_segundos", [2, 3, 4, 5, 6, 8], " s")),
            fila_ajuste(ft.Icons.DIALPAD, "Permitir marcar con DNI y PIN",
                        "Solo para quienes tengan un PIN asignado (huellas difíciles de leer)",
                        self._interruptor("permitir_pin", lambda _: self._reiniciar_kiosco())),
            fila_ajuste(ft.Icons.ACCOUNT_CIRCLE_OUTLINED, "Mostrar la foto al marcar", None,
                        self._interruptor("mostrar_foto")),
            fila_ajuste(ft.Icons.LIST_ALT, "Mostrar las últimas marcaciones", "Columna derecha del modo marcación",
                        self._interruptor("mostrar_lista_kiosco", lambda _: self._reiniciar_kiosco())),
            fila_ajuste(ft.Icons.FULLSCREEN, "Modo marcación a pantalla completa",
                        "Recomendado en un equipo dedicado: el personal no ve el escritorio",
                        self._interruptor("kiosco_pantalla_completa")),
            fila_ajuste(ft.Icons.START, "Al abrir el programa", None, ft.SegmentedButton(
                segments=[ft.Segment(value="kiosco", label=ft.Text("Modo marcación", size=12.5)),
                          ft.Segment(value="administracion", label=ft.Text("Iniciar sesión", size=12.5))],
                selected=[self.app.ajustes.get("iniciar_en") or "kiosco"], show_selected_icon=False,
                on_change=iniciar_en)),
        ])], spacing=14)

    def _reiniciar_kiosco(self):
        self.app._kiosco = None

    # ── Cálculo ──

    def _decimal(self, clave, ancho=120, sufijo=""):
        """Campo numérico que se guarda al salir de él (o con Enter) si el valor es válido."""
        valor = self.app.ajustes.get(clave)
        control = campo(None, f"{float(valor):g}" if valor not in (None, "") else "", ancho=ancho, max_length=10,
                        input_filter=ft.InputFilter(regex_string=r"^[0-9]*[.,]?[0-9]{0,3}$"), suffix=sufijo or None,
                        text_align=ft.TextAlign.RIGHT)

        async def guardar(_=None):
            try:
                numero = round(float((control.value or "").replace(",", ".")), 3)
            except ValueError:
                control.error = "Número no válido"
                actualizar(control)
                return
            control.error = None
            actualizar(control)
            if numero != float(self.app.ajustes.get(clave) or 0):
                self._guardar(**{clave: numero})
                self.app.aviso("Guardado", tipo="ok", duracion=1500)
        control.on_blur = guardar
        control.on_submit = guardar
        return control

    def _remuneraciones(self):
        aj = self.app.ajustes

        async def moneda(e):
            texto_ = (e.control.value or "").strip()[:4] or "S/"
            self._guardar(moneda=texto_)
        campo_moneda = campo(None, aj.get("moneda") or "S/", ancho=90, max_length=4, on_blur=moneda,
                             text_align=ft.TextAlign.CENTER)
        return ft.Column([
            estilo.tarjeta(ft.Row([
                ft.Icon(ft.Icons.INFO_OUTLINE, color=Marca.acento_claro),
                secundario("La pre-planilla es un cálculo referencial a partir de la asistencia para preparar la "
                           "planilla. Verifica estos valores cuando cambien (RMV, tasas de la AFP); no reemplaza la "
                           "planilla electrónica (PLAME).", 12.5, expand=True)], spacing=12), padding=14),
            grupo([
                fila_ajuste(ft.Icons.PAYMENTS_OUTLINED, "Moneda", "Símbolo que se muestra en montos y boletas",
                            campo_moneda),
                fila_ajuste(ft.Icons.FAMILY_RESTROOM, "Remuneración mínima vital (RMV)",
                            "La asignación familiar es el 10 % de este monto", self._decimal("rmv", 130)),
                fila_ajuste(ft.Icons.ACCOUNT_BALANCE_OUTLINED, "Aporte ONP", "Porcentaje sobre la remuneración bruta",
                            self._decimal("pct_onp", 110, "%")),
                fila_ajuste(ft.Icons.ACCOUNT_BALANCE_OUTLINED, "Aporte AFP",
                            "Aporte obligatorio + prima de seguro (+ comisión, según la AFP)",
                            self._decimal("pct_afp", 110, "%")),
                fila_ajuste(ft.Icons.LOCAL_HOSPITAL_OUTLINED, "EsSalud (empleador)", "Se informa; no se descuenta",
                            self._decimal("pct_essalud", 110, "%")),
            ]),
            grupo([
                fila_ajuste(ft.Icons.EVENT_BUSY, "Descontar las faltas", "Un día de remuneración por cada falta "
                            "injustificada o licencia sin goce", self._interruptor("descontar_faltas")),
                fila_ajuste(ft.Icons.TIMER_OUTLINED, "Descontar las tardanzas",
                            "Los minutos de tardanza al valor minuto del día", self._interruptor("descontar_tardanzas")),
                fila_ajuste(ft.Icons.MORE_TIME, "Pagar horas extra", "Desde el mínimo de Ajustes › Cálculo",
                            self._interruptor("pagar_horas_extra")),
                fila_ajuste(ft.Icons.TRENDING_UP, "Recargo de las dos primeras horas extra del día",
                            "D.S. 007-2002-TR: no menos de 25 %", self._decimal("recargo_he_1", 110, "%")),
                fila_ajuste(ft.Icons.TRENDING_UP, "Recargo desde la tercera hora extra",
                            "D.S. 007-2002-TR: no menos de 35 %", self._decimal("recargo_he_2", 110, "%")),
            ]),
        ], spacing=14)

    def _calculo(self):
        async def tardanza(e):
            self._guardar(tardanza_desde=e.control.selected[0])
        return ft.Column([grupo([
            fila_ajuste(ft.Icons.TIMER_OUTLINED, "Contar la tardanza desde",
                        "Ej.: entrada 08:00, tolerancia 10 min, llega 08:15 → 15 min (hora programada) o 5 min "
                        "(fin de la tolerancia)", ft.SegmentedButton(
                            segments=[ft.Segment(value="entrada", label=ft.Text("Hora programada", size=12.5)),
                                      ft.Segment(value="tolerancia", label=ft.Text("Fin de la tolerancia", size=12.5))],
                            selected=[self.app.ajustes.get("tardanza_desde") or "entrada"], show_selected_icon=False,
                            on_change=tardanza)),
            fila_ajuste(ft.Icons.RESTAURANT_OUTLINED, "Descontar el refrigerio no marcado",
                        "Si no marcó salida y retorno del refrigerio, se descuenta el tiempo programado",
                        self._interruptor("descontar_refrigerio")),
            fila_ajuste(ft.Icons.MORE_TIME, "Mínimo para contar horas extra",
                        "El sobretiempo menor a este valor no se cuenta",
                        self._numero("minimo_horas_extra", [0, 10, 15, 30, 45, 60], " min")),
        ]), secundario("Los cambios se aplican a todos los cálculos y reportes, también a fechas pasadas: las "
                       "marcaciones nunca se modifican.", 12.5)], spacing=14)

    # ── Usuarios ──

    def _usuarios(self):
        filas = []
        for u in self.db.usuarios():
            bloqueado = u["bloqueado_hasta"] and fh_desde(u["bloqueado_hasta"]) > ahora()
            estado = estilo.insignia("Bloqueado" if bloqueado else "Activa" if u["activo"] else "Desactivada",
                                     estilo.ROJO if bloqueado else estilo.VERDE if u["activo"] else estilo.GRIS)
            filas.append(fila_ajuste(
                ft.Icons.PERSON_OUTLINE, f"{u['nombre']} ({u['usuario']})",
                f"{config.ROLES[u['rol']][0]} · Último acceso: "
                f"{fh_desde(u['ultimo_acceso']).strftime('%d/%m/%Y %H:%M') if u['ultimo_acceso'] else 'nunca'}",
                ft.Row([estado, estilo.boton_icono(ft.Icons.EDIT_OUTLINED, "Editar", accion(self._editar_usuario, u)),
                        estilo.boton_icono(ft.Icons.PASSWORD, "Restablecer contraseña",
                                           accion(self._restablecer, u))], spacing=4, tight=True)))
        roles = [ft.Row([estilo.insignia(nombre, Marca.primario), secundario(texto_, 12.5)], spacing=10)
                 for nombre, texto_ in config.ROLES.values()]
        return ft.Column([
            ft.Row([ft.Text("Cuentas", size=15, weight=ft.FontWeight.W_700), ft.Container(expand=True),
                    boton("Nueva cuenta", ft.Icons.PERSON_ADD_ALT, accion(self._editar_usuario, None), "primario")]),
            grupo(filas), estilo.tarjeta(ft.Column([estilo.etiqueta("Roles"), *roles], spacing=8)),
        ], spacing=14)

    def _editar_usuario(self, u):
        app = self.app
        nuevo = u is None
        usuario = campo("Usuario *", u["usuario"] if u else "", disabled=not nuevo, max_length=30,
                        input_filter=ft.InputFilter(regex_string=r"^[A-Za-z0-9._-]*$"))
        nombre = campo("Nombre completo *", u["nombre"] if u else "", max_length=80)
        rol = desplegable("Rol", [(k, v[0]) for k, v in config.ROLES.items()], u["rol"] if u else "rrhh")
        clave = campo("Contraseña *", contrasena=True) if nuevo else None
        activo = ft.Switch(label="Cuenta activa", value=bool(u["activo"]) if u else True)
        error = ft.Text("", color=estilo.ROJO, size=12.5, visible=False)

        async def guardar(_=None):
            problema = None
            if len((usuario.value or "").strip()) < 3:
                problema = "El usuario debe tener al menos 3 caracteres"
            elif len((nombre.value or "").strip()) < 3:
                problema = "Escribe el nombre"
            elif nuevo:
                problema = problema_contrasena(clave.value or "", usuario.value or "")
            elif u["rol"] == "admin" and (rol.value != "admin" or not activo.value) and \
                    self.db.administradores_activos() <= 1:
                problema = "Debe quedar al menos un administrador activo"
            elif u["id"] == app.usuario["id"] and not activo.value:
                problema = "No puedes desactivar tu propia cuenta"
            if problema:
                error.value, error.visible = problema, True
                actualizar(error)
                return
            try:
                if nuevo:
                    self.db.crear_usuario(usuario.value.strip(), nombre.value.strip(), rol.value, clave.value)
                    app.evento("usuario.crear", f"{usuario.value.strip()} ({rol.value})")
                else:
                    self.db.actualizar_usuario(u["id"], nombre.value.strip(), rol.value, activo.value)
                    app.evento("usuario.editar", f"{u['usuario']}: rol {rol.value}, activa {activo.value}")
            except DatoDuplicado as e:
                error.value, error.visible = str(e), True
                actualizar(error)
                return
            app.cerrar_dialogo()
            self.mostrar("usuarios")
        controles = [usuario, nombre, rol] + ([clave] if clave else [activo]) + [error]
        app.dialogo("Nueva cuenta" if nuevo else "Editar cuenta", ft.Column(controles, tight=True, spacing=14), [
            boton("Cancelar", on_click=accion(app.cerrar_dialogo), tipo="fantasma"),
            boton("Guardar", ft.Icons.CHECK, guardar, "primario")], ancho=420, icono=ft.Icons.MANAGE_ACCOUNTS_OUTLINED)

    def _restablecer(self, u):
        from .acceso import dialogo_cambiar_contrasena
        dialogo_cambiar_contrasena(self.app, u, propia=u["id"] == self.app.usuario["id"])

    # ── Respaldo ──

    def _respaldo(self):
        aj = self.app.ajustes
        resumen = self.db.resumen()
        filas = resumen["filas"]
        ultimo_local = aj.get("respaldo_ultimo")
        ultimo_externo = aj.get("respaldo_externo_ultimo")
        carpeta = aj.get("respaldo_carpeta")
        return ft.Column([
            estilo.tarjeta(ft.Column([
                ft.Row([estilo.icono_caja(ft.Icons.MOVE_UP, Marca.primario, 40),
                        ft.Column([ft.Text("Migrar a otra PC o guardar una copia", size=15, weight=ft.FontWeight.W_700),
                                   secundario("Exporta un archivo .hcbak cifrado con contraseña (AES-256-GCM). En la "
                                              "otra PC, instala el programa y usa «Restaurar». Incluye personal, "
                                              "huellas, horarios, marcaciones, usuarios, ajustes y logo.", 12.5)],
                                  spacing=2, expand=True)], spacing=14),
                ft.Row([boton("Exportar respaldo…", ft.Icons.FILE_UPLOAD_OUTLINED, accion(self._exportar), "primario"),
                        boton("Restaurar desde archivo…", ft.Icons.RESTORE, tarea(self._restaurar))], spacing=8),
                secundario(f"Contenido actual: {plural(filas['empleados'], 'trabajador', 'trabajadores')}, "
                           f"{plural(filas['huellas'], 'huella')}, {plural(filas['marcaciones'], 'marcación', 'marcaciones')} · "
                           f"{formatear_bytes(resumen['tamano'])}", 12),
            ], spacing=14)),
            estilo.tarjeta(ft.Column([
                ft.Text("Respaldo automático externo", size=15, weight=ft.FontWeight.W_700),
                secundario("Una copia cifrada por día en una USB, disco externo o carpeta de red (se guardan las "
                           "últimas 30). Si la PC se daña, con ese archivo y su contraseña recuperas todo.", 12.5),
                fila_ajuste(ft.Icons.FOLDER_OUTLINED, "Carpeta", carpeta or "Sin configurar", ft.Row([
                    boton("Elegir…", on_click=tarea(self._carpeta_respaldo)),
                    boton("Quitar", on_click=accion(self._quitar_respaldo), tipo="fantasma") if carpeta else
                    ft.Container()], spacing=4, tight=True)),
                secundario(f"Último: {fh_desde(ultimo_externo).strftime('%d/%m/%Y %H:%M') if ultimo_externo else 'nunca'}",
                           12),
            ], spacing=10)),
            grupo([
                fila_ajuste(ft.Icons.HISTORY, "Copias diarias dentro de este equipo",
                            f"Protegen contra daños del archivo (se guardan 14). Última: "
                            f"{fh_desde(ultimo_local).strftime('%d/%m/%Y %H:%M') if ultimo_local else 'nunca'}",
                            self._interruptor("respaldo_local")),
                fila_ajuste(ft.Icons.FOLDER_OPEN_OUTLINED, "Carpeta de datos del programa", config.DATOS_DIR,
                            boton("Abrir", on_click=accion(abrir_con_sistema, config.DATOS_DIR), tipo="fantasma")),
            ]),
        ], spacing=14)

    def _pedir_contrasena_respaldo(self, titulo, al_aceptar, confirmar=True, texto_=None):
        app = self.app
        clave = campo("Contraseña del respaldo", contrasena=True, autofocus=True)
        repetir = campo("Repítela", contrasena=True) if confirmar else None
        error = ft.Text("", color=estilo.ROJO, size=12.5, visible=False)

        async def aceptar(_=None):
            if confirmar and (problema := problema_contrasena(clave.value or "")):
                error.value, error.visible = problema, True
            elif confirmar and clave.value != repetir.value:
                error.value, error.visible = "Las contraseñas no coinciden", True
            elif not clave.value:
                error.value, error.visible = "Escribe la contraseña", True
            else:
                app.cerrar_dialogo()
                al_aceptar(clave.value)
                return
            actualizar(error)
        controles = [secundario(texto_ or "Guárdala en un lugar seguro: sin ella el respaldo no se puede abrir "
                                          "(ni nosotros podemos recuperarla).", 12.5), clave]
        if repetir:
            controles.append(repetir)
        controles.append(error)
        app.dialogo(titulo, ft.Column(controles, tight=True, spacing=12), [
            boton("Cancelar", on_click=accion(app.cerrar_dialogo), tipo="fantasma"),
            boton("Continuar", ft.Icons.ARROW_FORWARD, aceptar, "primario")], ancho=420, icono=ft.Icons.KEY)

    def _exportar(self):
        async def con_clave(clave):
            ruta = await self.app.guardar_como("Guardar respaldo", respaldo.nombre_respaldo(
                self.app.ajustes.get("empresa_nombre")), ["hcbak"])
            if not ruta:
                return
            usuario = self.app.usuario["usuario"]

            def listo(manifiesto):
                self.app.evento("respaldo.exportar", os.path.basename(ruta))
                self.app.aviso(f"Respaldo guardado ({plural(manifiesto['filas']['marcaciones'], 'marcación', 'marcaciones')})",
                               tipo="ok", accion_texto="Ver", al_accion=lambda: abrir_con_sistema(os.path.dirname(ruta)),
                               duracion=7000)
            self.app.aviso("Creando el respaldo…", tipo="info", duracion=2000)
            self.app.en_segundo_plano(lambda: respaldo.exportar(self.db, self.app.boveda, ruta, clave, usuario), listo)
        self._pedir_contrasena_respaldo("Contraseña del respaldo",
                                        lambda clave: self.app.page.run_task(con_clave, clave))

    async def _restaurar(self):
        ruta = await self.app.elegir_archivo("Elige el respaldo", ["hcbak"])
        if not ruta:
            return

        def con_clave(clave):
            try:
                paquete = respaldo.abrir(ruta, clave)
            except (respaldo.ContrasenaIncorrecta, respaldo.RespaldoNoValido) as e:
                self.app.aviso(str(e), tipo="error", duracion=7000)
                return
            m = paquete["manifiesto"]
            filas = m.get("filas", {})
            texto_ = (f"Respaldo de «{m.get('empresa')}», creado el {m.get('creado', '')[:16]} en {m.get('terminal')}: "
                      f"{filas.get('empleados', 0)} trabajadores, {filas.get('huellas', 0)} huellas y "
                      f"{filas.get('marcaciones', 0)} marcaciones.\n\nSe REEMPLAZARÁN todos los datos de este equipo. "
                      "Antes se guarda una copia de los datos actuales en la carpeta de respaldos. Al terminar se "
                      "cierra la sesión.")
            self.app.confirmar("¿Restaurar este respaldo?", texto_, "Restaurar", lambda: self._aplicar(paquete, ruta),
                               icono=ft.Icons.RESTORE)
        self._pedir_contrasena_respaldo("Abrir respaldo", con_clave, confirmar=False,
                                        texto_="Escribe la contraseña con la que se exportó el respaldo.")

    def _aplicar(self, paquete, ruta):
        app = self.app
        app.evento("respaldo.restaurar", os.path.basename(ruta))
        try:
            app.reabrir_datos(paquete)
        except Exception as e:
            app.aviso(f"No se pudo restaurar: {e}", tipo="error", duracion=8000)
            return
        app.aviso("Datos restaurados correctamente", tipo="ok", duracion=6000)

    async def _carpeta_respaldo(self):
        carpeta = await self.app.elegir_carpeta("Carpeta para el respaldo automático")
        if not carpeta:
            return

        def con_clave(clave):
            self._guardar(respaldo_carpeta=carpeta, respaldo_clave=self.app.boveda.secreto(clave),
                          respaldo_externo_ultimo="")
            self.app.aviso("Respaldo automático configurado: se hará la primera copia ahora", tipo="ok")
            self.app.en_segundo_plano(self.app._respaldos_automaticos, lambda _: self.mostrar("respaldo"))
        self._pedir_contrasena_respaldo("Contraseña de los respaldos automáticos", con_clave)

    def _quitar_respaldo(self):
        self._guardar(respaldo_carpeta="", respaldo_clave="")
        self.mostrar("respaldo")

    # ── Seguridad ──

    def _seguridad(self):
        self.resultado_integridad = ft.Container()
        self.bitacora = ft.Column(spacing=0)
        buscar = campo(None, pista="Buscar en la bitácora", icono=ft.Icons.SEARCH, ancho=260,
                       on_change=con_evento(lambda e: self._pintar_bitacora(e.control.value)))
        self._pintar_bitacora("")
        return ft.Column([
            grupo([
                fila_ajuste(ft.Icons.LOCK_CLOCK, "Cerrar la sesión por inactividad",
                            "Vuelve al modo marcación si nadie usa la administración",
                            self._numero("bloqueo_inactividad_min", [3, 5, 10, 15, 30, 60], " min")),
                fila_ajuste(ft.Icons.PIN_OUTLINED, "Intentos de contraseña antes de bloquear", None,
                            self._numero("intentos_maximos", [3, 5, 10])),
                fila_ajuste(ft.Icons.TIMER_OFF_OUTLINED, "Tiempo de bloqueo de la cuenta", None,
                            self._numero("bloqueo_minutos", [1, 5, 15, 30, 60], " min")),
            ]),
            estilo.tarjeta(ft.Column([
                ft.Row([estilo.icono_caja(ft.Icons.VERIFIED_USER_OUTLINED, estilo.VERDE, 40),
                        ft.Column([ft.Text("Verificar la integridad de los registros", size=15, weight=ft.FontWeight.W_700),
                                   secundario("Cada marcación y cada evento de la bitácora llevan una firma HMAC-SHA256 "
                                              "encadenada. La verificación detecta cualquier cambio, inserción o "
                                              "borrado hecho fuera del programa.", 12.5)], spacing=2, expand=True),
                        boton("Verificar ahora", ft.Icons.PLAY_ARROW, accion(self._verificar), "tonal")], spacing=14),
                self.resultado_integridad], spacing=12)),
            estilo.tarjeta(ft.Column([
                ft.Row([ft.Text("Bitácora de auditoría", size=15, weight=ft.FontWeight.W_700),
                        ft.Container(expand=True), buscar]),
                ft.Container(self.bitacora, height=360),
            ], spacing=10)),
        ], spacing=14)

    def _pintar_bitacora(self, texto_):
        filas = []
        for b in self.db.bitacora(texto=(texto_ or "").strip(), limite=300):
            filas.append(ft.Container(ft.Row([
                ft.Text(fh_desde(b["fecha"]).strftime("%d/%m/%Y %H:%M:%S"), size=12, width=140,
                        color=ft.Colors.ON_SURFACE_VARIANT),
                ft.Text(b["usuario"] or "—", size=12, width=110, weight=ft.FontWeight.W_600),
                ft.Text(b["accion"], size=12, width=170, color=Marca.primario),
                ft.Text(b["detalle"] or "", size=12, expand=True, max_lines=2, overflow=ft.TextOverflow.ELLIPSIS),
            ], spacing=10), padding=ft.Padding.symmetric(vertical=6),
                border=ft.Border(bottom=ft.BorderSide(1, ft.Colors.OUTLINE_VARIANT))))
        self.bitacora.controls = [ft.ListView(filas, expand=True)] if filas else [secundario("Sin eventos.", 12.5)]
        actualizar(self.bitacora)

    def _verificar(self):
        self.resultado_integridad.content = ft.Row([estilo.girando(16), secundario("Verificando…", 12.5)], spacing=8)
        actualizar(self.resultado_integridad)

        def listo(v):
            filas = []
            for clave, titulo_ in (("marcaciones", "Marcaciones"), ("bitacora", "Bitácora"),
                                   ("anulaciones", "Anulaciones")):
                r = v[clave]
                ok = r["ok"]
                detalle = f"{plural(r['total'], 'registro')} verificados" if ok else \
                    f"Problemas en: {', '.join(str(p) for p in r['problemas'][:12])}"
                filas.append(ft.Row([ft.Icon(ft.Icons.CHECK_CIRCLE if ok else ft.Icons.ERROR,
                                             color=estilo.VERDE if ok else estilo.ROJO, size=18),
                                     ft.Text(titulo_, size=13, weight=ft.FontWeight.W_600, width=120),
                                     secundario(detalle, 12.5, expand=True)], spacing=8))
            filas.insert(0, ft.Row([ft.Icon(ft.Icons.CHECK_CIRCLE if v["sqlite"] else ft.Icons.ERROR,
                                            color=estilo.VERDE if v["sqlite"] else estilo.ROJO, size=18),
                                    ft.Text("Base de datos", size=13, weight=ft.FontWeight.W_600, width=120),
                                    secundario("Estructura íntegra" if v["sqlite"] else "Archivo dañado", 12.5)],
                                   spacing=8))
            todo = v["sqlite"] and all(v[k]["ok"] for k in ("marcaciones", "bitacora", "anulaciones"))
            self.resultado_integridad.content = ft.Container(ft.Column(filas, spacing=6), padding=12, border_radius=10,
                                                             bgcolor=estilo.suave(estilo.VERDE if todo else estilo.ROJO,
                                                                                  0.07))
            actualizar(self.resultado_integridad)
            self.app.evento("integridad.verificar", "Correcta" if todo else "CON PROBLEMAS")
        self.app.en_segundo_plano(self.db.verificar_integridad, listo)

    # ── Acerca de ──

    def _acerca(self):
        servicio = self.app.servicio
        puntos = [
            ("Datos locales", f"Todo se guarda en este equipo ({config.DATOS_DIR}), en una base SQLite con registro WAL. "
                              "Nada se envía por internet."),
            ("Huellas (dato sensible, Ley N.° 29733 y su reglamento D.S. N.° 016-2024-JUS)",
             "Solo se guarda la plantilla matemática de cada huella, cifrada con AES-256-GCM y una clave protegida por "
             "Windows (DPAPI). Nunca se guarda la imagen del dedo. Informa al personal y obtén su consentimiento para "
             "el tratamiento de sus datos biométricos."),
            ("Registro de asistencia (D.S. N.° 004-2006-TR)",
             "Cada marca guarda fecha, hora y minuto; nunca se modifica ni se borra (las correcciones son marcas "
             "manuales o anulaciones con motivo). El reporte «Registro de control de asistencia» trae los datos del "
             "empleador, del trabajador, ingreso, salida y sobretiempo. Consérvalo al menos 5 años."),
            ("Seguridad", "Contraseñas con scrypt, bloqueo por intentos, roles, cierre de sesión por inactividad, "
                          "bitácora de auditoría y firmas HMAC encadenadas en las marcaciones."),
            ("Lector", f"{servicio.driver.NOMBRE if servicio.driver else '—'} · {servicio.mensaje or servicio.estado}"),
        ]
        return ft.Column([
            estilo.tarjeta(ft.Row([
                ft.Image(src="icon.png", width=64, height=64),
                ft.Column([ft.Text(f"{config.APP_NOMBRE} {config.APP_VERSION}", size=20, weight=ft.FontWeight.W_700),
                           secundario(f"{config.APP_DESCRIPCION} · {config.EDITOR}", 13),
                           secundario(f"Equipo: {config.TERMINAL}", 12)], spacing=2, expand=True)], spacing=18)),
            estilo.tarjeta(ft.Column([ft.Column([ft.Text(t, size=13.5, weight=ft.FontWeight.W_600),
                                                 secundario(x, 12.5, selectable=True)], spacing=3)
                                      for t, x in puntos], spacing=14)),
            ft.Row([boton("Abrir registro de eventos", ft.Icons.DESCRIPTION_OUTLINED,
                          accion(abrir_con_sistema, config.REGISTRO_PATH), "fantasma")]),
        ], spacing=14)
