"""Aplicación: arranque, sesión, navegación entre el modo marcación y la administración, y servicios comunes.

- Modo marcación (kiosco): pantalla del personal, sin sesión. Para administrar se inicia sesión.
- Administración: barra lateral con las secciones que permite el rol (config.PERMISOS).
- El lector trabaja siempre en segundo plano: aunque alguien esté en la administración, las marcas se
  registran y se avisan con una notificación. La ventana de registro de huellas toma el lector mientras
  está abierta.
- La sesión se cierra sola tras el tiempo de inactividad configurado (vuelve al modo marcación).
- Cerrar la ventana desde el modo marcación pide una cuenta de administrador.
"""

import asyncio
import logging
import os
import threading
import time
from datetime import date
from logging.handlers import RotatingFileHandler

import flet as ft

from nucleo import config, respaldo
from nucleo.asistencia import Registrador
from nucleo.basedatos import BaseDatos
from nucleo.lectores.servicio import ServicioLector
from nucleo.seguridad import Boveda, ClaveIlegible
from nucleo.utils import ahora, fh_texto, hoy

from . import estilo
from .estilo import Marca, accion, actualizar, boton, secundario

log = logging.getLogger("huellacontrol")

SECCIONES = [
    ("panel", "Panel", ft.Icons.DASHBOARD_OUTLINED, ft.Icons.DASHBOARD),
    ("personal", "Personal", ft.Icons.GROUPS_OUTLINED, ft.Icons.GROUPS),
    ("horarios", "Horarios", ft.Icons.SCHEDULE_OUTLINED, ft.Icons.SCHEDULE),
    ("asistencia", "Asistencia", ft.Icons.EVENT_AVAILABLE_OUTLINED, ft.Icons.EVENT_AVAILABLE),
    ("remuneraciones", "Remuneraciones", ft.Icons.PAYMENTS_OUTLINED, ft.Icons.PAYMENTS),
    ("reportes", "Reportes", ft.Icons.ASSESSMENT_OUTLINED, ft.Icons.ASSESSMENT),
    ("ajustes", "Ajustes", ft.Icons.SETTINGS_OUTLINED, ft.Icons.SETTINGS),
]
ANCHO_LATERAL = 244


def _registro_de_eventos():
    os.makedirs(config.DATOS_DIR, exist_ok=True)
    raiz = logging.getLogger("huellacontrol")
    if not raiz.handlers:
        manejador = RotatingFileHandler(config.REGISTRO_PATH, maxBytes=1_000_000, backupCount=3, encoding="utf-8")
        manejador.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
        raiz.addHandler(manejador)
        raiz.setLevel(logging.INFO)


class App:
    def __init__(self, page: ft.Page):
        _registro_de_eventos()
        self.page = page
        self.boveda = self.db = None
        self.error_clave = None
        try:
            self.boveda = Boveda()
        except ClaveIlegible as e:
            self.error_clave = str(e)
            log.error("Clave del equipo ilegible: %s", e)
        if self.boveda:
            self.db = BaseDatos(self.boveda)
            self.ajustes = self.db.ajustes()
        else:
            self.ajustes = dict(config.AJUSTES_DEFECTO)
        self.usuario = None
        self.tipo_forzado = None
        self.vista = None               # "kiosco" | "admin" | "bienvenida"
        self.seccion = "panel"
        self.secciones = {}
        self._ultimo_uso = time.monotonic()
        self._cerrando = False
        self._dia = hoy()

        estilo.al_actividad = self._actividad
        estilo.al_error = self._error_inesperado
        self._pila = []                 # diálogos abiertos por la app (los avisos van aparte)
        self.selector = ft.FilePicker()
        Marca.fijar(self.ajustes["color_primario"])
        page.title = self.titulo_ventana()
        page.padding = 0
        page.spacing = 0
        page.theme = estilo.tema(Marca.primario)
        page.dark_theme = estilo.tema(Marca.primario, oscuro=True)
        page.theme_mode = ft.ThemeMode.DARK if self.ajustes.get("tema") == "dark" else ft.ThemeMode.LIGHT
        page.bgcolor = ft.Colors.SURFACE_CONTAINER_LOW
        try:
            page.locale_configuration = ft.LocaleConfiguration(
                supported_locales=[ft.Locale("es", "PE"), ft.Locale("es"), ft.Locale("en", "US")],
                current_locale=ft.Locale("es", "PE"))
        except (AttributeError, TypeError):
            pass
        page.on_keyboard_event = self._tecla
        page.on_disconnect = self._desconectado
        if not page.web:
            page.window.prevent_close = True
            page.window.on_event = self._evento_ventana

        self.servicio = ServicioLector(self.db, self._aviso_lector) if self.db else None
        self.registrador = Registrador(self.db) if self.db else None
        self.raiz = ft.Container(expand=True)
        page.add(self.raiz)

    # ── Arranque ──

    async def iniciar(self):
        if self.error_clave:
            from .acceso import pantalla_clave_ilegible
            self.raiz.content = pantalla_clave_ilegible(self, self.error_clave)
            self.page.update()
            return
        if not self.db.hay_usuarios():
            from .bienvenida import Bienvenida
            self.vista = "bienvenida"
            self.raiz.content = Bienvenida(self).control
            self.page.update()
            return
        self.arrancar_lector()
        if self.ajustes.get("iniciar_en") == "administracion":
            self.mostrar_kiosco()
            self.pedir_acceso()
        else:
            self.mostrar_kiosco()
        self.page.run_task(self._ciclo)

    def arrancar_lector(self):
        self.servicio.consumir(self._procesar_captura)
        self.servicio.iniciar()

    def titulo_ventana(self):
        empresa = self.ajustes.get("empresa_nombre") or ""
        return f"{empresa} · Control de asistencia" if empresa else config.APP_NOMBRE

    def recargar_ajustes(self):
        self.ajustes = self.db.ajustes()
        return self.ajustes

    def aplicar_marca(self):
        """Se cambió el color, el tema o los datos de la empresa: se vuelve a pintar todo."""
        self.recargar_ajustes()
        Marca.fijar(self.ajustes["color_primario"])
        self.page.theme = estilo.tema(Marca.primario)
        self.page.dark_theme = estilo.tema(Marca.primario, oscuro=True)
        self.page.theme_mode = ft.ThemeMode.DARK if self.ajustes.get("tema") == "dark" else ft.ThemeMode.LIGHT
        self.page.title = self.titulo_ventana()
        self.secciones = {}
        self._kiosco = None
        if self.vista == "admin":
            self.mostrar_admin(self.seccion)
        elif self.vista == "kiosco":
            self.mostrar_kiosco()
        self.page.update()

    # ── Vistas ──

    def mostrar_kiosco(self):
        from .kiosco import Kiosco
        if self.usuario:
            self.cerrar_sesion(volver=False)
        if self.servicio:
            self.servicio.consumir(self._procesar_captura)  # por si quedó abierta la ventana de huellas
        self.vista = "kiosco"
        if not getattr(self, "_kiosco", None):
            self._kiosco = Kiosco(self)
        self.raiz.content = self._kiosco.control
        self.page.update()
        self._kiosco.al_mostrar()
        if self.ajustes.get("kiosco_pantalla_completa") and not self.page.web:
            self.page.window.full_screen = True
            self.page.update()

    @property
    def kiosco(self):
        return getattr(self, "_kiosco", None) if self.vista == "kiosco" else None

    def mostrar_admin(self, seccion=None):
        if not self.usuario:
            self.pedir_acceso()
            return
        from .shell import Shell
        if self.page.window.full_screen and not self.page.web:
            self.page.window.full_screen = False
        self.vista = "admin"
        self.shell = Shell(self)
        self.raiz.content = self.shell.control
        self.ir(seccion or self.seccion or "panel")

    def puede(self, permiso):
        return bool(self.usuario) and permiso in config.PERMISOS.get(self.usuario["rol"], set())

    def ir(self, seccion):
        if not self.puede(seccion):
            seccion = "panel"
        self.seccion = seccion
        if seccion not in self.secciones:
            self.secciones[seccion] = self._crear_seccion(seccion)
        vista = self.secciones[seccion]
        self.shell.mostrar(seccion, vista.control)
        self.page.update()
        if hasattr(vista, "al_mostrar"):
            vista.al_mostrar()

    def _crear_seccion(self, clave):
        if clave == "panel":
            from .panel import Panel
            return Panel(self)
        if clave == "personal":
            from .personal import Personal
            return Personal(self)
        if clave == "horarios":
            from .horarios import Horarios
            return Horarios(self)
        if clave == "asistencia":
            from .asistencia import Asistencia
            return Asistencia(self)
        if clave == "reportes":
            from .reportes import Reportes
            return Reportes(self)
        if clave == "remuneraciones":
            from .remuneraciones import Remuneraciones
            return Remuneraciones(self)
        from .ajustes import Ajustes
        return Ajustes(self)

    def seccion_viva(self, clave):
        """La sección si está a la vista (para refrescarla tras una marca)."""
        if self.vista == "admin" and self.seccion == clave:
            return self.secciones.get(clave)
        return None

    # ── Sesión ──

    def pedir_acceso(self, al_entrar=None, titulo="Iniciar sesión", solo_admin=False):
        from .acceso import dialogo_acceso
        dialogo_acceso(self, al_entrar or (lambda: self.mostrar_admin("panel")), titulo, solo_admin)

    def iniciar_sesion(self, usuario):
        self.usuario = usuario
        self._ultimo_uso = time.monotonic()
        self.evento("sesion.inicio", f"Rol: {config.ROLES[usuario['rol']][0]}")

    def cerrar_sesion(self, motivo="", volver=True):
        if self.usuario:
            self.evento("sesion.fin", motivo)
        self.usuario = None
        self.secciones = {}
        if volver:
            self.mostrar_kiosco()

    def evento(self, accion_, detalle=""):
        try:
            self.db.evento(self.usuario["usuario"] if self.usuario else None, accion_, detalle)
        except Exception:
            log.exception("Bitácora")

    def _actividad(self):
        self._ultimo_uso = time.monotonic()

    def reabrir_datos(self, paquete):
        """Restaura un respaldo sin cerrar el programa: detiene el lector, reemplaza la base y vuelve a empezar."""
        self.servicio.detener()
        self.db.cerrar()
        try:
            respaldo.restaurar(paquete, self.boveda)
        finally:
            self.db = BaseDatos(self.boveda)
            self.servicio = ServicioLector(self.db, self._aviso_lector)
            self.registrador = Registrador(self.db)
        self.db.evento(None, "respaldo.restaurado", f"Desde {paquete['manifiesto'].get('terminal')}")
        self.usuario = None
        self.vista = None  # los usuarios pudieron cambiar: se vuelve al modo marcación sin sesión
        self.cerrar_dialogos()
        self.arrancar_lector()
        self.aplicar_marca()
        self.mostrar_kiosco()

    # ── Lector ──

    def _aviso_lector(self, estado, mensaje, info):
        self.despachar(self._estado_lector)

    def _estado_lector(self):
        if self.kiosco:
            self.kiosco.actualizar_lector()
        if self.vista == "admin" and getattr(self, "shell", None):
            self.shell.actualizar_lector()
        ajustes = self.secciones.get("ajustes")
        if ajustes and hasattr(ajustes, "actualizar_lector"):
            ajustes.actualizar_lector()

    def _procesar_captura(self, captura):
        """Hilo del lector: identifica la huella y registra la marca."""
        resultado = self.servicio.identificar(captura.plantilla)
        if not resultado:
            self.servicio.senal(False)
            self.despachar(self._mostrar_marca, None)
            return
        empleado_id, _, puntos = resultado
        res = self.registrador.marcar(empleado_id, "huella", puntos, tipo=self.tipo_forzado)
        self.servicio.senal(res.ok or res.repetida)
        self.despachar(self._mostrar_marca, res)

    def marcar_con_pin(self, empleado_id):
        res = self.registrador.marcar(empleado_id, "pin", tipo=self.tipo_forzado)
        self._mostrar_marca(res)
        return res

    def _mostrar_marca(self, res):
        if res is not None and res.ok:
            log.info("Marca %s de %s", res.tipo, res.empleado["codigo"])
        self.tipo_forzado = None
        if self.kiosco:
            self.kiosco.mostrar_resultado(res)
            return
        if res is None:
            self.aviso("Huella no reconocida en el lector", tipo="error")
        elif res.ok:
            e = res.empleado
            self.aviso(f"{res.momento:%H:%M} · {config.TIPOS_MARCA[res.tipo]} · {e['apellidos']}, {e['nombres']}",
                       tipo="ok")
        else:
            self.aviso(res.mensaje, tipo="aviso")
        for clave in ("panel", "asistencia"):
            vista = self.seccion_viva(clave)
            if vista and hasattr(vista, "refrescar"):
                vista.refrescar()

    # ── Ciclo de fondo ──

    async def _ciclo(self):
        """Cada 20 s: bloqueo por inactividad, cambio de día y respaldos automáticos."""
        threading.Thread(target=self._respaldos_automaticos, daemon=True).start()
        while not self._cerrando:
            await asyncio.sleep(20)
            try:
                minutos = int(self.ajustes.get("bloqueo_inactividad_min") or 0)
                if self.usuario and minutos and time.monotonic() - self._ultimo_uso > minutos * 60:
                    self.cerrar_dialogos()
                    self.cerrar_sesion("Cierre automático por inactividad")
                    self.aviso("La sesión se cerró por inactividad", tipo="info")
                if hoy() != self._dia:
                    self._dia = hoy()
                    if self.kiosco:
                        self.kiosco.al_mostrar()
                    threading.Thread(target=self._respaldos_automaticos, daemon=True).start()
            except Exception:
                log.exception("Ciclo de fondo")

    def _respaldos_automaticos(self):
        ajustes = self.db.ajustes()
        hoy_texto = str(hoy())
        if ajustes.get("respaldo_local", True):
            try:
                if respaldo.copia_local(self.db, self.boveda):
                    self.db.guardar_ajustes(respaldo_ultimo=fh_texto(ahora()))
            except Exception:
                log.exception("Copia local")
        carpeta, clave = ajustes.get("respaldo_carpeta"), ajustes.get("respaldo_clave")
        if carpeta and clave and not str(ajustes.get("respaldo_externo_ultimo") or "").startswith(hoy_texto):
            try:
                respaldo.copia_externa(self.db, self.boveda, carpeta, self.boveda.revelar(clave),
                                       ajustes.get("empresa_nombre"))
                self.db.guardar_ajustes(respaldo_externo_ultimo=fh_texto(ahora()))
                self.db.evento(None, "respaldo.automatico", carpeta)
            except Exception as e:
                log.warning("Respaldo externo: %s", e)

    # ── Ventana y teclado ──

    async def _evento_ventana(self, e):
        if e.type != ft.WindowEventType.CLOSE:
            return
        if self.vista == "kiosco" and self.db and self.db.hay_usuarios():
            self.pedir_acceso(lambda: self.page.run_task(self.salir), "Cerrar el programa", solo_admin=True)
        else:
            await self.salir()

    async def _desconectado(self, _=None):
        """Modo web (pruebas): la sesión se cerró en el navegador; se liberan su lector y su reloj."""
        self._cerrando = True
        if self.servicio:
            self.servicio.detener()

    async def salir(self):
        self._cerrando = True
        try:
            if self.servicio:
                self.servicio.detener()
            if self.db:
                if self.usuario:
                    self.evento("sesion.fin", "Programa cerrado")
                self.db.cerrar()
        except Exception:
            log.exception("Cerrar")
        await self.page.window.destroy()

    async def _tecla(self, e: ft.KeyboardEvent):
        self._actividad()
        if e.key == "F11" and self.vista == "admin":
            self.page.window.full_screen = not self.page.window.full_screen
            self.page.update()
        elif e.ctrl and e.key == "L" and self.vista == "admin":
            self.mostrar_kiosco()
        elif self.vista == "kiosco" and self.kiosco:
            self.kiosco.tecla(e)
        elif self.vista == "admin":
            vista = self.secciones.get(self.seccion)
            if vista and hasattr(vista, "tecla"):
                vista.tecla(e)

    # ── Diálogos y avisos ──

    def dialogo(self, titulo, contenido, acciones, ancho=460, icono=None, color_icono=ft.Colors.PRIMARY,
                modal=True):
        cabecera = ft.Row([estilo.icono_caja(icono, color_icono if isinstance(color_icono, str) and
                                             color_icono.startswith("#") else Marca.primario, 34),
                           ft.Text(titulo, size=17, weight=ft.FontWeight.W_700, expand=True)],
                          spacing=12) if icono else ft.Text(titulo, size=17, weight=ft.FontWeight.W_700)
        if isinstance(contenido, ft.Column) and contenido.horizontal_alignment in (None,
                                                                              ft.CrossAxisAlignment.START):
            contenido.horizontal_alignment = ft.CrossAxisAlignment.STRETCH  # los campos ocupan todo el ancho
        dialogo = ft.AlertDialog(
            modal=modal, title=cabecera, content=ft.Container(contenido, width=ancho), actions=acciones,
            shape=ft.RoundedRectangleBorder(radius=14), bgcolor=ft.Colors.SURFACE,
            title_padding=ft.Padding.only(left=24, right=24, top=22, bottom=4),
            content_padding=ft.Padding.only(left=24, right=24, top=12, bottom=6),
            actions_padding=ft.Padding.only(left=24, right=24, top=10, bottom=20))
        self.page.show_dialog(dialogo)
        self._pila.append(dialogo)
        return dialogo

    def cerrar_dialogo(self):
        """Cierra el último diálogo de la app. No usa page.pop_dialog(): ese cierra lo último que se abrió,
        y si en ese momento hay un aviso (SnackBar) visible, cerraría el aviso en lugar del diálogo."""
        while self._pila:
            dialogo = self._pila.pop()
            if dialogo.open:
                dialogo.open = False
                actualizar(dialogo)
                return

    def cerrar_dialogos(self):
        while self._pila:
            self.cerrar_dialogo()

    def _error_inesperado(self, error):
        self.aviso(f"Ocurrió un error inesperado ({type(error).__name__}). Se guardó el detalle en el registro de "
                   "eventos; puedes seguir trabajando.", tipo="error", duracion=7000)

    def confirmar(self, titulo, texto_, texto_boton, al_si, peligro=True, icono=ft.Icons.HELP_OUTLINE):
        async def si(_=None):
            self.cerrar_dialogo()
            al_si()
        self.dialogo(titulo, ft.Text(texto_, size=13.5), [
            boton("Cancelar", on_click=accion(self.cerrar_dialogo), tipo="fantasma"),
            boton(texto_boton, on_click=si, tipo="peligro" if peligro else "primario"),
        ], icono=icono, color_icono=estilo.ROJO if peligro else Marca.primario)

    def pedir_motivo(self, titulo, texto_, al_aceptar, boton_texto="Aceptar", minimo=5):
        """Diálogo que exige escribir un motivo (correcciones y anulaciones quedan justificadas)."""
        campo_motivo = estilo.campo("Motivo", multiline=True, min_lines=2, max_lines=4, max_length=300)

        async def aceptar(_=None):
            motivo = (campo_motivo.value or "").strip()
            if len(motivo) < minimo:
                campo_motivo.error = f"Escribe un motivo (al menos {minimo} caracteres)"
                actualizar(campo_motivo)
                return
            self.cerrar_dialogo()
            al_aceptar(motivo)

        self.dialogo(titulo, ft.Column([ft.Text(texto_, size=13), campo_motivo], tight=True, spacing=12), [
            boton("Cancelar", on_click=accion(self.cerrar_dialogo), tipo="fantasma"),
            boton(boton_texto, on_click=aceptar, tipo="primario")], icono=ft.Icons.EDIT_NOTE)

    def aviso(self, texto_, tipo="info", accion_texto=None, al_accion=None, duracion=4000):
        colores = {"ok": estilo.VERDE, "error": estilo.ROJO, "aviso": estilo.AMBAR, "info": Marca.primario}
        iconos = {"ok": ft.Icons.CHECK_CIRCLE, "error": ft.Icons.ERROR, "aviso": ft.Icons.WARNING_AMBER_ROUNDED,
                  "info": ft.Icons.INFO}
        snack = ft.SnackBar(
            content=ft.Row([ft.Icon(iconos[tipo], color=colores[tipo], size=20),
                            ft.Text(texto_, size=13.5, color="#F8FAFC", expand=True)], spacing=10),
            duration=duracion, behavior=ft.SnackBarBehavior.FLOATING, width=560, bgcolor="#1E293B",
            shape=ft.RoundedRectangleBorder(radius=10), show_close_icon=accion_texto is None,
            close_icon_color="#CBD5E1")
        if accion_texto:
            snack.action = accion_texto

            async def ejecutar(_=None):
                al_accion()
            snack.on_action = ejecutar
        try:
            self.page.show_dialog(snack)
        except Exception:
            log.exception("Aviso")

    def despachar(self, funcion, *args):
        """Ejecuta `funcion` en el bucle de Flet (los hilos de trabajo llaman aquí)."""
        def envolver():
            try:
                funcion(*args)
            except Exception:
                log.exception("Tarea de interfaz")
        try:
            self.page.loop.call_soon_threadsafe(envolver)
        except (RuntimeError, AttributeError):
            pass  # la sesión ya terminó (ventana cerrada)

    def en_segundo_plano(self, trabajo, al_terminar=None, al_fallar=None):
        """Corre `trabajo()` en un hilo y entrega el resultado (o el error) en el bucle de la interfaz."""
        def correr():
            try:
                resultado = trabajo()
            except Exception as e:
                log.exception("Trabajo en segundo plano")
                if al_fallar:
                    self.despachar(al_fallar, e)
                else:
                    self.despachar(self.aviso, f"Error: {e}", "error")
                return
            if al_terminar:
                self.despachar(al_terminar, resultado)
        threading.Thread(target=correr, daemon=True).start()

    # ── Archivos ──

    async def elegir_archivo(self, titulo, extensiones):
        try:
            archivos = await self.selector.pick_files(dialog_title=titulo, file_type=ft.FilePickerFileType.CUSTOM,
                                                      allowed_extensions=list(extensiones), allow_multiple=False)
        except Exception as e:
            self.aviso(f"No se pudo abrir el selector: {e}", tipo="error")
            return None
        return archivos[0].path if archivos and archivos[0].path else None

    async def guardar_como(self, titulo, nombre, extensiones):
        os.makedirs(config.DOCUMENTOS_DIR, exist_ok=True)
        try:
            ruta = await self.selector.save_file(dialog_title=titulo, file_name=nombre,
                                                 initial_directory=config.DOCUMENTOS_DIR,
                                                 file_type=ft.FilePickerFileType.CUSTOM,
                                                 allowed_extensions=list(extensiones))
        except Exception as e:
            self.aviso(f"No se pudo abrir el selector: {e}", tipo="error")
            return None
        if ruta and not os.path.splitext(ruta)[1]:
            ruta += "." + extensiones[0]
        return ruta

    async def elegir_carpeta(self, titulo):
        try:
            return await self.selector.get_directory_path(dialog_title=titulo)
        except Exception as e:
            self.aviso(f"No se pudo abrir el selector: {e}", tipo="error")
            return None

    def logo(self):
        return self.db.archivo("logo") if self.db else None

    def hoy(self) -> date:
        return hoy()

    def secundario(self, texto_):
        return secundario(texto_)
