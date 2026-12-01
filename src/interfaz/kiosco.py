"""Modo marcación: la pantalla que usa el personal.

Siempre oscura, con la marca de la empresa, un reloj grande y una tarjeta de confirmación clara después de
cada marca (nombre, tipo, hora y si llegó a tiempo). El tipo de marca es automático; también se puede elegir
antes de poner el dedo (tocando el botón o con F1–F4, como en los relojes de asistencia).
"""

import asyncio
import time
from datetime import date

import flet as ft

from nucleo import config
from nucleo.asistencia import COLORES_TIPO, calcular_periodo, estado_hoy
from nucleo.seguridad import verificar_pin
from nucleo.utils import ahora, duracion, fecha_larga, fh_desde, saludo

from . import estilo
from .estilo import FONDO_KIOSCO, Marca, accion, actualizar, mezclar, suave

BLANCO, TENUE, APAGADO = "#F8FAFC", "#CBD5E1", "#94A3B8"
ICONOS_TIPO = {"entrada": ft.Icons.LOGIN, "salida_refrigerio": ft.Icons.RESTAURANT_OUTLINED,
               "retorno_refrigerio": ft.Icons.KEYBOARD_RETURN, "salida": ft.Icons.LOGOUT}
TECLAS_TIPO = {"F1": "entrada", "F2": "salida_refrigerio", "F3": "retorno_refrigerio", "F4": "salida"}


def _vidrio(contenido, padding=18, **opciones):
    return ft.Container(contenido, padding=padding, border_radius=18, bgcolor=ft.Colors.with_opacity(0.06, "#FFFFFF"),
                        border=ft.Border.all(1, ft.Colors.with_opacity(0.08, "#FFFFFF")), **opciones)


class Kiosco:
    def __init__(self, app):
        self.app = app
        self.db = app.db
        self._activo_desde = 0
        self._turno_mensaje = 0
        self._reloj_corriendo = False
        self._pulso = False
        self._fallos_pin = {}
        self._tipo_desde = 0
        color = Marca.primario
        acento = Marca.acento_oscuro

        # Reloj (dígitos de ancho fijo: no «baila» al cambiar).
        self.digitos = [ft.Text("0", size=132, weight=ft.FontWeight.W_200, color=BLANCO) for _ in range(4)]
        caja = lambda t: ft.Container(t, width=82, alignment=ft.Alignment.CENTER)  # noqa: E731
        self.dos_puntos = ft.Text(":", size=110, weight=ft.FontWeight.W_200, color=acento)
        self.segundos = ft.Text("00", size=38, weight=ft.FontWeight.W_300, color=APAGADO)
        reloj = ft.Row([caja(self.digitos[0]), caja(self.digitos[1]),
                        ft.Container(self.dos_puntos, padding=ft.Padding.only(bottom=18)),
                        caja(self.digitos[2]), caja(self.digitos[3]),
                        ft.Container(self.segundos, padding=ft.Padding.only(top=46, left=8), width=70)],
                       spacing=0, alignment=ft.MainAxisAlignment.CENTER, vertical_alignment=ft.CrossAxisAlignment.CENTER)
        self.fecha = ft.Text("", size=21, color=TENUE, weight=ft.FontWeight.W_400)

        # Huella.
        self.icono_huella = ft.Icon(ft.Icons.FINGERPRINT, size=104, color=acento)
        self.anillo = ft.Container(
            width=200, height=200, border_radius=100, alignment=ft.Alignment.CENTER, content=self.icono_huella,
            bgcolor=suave(color, 0.16), border=ft.Border.all(2, ft.Colors.with_opacity(0.55, acento)),
            animate_scale=ft.Animation(900, ft.AnimationCurve.EASE_IN_OUT), scale=1)
        self.halo = ft.Container(width=262, height=262, border_radius=131, alignment=ft.Alignment.CENTER,
                                 bgcolor=suave(color, 0.07), content=self.anillo,
                                 animate_scale=ft.Animation(900, ft.AnimationCurve.EASE_IN_OUT), scale=1)
        self.instruccion = ft.Text("Coloque su dedo en el lector", size=23, weight=ft.FontWeight.W_500, color=BLANCO,
                                   text_align=ft.TextAlign.CENTER)
        self.sub = ft.Text("", size=14, color=APAGADO, text_align=ft.TextAlign.CENTER)
        self.lector_punto = estilo.punto(estilo.GRIS, 9)
        self.lector_texto = ft.Text("", size=12.5, color=TENUE)

        # Tipo de marca.
        self.chips = {}
        fila_tipos = ft.Row(spacing=8, alignment=ft.MainAxisAlignment.CENTER, wrap=True, run_spacing=8)
        for clave, texto_, tecla in ((None, "Automático", "Esc"), ("entrada", "Entrada", "F1"),
                                     ("salida_refrigerio", "Salida a refrigerio", "F2"),
                                     ("retorno_refrigerio", "Retorno de refrigerio", "F3"), ("salida", "Salida", "F4")):
            chip = ft.Container(
                ft.Row([ft.Icon(ICONOS_TIPO.get(clave, ft.Icons.AUTO_MODE), size=16, color=TENUE),
                        ft.Text(texto_, size=13, color=TENUE, weight=ft.FontWeight.W_500),
                        ft.Text(tecla, size=10, color=APAGADO)], spacing=6, tight=True),
                padding=ft.Padding.symmetric(horizontal=14, vertical=9), border_radius=22,
                border=ft.Border.all(1, ft.Colors.with_opacity(0.14, "#FFFFFF")), on_click=accion(self.elegir_tipo, clave),
                ink=True)
            self.chips[clave] = chip
            fila_tipos.controls.append(chip)

        ajustes = app.ajustes
        botones_extra = []
        if ajustes.get("permitir_pin", True):
            botones_extra.append(ft.TextButton(
                content=ft.Row([ft.Icon(ft.Icons.DIALPAD, size=18, color=TENUE),
                                ft.Text("Marcar con DNI y PIN", size=13.5, color=TENUE)], spacing=8, tight=True),
                on_click=accion(self._dialogo_pin)))
        self.simulador = ft.Container(visible=False)

        centro = ft.Column([
            ft.Container(height=6), reloj, self.fecha, ft.Container(height=18),
            self.halo, ft.Container(height=14), self.instruccion, self.sub,
            ft.Container(height=14), fila_tipos, ft.Row(botones_extra, alignment=ft.MainAxisAlignment.CENTER),
            self.simulador,
        ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=4, scroll=ft.ScrollMode.AUTO)

        # Columna derecha: hoy.
        self.cifras = {}
        cifras = ft.Row(spacing=10)
        for clave, texto_, color_c in (("presentes", "Presentes", estilo.VERDE),
                                       ("en_refrigerio", "En refrigerio", estilo.CIAN),
                                       ("tardanzas", "Tardanzas", estilo.AMBAR)):
            numero = ft.Text("0", size=26, weight=ft.FontWeight.W_700, color=BLANCO)
            self.cifras[clave] = numero
            cifras.controls.append(ft.Container(ft.Column([numero, ft.Row([estilo.punto(color_c, 7),
                                                                           ft.Text(texto_, size=11.5, color=APAGADO)],
                                                                          spacing=6)], spacing=0),
                                                expand=True, padding=12, border_radius=12,
                                                bgcolor=ft.Colors.with_opacity(0.05, "#FFFFFF")))
        self.lista = ft.ListView(spacing=4, expand=True)
        self.lista_vacia = ft.Container(ft.Column([
            ft.Icon(ft.Icons.SCHEDULE, size=36, color=ft.Colors.with_opacity(0.3, "#FFFFFF")),
            ft.Text("Aún no hay marcaciones hoy", size=13.5, color=APAGADO)],
            horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=8), alignment=ft.Alignment.CENTER, expand=True)
        self.lista_caja = ft.Container(self.lista, expand=True)
        derecha = _vidrio(ft.Column([
            ft.Row([ft.Text("Hoy", size=17, weight=ft.FontWeight.W_700, color=BLANCO), ft.Container(expand=True),
                    ft.Text("Últimas marcaciones", size=12, color=APAGADO)]),
            cifras, ft.Container(height=4), self.lista_caja,
        ], spacing=10, expand=True), width=390, visible=bool(ajustes.get("mostrar_lista_kiosco", True)))

        # Barra superior.
        logo = app.logo()
        marca = ft.Row([
            ft.Container(ft.Image(src=logo, fit=ft.BoxFit.CONTAIN, width=48, height=48) if logo else
                         ft.Icon(ft.Icons.FINGERPRINT, size=30, color="#FFFFFF"),
                         width=58, height=58, border_radius=14, padding=5, alignment=ft.Alignment.CENTER,
                         bgcolor="#FFFFFF" if logo else Marca.boton),
            ft.Column([ft.Text(ajustes.get("empresa_nombre") or config.APP_NOMBRE, size=22, weight=ft.FontWeight.W_700,
                               color=BLANCO),
                       ft.Text(ajustes.get("empresa_lema") or "Control de asistencia", size=13, color=APAGADO)],
                      spacing=0, tight=True),
        ], spacing=14)
        estado_lector = ft.Container(ft.Row([self.lector_punto, self.lector_texto], spacing=8, tight=True),
                                     padding=ft.Padding.symmetric(horizontal=14, vertical=8), border_radius=20,
                                     bgcolor=ft.Colors.with_opacity(0.06, "#FFFFFF"))
        administrar = ft.Container(
            ft.Row([ft.Icon(ft.Icons.LOCK_OUTLINE, size=16, color=TENUE),
                    ft.Text("Administración", size=13, color=TENUE)], spacing=6, tight=True),
            padding=ft.Padding.symmetric(horizontal=14, vertical=8), border_radius=20, ink=True,
            border=ft.Border.all(1, ft.Colors.with_opacity(0.14, "#FFFFFF")), on_click=accion(self._administrar),
            tooltip="Iniciar sesión para administrar")
        arriba = ft.Row([marca, ft.Container(expand=True), estado_lector, administrar], spacing=12,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER)

        contenido = ft.Container(ft.Column([
            arriba,
            ft.Row([ft.Container(centro, expand=True, alignment=ft.Alignment.TOP_CENTER), derecha], expand=True,
                   spacing=24, vertical_alignment=ft.CrossAxisAlignment.STRETCH),
        ], spacing=18, expand=True), padding=ft.Padding.only(left=32, right=32, top=24, bottom=24), expand=True)

        fondo = ft.Container(expand=True, gradient=ft.RadialGradient(
            center=ft.Alignment(-0.55, -0.75), radius=1.5,
            colors=[mezclar(color, FONDO_KIOSCO, 0.62), mezclar(color, FONDO_KIOSCO, 0.88), FONDO_KIOSCO],
            stops=[0.0, 0.45, 1.0]))

        self.tarjeta = ft.Container()
        self.capa = ft.Container(self.tarjeta, visible=False, opacity=0, left=0, top=0, right=0, bottom=0,
                                 alignment=ft.Alignment.CENTER, bgcolor=ft.Colors.with_opacity(0.62, "#020617"),
                                 animate_opacity=ft.Animation(220, ft.AnimationCurve.EASE_OUT),
                                 on_click=accion(self._ocultar_resultado))
        self.control = ft.Stack([fondo, contenido, self.capa], expand=True)
        self._pintar_tipos()
        self.actualizar_lector()

    # ── Ciclo ──

    def al_mostrar(self):
        self.refrescar()
        self._pintar_simulador()
        self.actualizar_lector()
        if not self._reloj_corriendo:
            self._reloj_corriendo = True
            self.app.page.run_task(self._reloj)

    async def _reloj(self):
        try:
            while self.app.kiosco is self and not self.app._cerrando:
                momento = ahora()
                texto_ = momento.strftime("%H%M")
                for digito, valor in zip(self.digitos, texto_):
                    digito.value = valor
                self.segundos.value = momento.strftime("%S")
                self.fecha.value = fecha_larga(momento.date()).capitalize()
                self._pulso = not self._pulso
                listo = self.app.servicio.estado == "listo"
                self.anillo.scale = 1.05 if (self._pulso and listo) else 1.0
                self.halo.scale = 1.1 if (self._pulso and listo) else 1.0
                self.dos_puntos.opacity = 1 if self._pulso else 0.35
                if self.app.tipo_forzado and time.monotonic() - self._tipo_desde > 20:
                    self.elegir_tipo(None)
                actualizar(*self.digitos, self.segundos, self.fecha, self.anillo, self.halo, self.dos_puntos)
                if momento.second == 0:
                    self.refrescar()
                await asyncio.sleep(1.0 - (time.time() % 1.0) + 0.01)
        finally:
            self._reloj_corriendo = False

    def refrescar(self):
        db = self.db
        hoy_ = self.app.hoy()
        marcas = db.ultimas_marcaciones(14, jornada=hoy_)
        filas = []
        for m in marcas:
            color = COLORES_TIPO[m["tipo"]]
            filas.append(ft.Container(ft.Row([
                estilo.avatar(m["nombres"], m["apellidos"], tam=34),
                ft.Column([ft.Text(f"{m['nombres'].split()[0]} {m['apellidos'].split()[0]}", size=13.5,
                                   weight=ft.FontWeight.W_600, color=BLANCO, max_lines=1,
                                   overflow=ft.TextOverflow.ELLIPSIS),
                           ft.Row([estilo.punto(color, 7), ft.Text(config.TIPOS_MARCA[m["tipo"]], size=11.5,
                                                                   color=TENUE)], spacing=6)],
                          spacing=1, expand=True, tight=True),
                ft.Text(fh_desde(m["fecha_hora"]).strftime("%H:%M"), size=15, weight=ft.FontWeight.W_600,
                        color=BLANCO),
            ], spacing=12), padding=ft.Padding.symmetric(horizontal=10, vertical=8), border_radius=10,
                bgcolor=ft.Colors.with_opacity(0.03, "#FFFFFF")))
        self.lista.controls = filas
        self.lista_caja.content = self.lista if filas else self.lista_vacia
        try:
            estado = estado_hoy(db)
            self.cifras["presentes"].value = str(estado["presentes"])
            self.cifras["en_refrigerio"].value = str(estado["en_refrigerio"])
            self.cifras["tardanzas"].value = str(estado["tardanzas"])
        except Exception:
            pass
        actualizar(self.lista_caja, *self.cifras.values())

    # ── Lector ──

    def actualizar_lector(self):
        servicio = self.app.servicio
        estado = servicio.estado
        color = {"listo": estilo.VERDE, "conectando": estilo.AMBAR}.get(estado, estilo.ROJO)
        self.lector_punto.bgcolor = color
        info = servicio.info
        self.lector_texto.value = {
            "listo": f"Lector listo · {info.modelo if info else ''}".rstrip(" ·"),
            "conectando": "Conectando con el lector…"}.get(estado, "Lector desconectado")
        if estado == "listo":
            self.instruccion.value = "Coloque su dedo en el lector"
            self.sub.value = "o elija primero el tipo de marca" if not self.app.tipo_forzado else \
                f"Marcará: {config.TIPOS_MARCA[self.app.tipo_forzado]}"
            self.icono_huella.color = Marca.acento_oscuro
        else:
            self.instruccion.value = "Lector no disponible"
            self.sub.value = servicio.mensaje or "Revise que el lector esté conectado"
            self.icono_huella.color = APAGADO
        actualizar(self.lector_punto, self.lector_texto, self.instruccion, self.sub, self.icono_huella)
        self._pintar_simulador()

    def _pintar_simulador(self):
        servicio = self.app.servicio
        if not servicio.es_simulado:
            if self.simulador.visible:
                self.simulador.visible = False
                actualizar(self.simulador)
            return
        huellas = servicio.empleados_con_huella()
        nombres = {e["id"]: f"{e['apellidos']}, {e['nombres']}" for e in self.db.empleados(activos=True)}
        opciones = [(fid, nombres.get(emp, "?")) for fid, emp in huellas.items() if emp in nombres]
        opciones.sort(key=lambda o: o[1])
        selector = estilo.desplegable(None, opciones, opciones[0][0] if opciones else None, ancho=300,
                                      hint_text="Nadie tiene huellas simuladas")

        async def poner(_=None):
            if selector.value:
                servicio.poner_dedo(servicio.plantilla_simulada(int(selector.value)))

        async def desconocido(_=None):
            servicio.poner_dedo(None)

        # Panel claro a propósito: es una herramienta de prueba, no parte de la pantalla del personal.
        self.simulador.content = ft.Container(ft.Row([
            ft.Icon(ft.Icons.SCIENCE_OUTLINED, color=estilo.AMBAR, size=20),
            ft.Text("Simulador", size=13, color="#0F172A", weight=ft.FontWeight.W_600),
            selector,
            estilo.boton("Poner dedo", ft.Icons.TOUCH_APP_OUTLINED, poner, "primario"),
            ft.TextButton(content=ft.Text("Dedo desconocido"), on_click=desconocido),
        ], spacing=10, tight=True), padding=10, border_radius=14, bgcolor="#F1F5F9",
            border=ft.Border.all(1, ft.Colors.with_opacity(0.2, estilo.AMBAR)))
        self.simulador.visible = True
        self.simulador.margin = ft.Margin.only(top=14)
        actualizar(self.simulador)

    # ── Tipo de marca ──

    def elegir_tipo(self, tipo):
        self.app.tipo_forzado = tipo
        self._tipo_desde = time.monotonic()
        self._pintar_tipos()
        self.actualizar_lector()

    def _pintar_tipos(self):
        for clave, chip in self.chips.items():
            activo = clave == self.app.tipo_forzado
            color = COLORES_TIPO.get(clave, Marca.acento_oscuro)
            chip.bgcolor = estilo.fondo_blanco(color) if activo else None
            chip.border = ft.Border.all(1, color if activo else ft.Colors.with_opacity(0.14, "#FFFFFF"))
            fila = chip.content
            fila.controls[0].color = "#FFFFFF" if activo else TENUE
            fila.controls[1].color = "#FFFFFF" if activo else TENUE
            fila.controls[1].weight = ft.FontWeight.W_700 if activo else ft.FontWeight.W_500
        actualizar(*self.chips.values())

    def tecla(self, e):
        if e.key in TECLAS_TIPO:
            self.elegir_tipo(TECLAS_TIPO[e.key])
        elif e.key == "Escape":
            if self.capa.visible:
                self._ocultar_resultado()
            else:
                self.elegir_tipo(None)

    # ── Resultado ──

    def mostrar_resultado(self, res):
        self._pintar_tipos()
        self.actualizar_lector()
        segundos = max(2, int(self.app.ajustes.get("mensaje_segundos") or 4))
        if res is None:
            tarjeta = self._tarjeta_error("Huella no reconocida",
                                          "Vuelva a intentarlo apoyando bien el dedo en el centro del lector. "
                                          "Si sigue sin reconocerla, avise a Recursos humanos.", estilo.ROJO,
                                          ft.Icons.FINGERPRINT)
        elif res.repetida:
            tarjeta = self._tarjeta_marca(res, aviso=res.mensaje)
        elif not res.ok:
            tarjeta = self._tarjeta_error("No se pudo registrar", res.mensaje, estilo.ROJO, ft.Icons.BLOCK)
        else:
            tarjeta = self._tarjeta_marca(res)
            self.refrescar()
        self.tarjeta.content = tarjeta
        self.capa.visible = True
        self.capa.opacity = 1
        actualizar(self.capa)
        self._turno_mensaje += 1
        self.app.page.run_task(self._ocultar_luego, self._turno_mensaje, segundos)

    async def _ocultar_luego(self, turno, segundos):
        await asyncio.sleep(segundos)
        if turno == self._turno_mensaje:
            self._ocultar_resultado()

    def _ocultar_resultado(self):
        self.capa.opacity = 0
        actualizar(self.capa)
        self.app.page.run_task(self._esconder_capa, self._turno_mensaje)

    async def _esconder_capa(self, turno):
        await asyncio.sleep(0.25)
        if turno == self._turno_mensaje and self.capa.opacity == 0:
            self.capa.visible = False
            actualizar(self.capa)

    def _tarjeta_base(self, color, cuerpo):
        return ft.Container(
            ft.Column([ft.Container(height=8, bgcolor=color), ft.Container(cuerpo, padding=ft.Padding.only(
                left=40, right=40, top=30, bottom=34))], spacing=0, tight=True),
            width=600, bgcolor="#0F172A", border_radius=24, clip_behavior=ft.ClipBehavior.ANTI_ALIAS,
            border=ft.Border.all(1, ft.Colors.with_opacity(0.1, "#FFFFFF")),
            shadow=ft.BoxShadow(blur_radius=60, spread_radius=0, color=ft.Colors.with_opacity(0.5, "#000000")))

    def _tarjeta_error(self, titulo_, texto_, color, icono):
        return self._tarjeta_base(color, ft.Column([
            ft.Container(ft.Icon(icono, size=64, color=color), width=120, height=120, border_radius=60,
                         bgcolor=suave(color, 0.15), alignment=ft.Alignment.CENTER),
            ft.Text(titulo_, size=30, weight=ft.FontWeight.W_800, color=BLANCO, text_align=ft.TextAlign.CENTER),
            ft.Text(texto_, size=16, color=TENUE, text_align=ft.TextAlign.CENTER),
        ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=14, tight=True))

    def _tarjeta_marca(self, res, aviso=None):
        e = res.empleado
        color = estilo.AMBAR if aviso else COLORES_TIPO[res.tipo]
        foto = self.db.foto(e["id"]) if self.app.ajustes.get("mostrar_foto", True) and e.get("tiene_foto") else None
        detalle, detalle_color = self._detalle(res) if not aviso else (aviso, estilo.AMBAR)
        primer_nombre = (e["nombres"] or "").split()[0] if e["nombres"] else ""
        titulo_tipo = config.TIPOS_MARCA[res.tipo].upper()
        return self._tarjeta_base(color, ft.Column([
            ft.Stack([
                estilo.avatar(e["nombres"], e["apellidos"], foto, 112, color),
                ft.Container(ft.Icon(ft.Icons.PRIORITY_HIGH if aviso else ft.Icons.CHECK, size=24, color="#FFFFFF"),
                             width=40, height=40, border_radius=20, bgcolor=estilo.fondo_blanco(color),
                             alignment=ft.Alignment.CENTER,
                             right=0, bottom=0, border=ft.Border.all(3, "#0F172A")),
            ], width=112, height=112),
            ft.Text(f"{saludo(res.momento)}, {primer_nombre}" if not aviso else f"Hola, {primer_nombre}", size=20,
                    color=TENUE),
            ft.Text(f"{e['nombres']} {e['apellidos']}", size=25, weight=ft.FontWeight.W_700, color=BLANCO,
                    text_align=ft.TextAlign.CENTER),
            ft.Container(height=4),
            ft.Container(ft.Row([ft.Icon(ICONOS_TIPO[res.tipo], color=color, size=22),
                                 ft.Text(titulo_tipo if not aviso else "MARCA YA REGISTRADA", size=19,
                                         weight=ft.FontWeight.W_800, color=color,
                                         style=ft.TextStyle(letter_spacing=1.2))], spacing=10, tight=True),
                         padding=ft.Padding.symmetric(horizontal=18, vertical=8), border_radius=30,
                         bgcolor=suave(color, 0.14)),
            ft.Text(res.momento.strftime("%H:%M:%S"), size=54, weight=ft.FontWeight.W_300, color=BLANCO),
            ft.Text(detalle, size=16, color=detalle_color, weight=ft.FontWeight.W_600,
                    text_align=ft.TextAlign.CENTER) if detalle else ft.Container(),
            ft.Text(f"{e['codigo']} · {config.METODOS.get(res.marcacion['metodo'], '') if res.marcacion else ''}",
                    size=12, color=APAGADO),
        ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=6, tight=True))

    def _detalle(self, res):
        if res.tipo == "entrada":
            if res.tardanza:
                return f"Tardanza de {duracion(res.tardanza)}", estilo.AMBAR
            return ("Llegó a tiempo. ¡Buen trabajo!", estilo.VERDE) if res.programado else ("", None)
        if res.tipo == "salida_refrigerio":
            return "¡Buen provecho!", TENUE
        if res.tipo == "retorno_refrigerio":
            return "Bienvenido de vuelta", TENUE
        try:
            jornada = date.fromisoformat(res.marcacion["jornada"])
            [dia] = calcular_periodo(self.db, jornada, jornada, [res.empleado])
            if dia.trabajado:
                return f"Jornada de hoy: {duracion(dia.trabajado)}. ¡Hasta pronto!", TENUE
        except Exception:
            pass
        return "¡Hasta pronto!", TENUE

    # ── DNI y PIN ──

    def _dialogo_pin(self):
        app = self.app
        documento = estilo.campo("N.° de documento", autofocus=True, max_length=12, counter="",
                                 input_filter=ft.InputFilter(regex_string=r"^[0-9A-Za-z]*$"), text_size=20)
        pin = estilo.campo("PIN", contrasena=True, max_length=6, counter="",
                           input_filter=ft.NumbersOnlyInputFilter(), text_size=20)
        error = ft.Text("", color=estilo.ROJO, size=13, visible=False)
        activo = {"campo": documento}

        async def enfocar(e):
            activo["campo"] = e.control
        documento.on_focus = enfocar
        pin.on_focus = enfocar

        def tecla_(valor):
            campo_ = activo["campo"]
            actual = campo_.value or ""
            if valor == "borrar":
                campo_.value = actual[:-1]
            elif valor == "siguiente":
                activo["campo"] = pin
            elif len(actual) < (campo_.max_length or 12):
                campo_.value = actual + valor
            actualizar(campo_)

        async def marcar(_=None):
            doc, clave = (documento.value or "").strip(), pin.value or ""
            bloqueo = self._fallos_pin.get(doc)
            if bloqueo and bloqueo[0] >= 3 and time.monotonic() < bloqueo[1]:
                error.value, error.visible = "Demasiados intentos. Espere unos minutos o use su huella.", True
                actualizar(error)
                return
            empleado = self.db.empleado_por_documento(doc)
            guardado = self.db.hash_pin(empleado["id"]) if empleado else None
            if not empleado or not guardado or not empleado["activo"] or not verificar_pin(clave, guardado):
                fallos = (bloqueo[0] if bloqueo else 0) + 1
                self._fallos_pin[doc] = (fallos, time.monotonic() + 300)
                error.value, error.visible = "Documento o PIN incorrectos", True
                pin.value = ""
                actualizar(error, pin)
                return
            self._fallos_pin.pop(doc, None)
            app.cerrar_dialogo()
            app.marcar_con_pin(empleado["id"])

        documento.on_submit = accion(tecla_, "siguiente")
        pin.on_submit = marcar

        def boton_tecla(valor, etiqueta_=None, icono=None):
            return ft.Container(
                ft.Icon(icono, size=22) if icono else ft.Text(etiqueta_ or valor, size=22, weight=ft.FontWeight.W_600),
                width=86, height=58, border_radius=12, alignment=ft.Alignment.CENTER, ink=True,
                bgcolor=ft.Colors.SURFACE_CONTAINER, on_click=accion(tecla_, valor))
        filas = [["1", "2", "3"], ["4", "5", "6"], ["7", "8", "9"]]
        teclado = ft.Column([ft.Row([boton_tecla(v) for v in fila], spacing=8) for fila in filas] + [
            ft.Row([boton_tecla("borrar", icono=ft.Icons.BACKSPACE_OUTLINED), boton_tecla("0"),
                    boton_tecla("siguiente", icono=ft.Icons.ARROW_DOWNWARD)], spacing=8)], spacing=8)
        tipo = config.TIPOS_MARCA.get(app.tipo_forzado, "Automático")
        app.dialogo("Marcar con DNI y PIN", ft.Row([
            ft.Column([estilo.secundario(f"Tipo de marca: {tipo}", 13), documento, pin, error], spacing=14,
                      expand=True, tight=True),
            teclado], spacing=24, vertical_alignment=ft.CrossAxisAlignment.START), [
            estilo.boton("Cancelar", on_click=accion(app.cerrar_dialogo), tipo="fantasma"),
            estilo.boton("Marcar", ft.Icons.CHECK, marcar, "primario")], ancho=620, icono=ft.Icons.DIALPAD)

    def _administrar(self):
        self.app.pedir_acceso()
