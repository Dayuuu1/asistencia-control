"""Inicio de sesión, cambio de contraseña y la pantalla de recuperación si la clave del equipo no se puede leer."""

import flet as ft

from nucleo import config
from nucleo.seguridad import problema_contrasena

from . import estilo
from .estilo import accion, actualizar, boton, campo, secundario, tarea


def dialogo_acceso(app, al_entrar, titulo="Iniciar sesión", solo_admin=False):
    usuario = campo("Usuario", icono=ft.Icons.PERSON_OUTLINE, autofocus=True)
    contrasena = campo("Contraseña", icono=ft.Icons.LOCK_OUTLINE, contrasena=True)
    error = ft.Text("", size=12.5, color=estilo.ROJO, visible=False)

    async def entrar(_=None):
        nombre, clave = (usuario.value or "").strip(), contrasena.value or ""
        if not nombre or not clave:
            error.value, error.visible = "Escribe tu usuario y tu contraseña", True
            actualizar(error)
            return
        ajustes = app.ajustes
        cuenta, motivo = app.db.autenticar(nombre, clave, int(ajustes.get("intentos_maximos") or 5),
                                           int(ajustes.get("bloqueo_minutos") or 5))
        if not cuenta:
            app.db.evento(None, "sesion.fallida", f"Usuario: {nombre[:40]}")
            error.value, error.visible = motivo, True
            contrasena.value = ""
            actualizar(error, contrasena)
            return
        if solo_admin and cuenta["rol"] != "admin":
            error.value, error.visible = "Se necesita una cuenta de administrador", True
            actualizar(error)
            return
        app.cerrar_dialogo()
        if solo_admin:
            app.db.evento(cuenta["usuario"], "programa.cerrar", "")
            al_entrar()
            return
        app.iniciar_sesion(cuenta)
        al_entrar()

    usuario.on_submit = tarea(entrar)
    contrasena.on_submit = tarea(entrar)
    texto_ = ("Para cerrar el programa ingresa una cuenta de administrador." if solo_admin else
              "Ingresa con tu cuenta para administrar el personal, los horarios y los reportes.")
    app.dialogo(titulo, ft.Column([secundario(texto_, 13), usuario, contrasena, error], tight=True, spacing=14), [
        boton("Cancelar", on_click=accion(app.cerrar_dialogo), tipo="fantasma"),
        boton("Entrar", ft.Icons.LOGIN, on_click=tarea(entrar), tipo="primario"),
    ], ancho=380, icono=ft.Icons.ADMIN_PANEL_SETTINGS_OUTLINED)


def dialogo_cambiar_contrasena(app, cuenta, propia=True):
    """Cambia la contraseña: la propia pide la actual; un administrador puede restablecer la de otro."""
    actual = campo("Contraseña actual", contrasena=True, autofocus=True) if propia else None
    nueva = campo("Nueva contraseña", contrasena=True, autofocus=not propia)
    repetir = campo("Repite la nueva contraseña", contrasena=True)
    error = ft.Text("", size=12.5, color=estilo.ROJO, visible=False)

    async def guardar(_=None):
        if propia and not app.db.verificar_contrasena_usuario(cuenta["id"], actual.value or ""):
            error.value, error.visible = "La contraseña actual no es correcta", True
        elif (problema := problema_contrasena(nueva.value or "", cuenta["usuario"])):
            error.value, error.visible = problema, True
        elif nueva.value != repetir.value:
            error.value, error.visible = "Las contraseñas no coinciden", True
        else:
            app.db.cambiar_contrasena(cuenta["id"], nueva.value)
            app.evento("usuario.contrasena", f"Cuenta: {cuenta['usuario']}")
            app.cerrar_dialogo()
            app.aviso("Contraseña actualizada", tipo="ok")
            return
        actualizar(error)

    campos = [c for c in (actual, nueva, repetir) if c]
    app.dialogo("Cambiar contraseña" if propia else f"Nueva contraseña para {cuenta['usuario']}", ft.Column([
        secundario("Al menos 8 caracteres, con letras y números.", 12.5), *campos, error], tight=True, spacing=14), [
        boton("Cancelar", on_click=accion(app.cerrar_dialogo), tipo="fantasma"),
        boton("Guardar", ft.Icons.CHECK, on_click=tarea(guardar), tipo="primario"),
    ], ancho=380, icono=ft.Icons.PASSWORD)


def pantalla_clave_ilegible(app, motivo):
    """La base existe pero la clave del equipo no abre (otra PC o Windows reinstalado)."""
    from nucleo import respaldo

    async def restaurar(_=None):
        ruta = await app.elegir_archivo("Elige el respaldo (.hcbak)", ["hcbak"])
        if not ruta:
            return
        clave = campo("Contraseña del respaldo", contrasena=True, autofocus=True)

        async def aplicar(_=None):
            from nucleo.seguridad import Boveda
            try:
                paquete = respaldo.abrir(ruta, clave.value or "")
            except Exception as e:
                clave.error = str(e)
                actualizar(clave)
                return
            import os
            os.replace(config.CLAVE_PATH, config.CLAVE_PATH + ".ilegible")
            boveda = Boveda()
            respaldo.restaurar(paquete, boveda)
            app.cerrar_dialogo()
            app.aviso("Datos restaurados. Vuelve a abrir el programa.", tipo="ok", duracion=8000)

        app.dialogo("Restaurar respaldo", ft.Column([clave], tight=True), [
            boton("Cancelar", on_click=accion(app.cerrar_dialogo), tipo="fantasma"),
            boton("Restaurar", on_click=tarea(aplicar), tipo="primario")], ancho=380)

    return ft.Container(estilo.estado_vacio(
        ft.Icons.KEY_OFF_OUTLINED, "No se puede abrir la clave de este equipo",
        f"{motivo}. Las huellas y la firma de los registros están protegidas con una clave que solo funciona en el "
        f"equipo donde se creó. Si trajiste los datos de otra PC, restaura el respaldo cifrado (.hcbak) que "
        f"exportaste allí. Carpeta de datos: {config.DATOS_DIR}",
        [boton("Restaurar un respaldo…", ft.Icons.RESTORE, tarea(restaurar), "primario")]), expand=True)
