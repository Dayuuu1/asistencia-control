"""Configuración inicial (primer arranque): empresa y marca, cuenta de administrador y lector de huellas."""

import re

import flet as ft

from nucleo import config, feriados, lectores
from nucleo.seguridad import problema_contrasena
from nucleo.utils import hoy

from . import estilo
from .estilo import Marca, accion, actualizar, boton, campo, secundario, tarea
from .medios import preparar_logo

PASOS = [("Empresa", ft.Icons.BUSINESS_OUTLINED), ("Administrador", ft.Icons.ADMIN_PANEL_SETTINGS_OUTLINED),
         ("Lector", ft.Icons.FINGERPRINT)]
HORARIO_INICIAL = {d: {"entrada": "08:00", "salida": "17:00", "ref_inicio": "13:00", "ref_fin": "14:00"}
                   for d in range(5)}


class SelectorColor:
    """Paleta de colores de marca más un campo hexadecimal."""

    def __init__(self, valor, al_cambiar):
        self.valor = estilo.normalizar_hex(valor)
        self.al_cambiar = al_cambiar
        self.muestras = ft.Row(wrap=True, spacing=8, run_spacing=8)
        self.hex = campo("Hexadecimal", self.valor, ancho=130, max_length=7, counter="",
                         on_change=self._escrito)
        self.control = ft.Column([self.muestras, self.hex], spacing=10)
        self._pintar()

    def _pintar(self):
        self.muestras.controls = [
            ft.Container(width=34, height=34, border_radius=17, bgcolor=c, on_click=accion(self.fijar, c),
                         border=ft.Border.all(3, ft.Colors.ON_SURFACE) if c == self.valor else None,
                         content=ft.Icon(ft.Icons.CHECK, size=18, color=estilo.texto_sobre(c))
                         if c == self.valor else None, alignment=ft.Alignment.CENTER, tooltip=c)
            for c in config.COLORES_MARCA]

    async def _escrito(self, e):
        if estilo.es_hex(e.control.value):
            self.fijar(estilo.normalizar_hex(e.control.value), escribir=False)

    def fijar(self, color, escribir=True):
        self.valor = color
        if escribir:
            self.hex.value = color
        self._pintar()
        actualizar(self.muestras, self.hex)
        self.al_cambiar(color)


class Bienvenida:
    def __init__(self, app):
        self.app = app
        self.paso = 0
        self.logo = None
        self.nombre = campo("Nombre de la empresa o institución *", autofocus=True, max_length=80,
                            on_change=accion(self._vista_previa))
        self.ruc = campo("RUC", ancho=200, max_length=11, counter="",
                         input_filter=ft.NumbersOnlyInputFilter())
        self.direccion = campo("Dirección", expand=True, max_length=120)
        self.color = SelectorColor(config.AJUSTES_DEFECTO["color_primario"], lambda _: self._vista_previa())
        self.logo_vista = ft.Container(width=72, height=72, border_radius=14, bgcolor=ft.Colors.SURFACE_CONTAINER,
                                       alignment=ft.Alignment.CENTER,
                                       content=ft.Icon(ft.Icons.IMAGE_OUTLINED, color=ft.Colors.ON_SURFACE_VARIANT))
        self.previa = ft.Container()
        self.admin_nombre = campo("Tu nombre completo *", max_length=80)
        self.admin_usuario = campo("Usuario *", "admin", max_length=30,
                                   input_filter=ft.InputFilter(regex_string=r"^[A-Za-z0-9._-]*$"))
        self.admin_clave = campo("Contraseña *", contrasena=True)
        self.admin_repetir = campo("Repite la contraseña *", contrasena=True)
        self.lector = ft.RadioGroup(content=ft.Column(spacing=8), value="zkteco")
        self.cargar_feriados = ft.Checkbox(label="Cargar los feriados nacionales del Perú", value=True)
        self.error = ft.Text("", color=estilo.ROJO, size=12.5, visible=False)
        self.cuerpo = ft.Container(expand=True)
        self.indicador = ft.Row(spacing=0)
        self.botones = ft.Row(spacing=10, alignment=ft.MainAxisAlignment.END)
        tarjeta = ft.Container(
            ft.Column([
                ft.Row([ft.Image(src="icon.png", width=44, height=44),
                        ft.Column([ft.Text(f"Bienvenido a {config.APP_NOMBRE}", size=22, weight=ft.FontWeight.W_700),
                                   secundario("Configura tu sistema de asistencia en tres pasos. Todo se puede "
                                              "cambiar después en Ajustes.", 13)], spacing=2, expand=True)],
                       spacing=14),
                ft.Container(self.indicador, padding=ft.Padding.symmetric(vertical=14)),
                self.cuerpo, self.error, self.botones,
            ], spacing=10, expand=True),
            width=860, height=640, padding=32, bgcolor=ft.Colors.SURFACE, border_radius=18,
            shadow=ft.BoxShadow(blur_radius=40, spread_radius=-10, color=ft.Colors.with_opacity(0.25, "#0F172A")))
        self.control = ft.Container(
            ft.Column([tarjeta], horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                      alignment=ft.MainAxisAlignment.CENTER, scroll=ft.ScrollMode.AUTO),
            expand=True, alignment=ft.Alignment.CENTER,
            gradient=ft.LinearGradient(begin=ft.Alignment.TOP_LEFT, end=ft.Alignment.BOTTOM_RIGHT,
                                       colors=["#E0E7FF", "#F8FAFC", "#DBEAFE"]))
        self._pintar()

    # ── Pasos ──

    def _pintar(self):
        self.indicador.controls = []
        for i, (nombre, icono) in enumerate(PASOS):
            hecho, actual = i < self.paso, i == self.paso
            color = Marca.primario if (hecho or actual) else ft.Colors.OUTLINE
            self.indicador.controls.append(ft.Row([
                ft.Container(width=30, height=30, border_radius=15, alignment=ft.Alignment.CENTER,
                             bgcolor=Marca.boton if (hecho or actual) else ft.Colors.SURFACE_CONTAINER,
                             content=ft.Icon(ft.Icons.CHECK if hecho else icono, size=16,
                                             color="#FFFFFF" if (hecho or actual)
                                             else ft.Colors.ON_SURFACE_VARIANT)),
                ft.Text(nombre, size=13, weight=ft.FontWeight.W_600 if actual else None,
                        color=ft.Colors.ON_SURFACE if actual else ft.Colors.ON_SURFACE_VARIANT)], spacing=8))
            if i < len(PASOS) - 1:
                self.indicador.controls.append(ft.Container(height=2, width=70, bgcolor=color,
                                                            margin=ft.Margin.symmetric(horizontal=12)))
        self.cuerpo.content = [self._empresa, self._administrador, self._lector][self.paso]()
        atras = boton("Atrás", on_click=accion(self._mover, -1), tipo="fantasma") if self.paso else ft.Container()
        ultimo = self.paso == len(PASOS) - 1
        self.botones.controls = [atras, boton("Finalizar" if ultimo else "Continuar",
                                              ft.Icons.CHECK if ultimo else ft.Icons.ARROW_FORWARD,
                                              accion(self._finalizar if ultimo else self._mover, *(() if ultimo else (1,))),
                                              "primario")]
        self.error.visible = False
        actualizar(self.control)

    def _empresa(self):
        self._vista_previa(actualizar_=False)
        return ft.Row([
            ft.Column([
                self.nombre, ft.Row([self.ruc, self.direccion], spacing=10),
                estilo.etiqueta("Logo"),
                ft.Row([self.logo_vista, ft.Column([
                    ft.Row([boton("Elegir imagen…", ft.Icons.UPLOAD_OUTLINED, tarea(self._elegir_logo)),
                            boton("Quitar", on_click=accion(self._quitar_logo), tipo="fantasma")], spacing=6),
                    secundario("PNG o JPG. Se usa en la pantalla de marcación y en los reportes.", 12)],
                    spacing=6, expand=True)], spacing=14),
                estilo.etiqueta("Color de la marca"), self.color.control,
            ], spacing=12, expand=True, scroll=ft.ScrollMode.AUTO, horizontal_alignment=ft.CrossAxisAlignment.STRETCH),
            ft.Column([estilo.etiqueta("Vista previa"), self.previa], spacing=8, width=270),
        ], spacing=24, vertical_alignment=ft.CrossAxisAlignment.START, expand=True)

    def _vista_previa(self, actualizar_=True):
        color = self.color.valor
        lateral = estilo.mezclar(color, "#0B1020", 0.86)
        logo = (ft.Image(src=self.logo, width=30, height=30, fit=ft.BoxFit.CONTAIN) if self.logo else
                ft.Icon(ft.Icons.FINGERPRINT, color="#FFFFFF", size=20))
        nombre = (self.nombre.value or "").strip() or "Tu empresa"
        fila = lambda icono, texto_, activo=False: ft.Container(  # noqa: E731
            ft.Row([ft.Icon(icono, size=15, color="#FFFFFF" if activo else "#CBD5E1"),
                    ft.Text(texto_, size=11.5, color="#FFFFFF" if activo else "#CBD5E1")], spacing=8),
            bgcolor=ft.Colors.with_opacity(0.13, "#FFFFFF") if activo else None, border_radius=6,
            padding=ft.Padding.symmetric(horizontal=8, vertical=6))
        self.previa.content = ft.Container(ft.Column([
            ft.Row([ft.Container(logo, width=34, height=34, border_radius=8, alignment=ft.Alignment.CENTER,
                                 bgcolor="#FFFFFF" if self.logo else estilo.fondo_blanco(color)),
                    ft.Text(nombre, size=12.5, weight=ft.FontWeight.W_700, color="#F8FAFC", expand=True,
                            max_lines=2)], spacing=8),
            ft.Container(height=6),
            fila(ft.Icons.DASHBOARD, "Panel", True), fila(ft.Icons.GROUPS_OUTLINED, "Personal"),
            fila(ft.Icons.SCHEDULE_OUTLINED, "Horarios"), fila(ft.Icons.ASSESSMENT_OUTLINED, "Reportes"),
            ft.Container(height=10),
            ft.Container(ft.Text("Modo marcación", size=11.5, weight=ft.FontWeight.W_600,
                                 color="#FFFFFF"), bgcolor=estilo.fondo_blanco(color), border_radius=8,
                         alignment=ft.Alignment.CENTER, height=32),
        ], spacing=4), bgcolor=lateral, border_radius=12, padding=14, height=330)
        if actualizar_:
            actualizar(self.previa)

    async def _elegir_logo(self):
        ruta = await self.app.elegir_archivo("Logo de la empresa", ["png", "jpg", "jpeg", "webp", "bmp"])
        if not ruta:
            return
        try:
            self.logo = preparar_logo(ruta)
        except Exception as e:
            self._error(f"No se pudo leer la imagen: {e}")
            return
        self.logo_vista.content = ft.Image(src=self.logo, width=64, height=64, fit=ft.BoxFit.CONTAIN)
        actualizar(self.logo_vista)
        self._vista_previa()

    def _quitar_logo(self):
        self.logo = None
        self.logo_vista.content = ft.Icon(ft.Icons.IMAGE_OUTLINED, color=ft.Colors.ON_SURFACE_VARIANT)
        actualizar(self.logo_vista)
        self._vista_previa()

    def _administrador(self):
        return ft.Column(horizontal_alignment=ft.CrossAxisAlignment.STRETCH, controls=[
            secundario("Esta cuenta administra todo el sistema. Luego podrás crear cuentas para Recursos humanos "
                       "o de solo consulta.", 13),
            self.admin_nombre, self.admin_usuario,
            ft.Row([self.admin_clave, self.admin_repetir], spacing=10),
            ft.Container(ft.Row([ft.Icon(ft.Icons.SHIELD_OUTLINED, size=18, color=Marca.primario),
                                 secundario("Al menos 8 caracteres, con letras y números. La contraseña se guarda "
                                            "con scrypt y la cuenta se bloquea tras 5 intentos fallidos.", 12,
                                            expand=True)], spacing=10),
                         bgcolor=estilo.suave(Marca.primario, 0.07), border_radius=10, padding=12),
        ], spacing=14)

    def _lector(self):
        filas = []
        for driver_id, nombre, modelos, disponible, motivo in lectores.lista():
            detalle = modelos if disponible else f"{modelos} · {motivo}"
            filas.append(ft.Container(ft.Row([
                ft.Radio(value=driver_id),
                estilo.icono_caja(ft.Icons.USB if driver_id != "simulado" else ft.Icons.SCIENCE_OUTLINED,
                                  Marca.primario if disponible else estilo.GRIS, 36),
                ft.Column([ft.Row([ft.Text(nombre, size=14, weight=ft.FontWeight.W_600),
                                   estilo.insignia("Instalado" if disponible else "SDK no encontrado",
                                                   estilo.VERDE if disponible else estilo.AMBAR)], spacing=8),
                           secundario(detalle, 12)], spacing=2, expand=True)], spacing=12),
                border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT), border_radius=12, padding=12))
        self.lector.content.controls = filas
        if not lectores.DRIVERS["zkteco"].disponible()[0]:
            self.lector.value = "simulado"
        return ft.Column([
            secundario("Elige el lector de huellas. Con el ZK9500 (u otro modelo ZKTeco) instala antes el "
                       "controlador del SDK ZKFinger en este equipo. El simulador sirve para probar el sistema sin "
                       "un lector.", 13),
            self.lector, ft.Container(height=4), self.cargar_feriados,
            secundario("Se creará un «Horario general» de lunes a viernes, de 08:00 a 17:00 con refrigerio de "
                       "13:00 a 14:00 y 10 minutos de tolerancia. Puedes cambiarlo o crear otros en Horarios.", 12),
        ], spacing=12, scroll=ft.ScrollMode.AUTO)

    # ── Navegación ──

    def _error(self, texto_):
        self.error.value, self.error.visible = texto_, True
        actualizar(self.error)

    def _validar(self):
        if self.paso == 0:
            if len((self.nombre.value or "").strip()) < 2:
                return "Escribe el nombre de la empresa"
            if self.ruc.value and not re.fullmatch(r"(10|15|17|20)\d{9}", self.ruc.value):
                return "El RUC debe tener 11 dígitos y empezar con 10, 15, 17 o 20"
        if self.paso == 1:
            if len((self.admin_nombre.value or "").strip()) < 3:
                return "Escribe tu nombre"
            if len((self.admin_usuario.value or "").strip()) < 3:
                return "El usuario debe tener al menos 3 caracteres"
            problema = problema_contrasena(self.admin_clave.value or "", self.admin_usuario.value or "")
            if problema:
                return problema
            if self.admin_clave.value != self.admin_repetir.value:
                return "Las contraseñas no coinciden"
        return None

    def _mover(self, paso):
        if paso > 0 and (problema := self._validar()):
            self._error(problema)
            return
        self.paso += paso
        self._pintar()

    def _finalizar(self):
        app, db = self.app, self.app.db
        db.guardar_ajustes(empresa_nombre=self.nombre.value.strip(), empresa_ruc=(self.ruc.value or "").strip(),
                           empresa_direccion=(self.direccion.value or "").strip(), color_primario=self.color.valor,
                           lector_driver=self.lector.value or "zkteco", configurado=True)
        if self.logo:
            db.guardar_archivo("logo", self.logo, "image/png")
        db.crear_usuario(self.admin_usuario.value.strip(), self.admin_nombre.value.strip(), "admin",
                         self.admin_clave.value)
        if not db.horarios():
            db.guardar_horario("Horario general", 10, HORARIO_INICIAL)
        if self.cargar_feriados.value:
            for anio in (hoy().year, hoy().year + 1):
                for fecha, nombre in feriados.peru(anio):
                    db.guardar_feriado(fecha, nombre)
        cuenta, _ = db.autenticar(self.admin_usuario.value.strip(), self.admin_clave.value)
        app.iniciar_sesion(cuenta)
        app.evento("configuracion.inicial", f"Empresa: {self.nombre.value.strip()}")
        app.aplicar_marca()
        app.arrancar_lector()
        app.page.run_task(app._ciclo)
        app.mostrar_admin("personal")
        app.aviso("¡Listo! Ahora registra a tu personal y sus huellas.", tipo="ok", duracion=6000)
