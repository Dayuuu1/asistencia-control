"""Marco de la administración: barra lateral (marca, secciones, usuario) y barra de estado."""

import flet as ft

from nucleo import config
from nucleo.utils import iniciales

from . import estilo
from .app import ANCHO_LATERAL, SECCIONES
from .estilo import Marca, accion, actualizar, suave


def logo_marca(app, tam=38, fondo_claro=True):
    logo = app.logo()
    if logo:
        return ft.Container(width=tam, height=tam, border_radius=tam * 0.26, bgcolor="#FFFFFF" if fondo_claro else None,
                            padding=3, alignment=ft.Alignment.CENTER,
                            content=ft.Image(src=logo, fit=ft.BoxFit.CONTAIN, width=tam - 6, height=tam - 6))
    return ft.Container(width=tam, height=tam, border_radius=tam * 0.26, bgcolor=Marca.boton,
                        alignment=ft.Alignment.CENTER,
                        content=ft.Icon(ft.Icons.FINGERPRINT, size=tam * 0.62, color="#FFFFFF"))


class Shell:
    def __init__(self, app):
        self.app = app
        self.items = {}
        self.area = ft.Container(expand=True, bgcolor=ft.Colors.SURFACE_CONTAINER_LOW)
        self.lector_punto = estilo.punto(estilo.GRIS)
        self.lector_texto = ft.Text("", size=11.5, color=ft.Colors.ON_SURFACE_VARIANT)
        barra_estado = ft.Container(
            height=28, bgcolor=ft.Colors.SURFACE, padding=ft.Padding.symmetric(horizontal=16),
            border=ft.Border(top=ft.BorderSide(1, ft.Colors.OUTLINE_VARIANT)),
            content=ft.Row([
                self.lector_punto, self.lector_texto, ft.Container(expand=True),
                ft.Icon(ft.Icons.LOCK_OUTLINE, size=12, color=ft.Colors.ON_SURFACE_VARIANT),
                estilo.secundario("Datos locales y cifrados", 11.5),
                ft.Container(width=1, height=12, bgcolor=ft.Colors.OUTLINE_VARIANT),
                estilo.secundario(f"Equipo: {config.TERMINAL}", 11.5),
                ft.Container(width=1, height=12, bgcolor=ft.Colors.OUTLINE_VARIANT),
                estilo.secundario(f"{config.APP_NOMBRE} {config.APP_VERSION}", 11.5),
            ], spacing=10, vertical_alignment=ft.CrossAxisAlignment.CENTER))
        self.lateral = ft.Container(width=ANCHO_LATERAL, bgcolor=Marca.lateral, content=self._lateral())
        self.control = ft.Row([
            self.lateral,
            ft.Column([self.area, barra_estado], expand=True, spacing=0),
        ], expand=True, spacing=0, vertical_alignment=ft.CrossAxisAlignment.STRETCH)
        self.actualizar_lector()

    def _lateral(self):
        app = self.app
        ajustes = app.ajustes
        claro = "#F8FAFC"
        cabecera = ft.Container(ft.Row([
            logo_marca(app, 40),
            ft.Column([
                ft.Text(ajustes.get("empresa_nombre") or config.APP_NOMBRE, size=14.5, weight=ft.FontWeight.W_700,
                        color=claro, max_lines=2, overflow=ft.TextOverflow.ELLIPSIS),
                ft.Text("Control de asistencia", size=11.5, color=Marca.lateral_texto),
            ], spacing=1, expand=True, tight=True),
        ], spacing=12), padding=ft.Padding.only(left=18, right=12, top=20, bottom=16))

        items = []
        for clave, texto_, icono, icono_activo in SECCIONES:
            if app.puede(clave):
                items.append(self._item(clave, texto_, icono, icono_activo))

        marcar = ft.Container(
            ft.Row([ft.Icon(ft.Icons.FINGERPRINT, size=20, color="#FFFFFF"),
                    ft.Text("Modo marcación", size=13.5, weight=ft.FontWeight.W_600, color="#FFFFFF")], spacing=10,
                   alignment=ft.MainAxisAlignment.CENTER),
            bgcolor=Marca.boton, border_radius=10, height=42, on_click=accion(app.mostrar_kiosco), ink=True,
            tooltip="Pantalla para que el personal marque (Ctrl+L). Cierra la sesión.",
            margin=ft.Margin.symmetric(horizontal=14))

        usuario = app.usuario
        rol = config.ROLES[usuario["rol"]][0]
        menu = ft.PopupMenuButton(
            icon=ft.Icons.MORE_VERT, icon_color=Marca.lateral_texto, tooltip="Opciones de la cuenta",
            items=[
                ft.PopupMenuItem(content="Cambiar mi contraseña", icon=ft.Icons.PASSWORD,
                                 on_click=accion(self._cambiar_contrasena)),
                ft.PopupMenuItem(content="Cerrar sesión", icon=ft.Icons.LOGOUT,
                                 on_click=accion(app.cerrar_sesion, "Cierre manual")),
            ])
        tarjeta_usuario = ft.Container(ft.Row([
            ft.Container(width=34, height=34, border_radius=17, bgcolor=suave(Marca.primario, 0.35),
                         alignment=ft.Alignment.CENTER,
                         content=ft.Text(iniciales(*(usuario["nombre"].split(" ", 1) + [""])[:2]), size=12.5,
                                         weight=ft.FontWeight.W_700, color=claro)),
            ft.Column([ft.Text(usuario["nombre"], size=13, weight=ft.FontWeight.W_600, color=claro, max_lines=1,
                               overflow=ft.TextOverflow.ELLIPSIS),
                       ft.Text(rol, size=11, color=Marca.lateral_texto)], spacing=0, expand=True, tight=True),
            menu,
        ], spacing=10), padding=ft.Padding.only(left=16, right=6, top=10, bottom=12),
            border=ft.Border(top=ft.BorderSide(1, ft.Colors.with_opacity(0.08, "#FFFFFF"))))

        return ft.Column([
            cabecera,
            ft.Container(ft.Text("MENÚ", size=10.5, weight=ft.FontWeight.W_600, color=ft.Colors.with_opacity(
                0.45, "#FFFFFF"), style=ft.TextStyle(letter_spacing=1)), padding=ft.Padding.only(left=22, bottom=6)),
            ft.Column(items, spacing=3),
            ft.Container(expand=True),
            marcar,
            ft.Container(height=14),
            tarjeta_usuario,
        ], spacing=0, expand=True)

    def _item(self, clave, texto_, icono, icono_activo):
        indicador = ft.Container(width=3, height=20, border_radius=2, bgcolor=None)
        icono_c = ft.Icon(icono, size=20, color=Marca.lateral_texto)
        texto_c = ft.Text(texto_, size=13.5, color=Marca.lateral_texto, weight=ft.FontWeight.W_500)
        fila = ft.Container(
            ft.Row([indicador, icono_c, texto_c], spacing=12),
            height=42, border_radius=9, padding=ft.Padding.only(left=4, right=12),
            margin=ft.Margin.symmetric(horizontal=12), on_click=accion(self.app.ir, clave), ink=True)

        async def hover(e):
            if self.app.seccion != clave:
                fila.bgcolor = ft.Colors.with_opacity(0.06, "#FFFFFF") if e.data in (True, "true") else None
                actualizar(fila)
        fila.on_hover = hover
        self.items[clave] = (fila, indicador, icono_c, texto_c, icono, icono_activo)
        return fila

    def mostrar(self, clave, contenido):
        for k, (fila, indicador, icono_c, texto_c, icono, icono_activo) in self.items.items():
            activo = k == clave
            fila.bgcolor = ft.Colors.with_opacity(0.13, "#FFFFFF") if activo else None
            indicador.bgcolor = Marca.acento_oscuro if activo else None
            icono_c.name = icono_activo if activo else icono
            icono_c.color = "#FFFFFF" if activo else Marca.lateral_texto
            texto_c.color = "#FFFFFF" if activo else Marca.lateral_texto
            texto_c.weight = ft.FontWeight.W_600 if activo else ft.FontWeight.W_500
        self.area.content = contenido

    def actualizar_lector(self):
        servicio = self.app.servicio
        color = {"listo": estilo.VERDE, "conectando": estilo.AMBAR, "desconectado": estilo.ROJO}.get(
            servicio.estado, estilo.GRIS)
        self.lector_punto.bgcolor = color
        texto_ = {"listo": f"Lector listo · {servicio.mensaje}", "conectando": "Conectando con el lector…",
                  "desconectado": f"Lector desconectado · {servicio.mensaje}"}.get(servicio.estado, "Lector detenido")
        self.lector_texto.value = texto_
        actualizar(self.lector_punto, self.lector_texto)

    def _cambiar_contrasena(self):
        from .acceso import dialogo_cambiar_contrasena
        dialogo_cambiar_contrasena(self.app, self.app.usuario)
