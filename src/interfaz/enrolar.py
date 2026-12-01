"""Registro de huellas de un trabajador.

Mientras la ventana está abierta, el lector trabaja para ella (no registra marcas). Por cada dedo:
1. Se pone el dedo 3 veces (lo que pide el SDK); cada lectura se compara con la anterior.
2. En la primera lectura se revisa que esa huella no pertenezca a otra persona (1:N).
3. Las 3 lecturas se unen en una plantilla de registro, que se guarda cifrada. La imagen solo se muestra.
"""

import flet as ft

from nucleo import config
from nucleo.lectores.simulado import LectorSimulado
from nucleo.utils import fh_desde

from . import estilo
from .estilo import Marca, accion, actualizar, boton, secundario
from .medios import png_huella

MANOS = [("Mano izquierda", [0, 1, 2, 3, 4]), ("Mano derecha", [5, 6, 7, 8, 9])]
CORTOS = ["Meñique", "Anular", "Medio", "Índice", "Pulgar", "Pulgar", "Índice", "Medio", "Anular", "Meñique"]


class DialogoHuellas:
    def __init__(self, app, empleado, al_cerrar=None):
        self.app = app
        self.db = app.db
        self.servicio = app.servicio
        self.empleado = empleado
        self.al_cerrar = al_cerrar
        self.dedo = None
        self.capturas = []
        self.activo = False
        self._simulada = None
        self._anterior = None
        self.manos = ft.Column(spacing=14)
        self.registradas = ft.Column(spacing=6)
        self.imagen = ft.Container(width=210, height=250, border_radius=14, bgcolor=ft.Colors.SURFACE_CONTAINER_LOW,
                                   border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT), alignment=ft.Alignment.CENTER,
                                   content=ft.Icon(ft.Icons.FINGERPRINT, size=110,
                                                   color=ft.Colors.with_opacity(0.25, Marca.primario)))
        self.pasos = ft.Row(spacing=10, alignment=ft.MainAxisAlignment.CENTER)
        self.instruccion = ft.Text("", size=16, weight=ft.FontWeight.W_600, text_align=ft.TextAlign.CENTER)
        self.detalle = secundario("", 12.5, text_align=ft.TextAlign.CENTER)
        self.boton_iniciar = boton("Iniciar registro", ft.Icons.PLAY_ARROW, accion(self._iniciar), "primario")
        self.boton_simular = boton("Simular lectura", ft.Icons.TOUCH_APP_OUTLINED, accion(self._simular), "tonal",
                                   tooltip="Solo con el lector simulado")
        self.boton_simular.visible = self.servicio.es_simulado
        self.lector_estado = ft.Row(spacing=6)

    def abrir(self):
        e = self.empleado
        self._pintar_manos()
        self._pintar_pasos()
        self._estado("Elija un dedo", "Recomendado: el índice de cada mano. Así puede marcar aunque se lastime uno.")
        self._pintar_lector()
        izquierda = ft.Column([
            estilo.etiqueta("1. Elija el dedo"), self.manos,
            ft.Container(height=4), estilo.etiqueta("Huellas registradas"), self.registradas,
        ], spacing=10, width=380, scroll=ft.ScrollMode.AUTO)
        derecha = ft.Container(ft.Column([
            estilo.etiqueta("2. Lecturas"), self.lector_estado, self.imagen, self.pasos, self.instruccion, self.detalle,
            ft.Row([self.boton_iniciar, self.boton_simular], alignment=ft.MainAxisAlignment.CENTER, spacing=8),
        ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=12), expand=True,
            bgcolor=ft.Colors.SURFACE_CONTAINER_LOW, border_radius=14, padding=20)
        self.app.dialogo(f"Huellas de {e['nombres']} {e['apellidos']}",
                         ft.Row([izquierda, derecha], spacing=20, vertical_alignment=ft.CrossAxisAlignment.START,
                                height=520),
                         [boton("Listo", ft.Icons.CHECK, accion(self._cerrar), "primario")], ancho=860,
                         icono=ft.Icons.FINGERPRINT)
        # El lector pasa a esta ventana solo cuando ya está abierta (si algo fallara antes, sigue marcando).
        self._anterior = self.servicio.consumir(self._captura)

    def _cerrar(self):
        self.servicio.consumir(self.app._procesar_captura)
        self.app.cerrar_dialogo()
        if self.al_cerrar:
            self.al_cerrar()

    # ── Pintar ──

    def _registradas(self):
        return {h["dedo"]: h for h in self.db.huellas(self.empleado["id"]) if h["formato"] == self.servicio.formato}

    def _pintar_manos(self):
        registradas = self._registradas()
        bloques = []
        for nombre_mano, dedos in MANOS:
            chips = []
            for d in dedos:
                elegido, hecho = d == self.dedo, d in registradas
                color = estilo.VERDE if hecho else Marca.primario
                chips.append(ft.Container(
                    ft.Column([ft.Icon(ft.Icons.CHECK_CIRCLE if hecho else ft.Icons.FINGERPRINT, size=22,
                                       color="#FFFFFF" if elegido else color),
                               ft.Text(CORTOS[d], size=11, color="#FFFFFF" if elegido else None,
                                       weight=ft.FontWeight.W_600 if elegido else None)],
                              horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=3, tight=True),
                    width=66, height=66, border_radius=12, alignment=ft.Alignment.CENTER, ink=True,
                    bgcolor=estilo.fondo_blanco(color) if elegido else estilo.suave(color, 0.10),
                    border=ft.Border.all(1.5, color) if elegido or hecho else None,
                    on_click=accion(self._elegir, d), disabled=self.activo,
                    tooltip=config.DEDOS[d] + (" · registrada" if hecho else "")))
            bloques.append(ft.Column([secundario(nombre_mano, 12), ft.Row(chips, spacing=7)], spacing=6))
        self.manos.controls = bloques
        filas = []
        for d, h in sorted(registradas.items()):
            filas.append(ft.Container(ft.Row([
                ft.Icon(ft.Icons.FINGERPRINT, color=estilo.VERDE, size=20),
                ft.Column([ft.Text(config.DEDOS[d], size=13, weight=ft.FontWeight.W_600),
                           secundario(f"Registrada el {fh_desde(h['creado']):%d/%m/%Y %H:%M}", 11.5)], spacing=0,
                          expand=True),
                estilo.boton_icono(ft.Icons.DELETE_OUTLINE, "Borrar esta huella", accion(self._borrar, h), 18),
            ], spacing=10), padding=ft.Padding.symmetric(horizontal=10, vertical=6), border_radius=10,
                border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT)))
        otras = [h for h in self.db.huellas(self.empleado["id"]) if h["formato"] != self.servicio.formato]
        if otras:
            filas.append(secundario(f"Además tiene {len(otras)} huella(s) de otro tipo de lector.", 11.5))
        self.registradas.controls = filas or [ft.Container(ft.Row([
            ft.Icon(ft.Icons.INFO_OUTLINE, size=18, color=estilo.AMBAR),
            secundario("Todavía no tiene huellas: no podrá marcar con el lector hasta registrar al menos una.",
                       12.5, color=estilo.AMBAR, expand=True)], spacing=8),
            padding=10, border_radius=10, bgcolor=estilo.suave(estilo.AMBAR, 0.08))]
        actualizar(self.manos, self.registradas)

    def _pintar_pasos(self):
        total = self.servicio.capturas_registro
        self.pasos.controls = []
        for i in range(total):
            hecho = i < len(self.capturas)
            actual = self.activo and i == len(self.capturas)
            self.pasos.controls.append(ft.Container(
                ft.Icon(ft.Icons.CHECK, size=16, color="#FFFFFF") if hecho else
                ft.Text(str(i + 1), size=13, weight=ft.FontWeight.W_700,
                        color=Marca.primario if actual else ft.Colors.ON_SURFACE_VARIANT),
                width=32, height=32, border_radius=16, alignment=ft.Alignment.CENTER,
                bgcolor=estilo.VERDE if hecho else (estilo.suave(Marca.primario, 0.14) if actual else
                                                    ft.Colors.SURFACE_CONTAINER),
                border=ft.Border.all(2, Marca.primario) if actual else None))
        actualizar(self.pasos)

    def _pintar_lector(self):
        estado = self.servicio.estado
        color = estilo.VERDE if estado == "listo" else estilo.ROJO
        self.lector_estado.controls = [estilo.punto(color), secundario(
            f"Lector listo · {self.servicio.info.modelo if self.servicio.info else ''}" if estado == "listo"
            else f"Lector no disponible · {self.servicio.mensaje}", 12)]
        actualizar(self.lector_estado)

    def _estado(self, instruccion, detalle="", color=None):
        self.instruccion.value = instruccion
        self.instruccion.color = color
        self.detalle.value = detalle
        actualizar(self.instruccion, self.detalle)

    # ── Acciones ──

    def _elegir(self, dedo):
        if self.activo:
            return
        self.dedo = dedo
        self.capturas = []
        self._pintar_manos()
        self._pintar_pasos()
        ya = dedo in self._registradas()
        self._estado(config.DEDOS[dedo], "Ya está registrada: si continúa, se reemplaza." if ya else
                     "Pulse «Iniciar registro» y siga las indicaciones.")

    def _iniciar(self):
        if self.dedo is None:
            self._estado("Primero elija un dedo", "", estilo.AMBAR)
            return
        if self.servicio.estado != "listo":
            self._estado("El lector no está disponible", self.servicio.mensaje, estilo.ROJO)
            return
        self.activo = True
        self.capturas = []
        self._simulada = LectorSimulado.nueva_plantilla() if self.servicio.es_simulado else None
        self.boton_iniciar.content = "Reiniciar"
        self.boton_iniciar.icon = ft.Icons.RESTART_ALT
        actualizar(self.boton_iniciar)
        self._pintar_manos()
        self._pintar_pasos()
        self._pedir()

    def _pedir(self):
        n, total = len(self.capturas) + 1, self.servicio.capturas_registro
        self._estado(f"Coloque el {config.DEDOS[self.dedo].lower()} en el lector ({n} de {total})",
                     "Apoye la yema completa, sin presionar demasiado. Levántelo después de cada lectura.")

    def _simular(self):
        if self.activo and self._simulada:
            self.servicio.poner_dedo(self._simulada)
        elif not self.activo:
            self._estado("Primero pulse «Iniciar registro»", "", estilo.AMBAR)

    def _captura(self, captura):
        """Hilo del lector."""
        self.app.despachar(self._procesar, captura)

    def _procesar(self, captura):
        imagen = png_huella(captura.imagen, captura.ancho, captura.alto)
        if imagen:
            self.imagen.content = ft.Image(src=imagen, width=200, height=240, fit=ft.BoxFit.CONTAIN)
            actualizar(self.imagen)
        if not self.activo:
            self._estado("Lectura recibida", "Elija un dedo y pulse «Iniciar registro» para registrarla.")
            return
        plantilla = captura.plantilla
        if self.capturas and self.servicio.comparar(plantilla, self.capturas[-1]) <= 0:
            self.servicio.senal(False)
            self._estado("No coincide con la lectura anterior", "Use el mismo dedo y apóyelo de la misma forma.",
                         estilo.ROJO)
            return
        if not self.capturas:
            duplicado = self._duplicado(plantilla)
            if duplicado:
                self.servicio.senal(False)
                self._reiniciar_estado()
                self._estado("Esta huella ya está registrada", duplicado, estilo.ROJO)
                return
        self.capturas.append(plantilla)
        self.servicio.senal(True)
        self._pintar_pasos()
        if len(self.capturas) < self.servicio.capturas_registro:
            self._pedir()
            return
        try:
            registro = self.servicio.fusionar(self.capturas)
        except Exception as e:
            self._reiniciar_estado()
            self._estado("No se pudieron unir las lecturas", f"{e}. Vuelva a intentarlo.", estilo.ROJO)
            return
        anterior = self._registradas().get(self.dedo)
        huella_id = self.db.guardar_huella(self.empleado["id"], self.dedo, self.servicio.formato, registro,
                                           captura.calidad)
        if anterior:
            self.servicio.quitar(anterior["id"])
        self.servicio.agregar(huella_id, self.empleado["id"], registro)
        self.app.evento("huella.registrar", f"{self.empleado['codigo']}: {config.DEDOS[self.dedo]}")
        dedo = self.dedo
        self._reiniciar_estado()
        self._estado("¡Huella registrada!", f"{config.DEDOS[dedo]} listo. Puede registrar otro dedo.", estilo.VERDE)

    def _duplicado(self, plantilla):
        resultado = self.servicio.identificar(plantilla)
        if not resultado:
            return None
        empleado_id, huella_id, _ = resultado
        if empleado_id == self.empleado["id"]:
            propia = next((h for h in self.db.huellas(empleado_id) if h["id"] == huella_id), None)
            if propia and propia["dedo"] == self.dedo:
                return None  # se está volviendo a registrar el mismo dedo
            return f"Ya está registrada como {config.DEDOS[propia['dedo']].lower() if propia else 'otro dedo'}."
        otro = self.db.empleado(empleado_id)
        return f"Pertenece a {otro['nombres']} {otro['apellidos']} ({otro['codigo']})." if otro else \
            "Pertenece a otro trabajador."

    def _reiniciar_estado(self):
        self.activo = False
        self.capturas = []
        self.boton_iniciar.content = "Iniciar registro"
        self.boton_iniciar.icon = ft.Icons.PLAY_ARROW
        actualizar(self.boton_iniciar)
        self._pintar_manos()
        self._pintar_pasos()

    def _borrar(self, huella):
        def borrar():
            self.db.borrar_huella(huella["id"])
            self.servicio.quitar(huella["id"])
            self.app.evento("huella.borrar", f"{self.empleado['codigo']}: {config.DEDOS[huella['dedo']]}")
            self._pintar_manos()
        self.app.dialogo("¿Borrar la huella?", ft.Text(f"Se borra el {config.DEDOS[huella['dedo']].lower()}.",
                                                       size=13.5), [
            boton("Cancelar", on_click=accion(self.app.cerrar_dialogo), tipo="fantasma"),
            boton("Borrar", on_click=accion(lambda: (self.app.cerrar_dialogo(), borrar())), tipo="peligro")],
            icono=ft.Icons.DELETE_OUTLINE, color_icono=estilo.ROJO, ancho=360)
