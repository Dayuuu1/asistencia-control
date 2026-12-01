"""Prueba de humo de la interfaz: construye cada pantalla y diálogo con datos de ejemplo (sin ventana).

Detecta parámetros inválidos de Flet, errores de nombres y fallas al pintar con datos reales.
"""

import asyncio
from datetime import datetime, timedelta

import flet as ft
import pytest

from nucleo.asistencia import calcular_periodo


class _Ventana:
    def __init__(self):
        self.full_screen = False
        self.maximized = False
        self.prevent_close = False
        self.on_event = None

    async def destroy(self):
        pass


class PaginaFalsa:
    """Lo mínimo de ft.Page que usa la app."""

    def __init__(self):
        self.web = True
        self.window = _Ventana()
        self.dialogos = []
        self.loop = asyncio.new_event_loop()
        self.tareas = []

    def add(self, *controles):
        self.controles = controles

    def update(self, *_):
        pass

    def show_dialog(self, dialogo):
        assert isinstance(dialogo, (ft.AlertDialog, ft.SnackBar, ft.DatePicker)), type(dialogo)
        dialogo.open = True  # como ft.Page.show_dialog
        self.dialogos.append(dialogo)

    def pop_dialog(self):
        return self.dialogos.pop() if self.dialogos else None

    def run_task(self, funcion, *args):
        self.tareas.append((funcion, args))


@pytest.fixture
def app(db, boveda, horario, empleado, monkeypatch):
    import interfaz.app as modulo
    from nucleo.asistencia import Registrador

    monkeypatch.setattr(modulo, "Boveda", lambda: boveda)
    monkeypatch.setattr(modulo, "BaseDatos", lambda b: db)
    db.guardar_ajustes(lector_driver="simulado", empresa_nombre="Agroindustrias Tambopata S.A.C.",
                       empresa_ruc="20601234567")
    db.crear_usuario("admin", "Rosa Mamani", "admin", "Clave2026")
    otro = db.guardar_empleado({"codigo": "0002", "num_doc": "22222222", "nombres": "Luis Alberto",
                                "apellidos": "Ramos Soto", "horario_id": horario})
    db.guardar_huella(empleado, 6, "simulado", b"SIM1" + b"x" * 60)
    r = Registrador(db)
    hoy = datetime.now().replace(hour=8, minute=0, second=0, microsecond=0)
    r.marcar(empleado, momento=hoy - timedelta(days=1))
    r.marcar(empleado, momento=hoy - timedelta(days=1, hours=-9), tipo="salida")
    r.marcar(otro, momento=hoy - timedelta(days=1, minutes=-25))
    db.guardar_justificacion(otro, hoy.date(), hoy.date(), "vacaciones", "", "admin")
    pagina = PaginaFalsa()
    aplicacion = modulo.App(pagina)
    aplicacion.servicio.iniciar("simulado")
    aplicacion.usuario, _ = db.autenticar("admin", "Clave2026")
    yield aplicacion
    aplicacion.servicio.detener()
    pagina.loop.close()


def test_kiosco_y_resultados(app):
    from interfaz.kiosco import Kiosco
    app.vista = "kiosco"
    kiosco = Kiosco(app)
    app._kiosco = kiosco
    kiosco.al_mostrar()
    kiosco.elegir_tipo("salida")
    res = app.registrador.marcar(1, momento=datetime.now())
    kiosco.mostrar_resultado(res)
    kiosco.mostrar_resultado(None)
    repetida = app.registrador.marcar(1)
    kiosco.mostrar_resultado(repetida)
    kiosco._dialogo_pin()
    assert app.page.dialogos


def test_secciones_de_administracion(app):
    from interfaz.shell import Shell
    app.vista = "admin"
    app.shell = Shell(app)
    for clave in ("panel", "personal", "horarios", "asistencia", "reportes", "ajustes"):
        vista = app._crear_seccion(clave)
        app.secciones[clave] = vista
        vista.al_mostrar()
    panel = app.secciones["panel"]
    panel._pintar_semana(panel._semana())


def test_ajustes_cada_apartado(app):
    from interfaz.ajustes import APARTADOS, Ajustes
    ajustes = Ajustes(app)
    for clave, _, _ in APARTADOS:
        ajustes.mostrar(clave)
    ajustes._probar()
    ajustes._editar_usuario(None)
    ajustes._verificar()


def test_dialogos_de_personal_y_huellas(app, empleado):
    from interfaz.enrolar import DialogoHuellas
    from interfaz.personal import FichaEmpleado, Personal
    personal = Personal(app)
    personal.al_mostrar()
    FichaEmpleado(app, None, personal.refrescar).abrir()
    FichaEmpleado(app, app.db.empleado(empleado), personal.refrescar).abrir()
    huellas = DialogoHuellas(app, app.db.empleado(empleado))
    huellas.abrir()
    huellas._elegir(3)
    huellas._iniciar()
    for _ in range(3):
        captura = type("C", (), {"plantilla": huellas._simulada, "imagen": None, "ancho": 0, "alto": 0,
                                 "calidad": 80})()
        huellas._procesar(captura)
    assert any(h["dedo"] == 3 for h in app.db.huellas(empleado))
    huellas._cerrar()
    personal._pin(app.db.empleado(empleado))


def test_asistencia_y_reportes(app):
    from interfaz.asistencia import Asistencia
    from interfaz.reportes import Reportes
    from nucleo import reportes
    vista = Asistencia(app)
    vista.al_mostrar()
    vista._mover(-1)
    [r, *_] = calcular_periodo(app.db, app.hoy() - timedelta(days=1), app.hoy() - timedelta(days=1))
    vista.detalle(r)
    vista.marca_manual(None, None)
    vista.justificar(None, None)
    for v in ("justificaciones", "feriados", "dia"):
        vista.vista = v
        vista._mostrar_vista()
    pantalla = Reportes(app)
    pantalla.al_mostrar()
    for tipo in reportes.TIPOS:
        pantalla._listo(reportes.generar(app.db, tipo, app.hoy() - timedelta(days=7), app.hoy()))


def _correr(app, corrutina):
    return app.page.loop.run_until_complete(corrutina)


def _abiertos(app):
    return [d for d in app.page.dialogos if isinstance(d, ft.AlertDialog) and d.open]


def test_alta_de_trabajador_nuevo_sin_huellas_y_con_area_nueva(app, horario):
    from interfaz.enrolar import DialogoHuellas
    from interfaz.personal import FichaEmpleado, Personal
    personal = Personal(app)
    personal.al_mostrar()
    ficha = FichaEmpleado(app, None, personal.refrescar)
    ficha.abrir()
    # Sin datos: no guarda y marca cada campo obligatorio.
    _correr(app, ficha._guardar())
    assert ficha.nombres.error == "Obligatorio" and ficha.num_doc.error == "Obligatorio" and ficha.error.visible
    # Área nueva desde la ficha, con el botón + junto al campo.
    assert ficha.boton_area.tooltip == "Agregar un área nueva"
    _correr(app, ficha.boton_area.on_click(None))
    [dialogo_area] = [d for d in _abiertos(app) if "Nueva área" in str(d.title.controls[1].value)]
    campo_area = dialogo_area.content.content.controls[0]
    campo_area.value = "Almacén central"
    _correr(app, dialogo_area.actions[1].on_click(None))
    assert not dialogo_area.open
    area = next(a for a in app.db.areas() if a["nombre"] == "Almacén central")
    assert ficha.area.value == str(area["id"])
    # Datos completos: se guarda y se abre la ventana de huellas de alguien que todavía no tiene ninguna.
    ficha.num_doc.value, ficha.nombres.value, ficha.apellidos.value = "70123456", "Marco", "Díaz Ruiz"
    _correr(app, ficha._guardar())
    nuevo = app.db.empleado_por_documento("70123456")
    assert nuevo and nuevo["area"] == "Almacén central" and nuevo["huellas"] == 0
    titulos = [str(d.title.controls[1].value) for d in _abiertos(app)]
    assert any("Huellas de Marco Díaz Ruiz" in t for t in titulos)
    # El lector quedó para el registro de huellas y vuelve a la marcación al cerrar.
    assert app.servicio._consumidor.__self__.__class__ is DialogoHuellas
    app.servicio._consumidor.__self__._cerrar()
    assert app.servicio._consumidor == app._procesar_captura


def test_cancelar_no_cierra_un_aviso_en_lugar_del_dialogo(app):
    app.confirmar("¿Seguro?", "Texto", "Sí", lambda: None)
    app.aviso("Un aviso cualquiera")
    snack = app.page.dialogos[-1]
    assert isinstance(snack, ft.SnackBar)
    app.cerrar_dialogo()
    assert not _abiertos(app) and snack.open


def test_un_error_en_un_boton_muestra_un_aviso(app):
    from interfaz import estilo

    def falla():
        raise ValueError("prueba")
    _correr(app, estilo.boton("x", on_click=lambda e: falla()).on_click(None))
    _correr(app, estilo.accion(falla)(None))
    avisos = [d for d in app.page.dialogos if isinstance(d, ft.SnackBar)]
    assert len(avisos) == 2 and "error inesperado" in avisos[-1].content.controls[1].value
    assert estilo.secundario("texto", 12, color=estilo.AMBAR).color == estilo.AMBAR


def test_administrar_areas_en_ajustes(app):
    from interfaz.ajustes import Ajustes
    ajustes = Ajustes(app)
    ajustes.mostrar("empresa")
    ajustes._nueva_area()
    ajustes._renombrar_area(app.db.areas()[0])
    ajustes._borrar_area(app.db.areas()[0])


def test_ficha_con_pestanas_remuneracion_y_cambio_de_horario(app, empleado, horario):
    from interfaz.personal import FichaEmpleado
    noche = app.db.guardar_horario("Noche", 5, {d: {"entrada": "22:00", "salida": "06:00"} for d in range(6)})
    app.db.guardar_empleado({"fecha_ingreso": "2025-01-01"}, empleado)
    ficha = FichaEmpleado(app, app.db.empleado(empleado), lambda: None)
    ficha.abrir()
    for pestana in ("laboral", "pago", "personal"):
        ficha.selector.selected = [pestana]
        ficha._cambiar_pestana(type("E", (), {"control": ficha.selector})())
    ficha.remuneracion.value, ficha.tipo_pago.value, ficha.pension.value = "2400.50", "mensual", "ONP"
    ficha.asignacion.value = True
    ficha._calcular()
    assert "valor día S/ 80.02" in ficha.calculo.value
    ficha.horario.value = str(noche)
    ficha.fin_contrato.fijar(app.hoy() + __import__("datetime").timedelta(days=10))
    _correr(app, ficha._guardar())
    e = app.db.empleado(empleado)
    assert e["remuneracion"] == 2400.5 and e["pension"] == "ONP" and e["asignacion_familiar"] == 1
    assert e["horario_id"] == noche
    [historial] = app.db.asignaciones(empleado_id=empleado)
    assert historial["horario_id"] == horario and historial["hasta"] < str(app.hoy())
    # Un dato inválido en otra pestaña lleva a esa pestaña.
    ficha2 = FichaEmpleado(app, app.db.empleado(empleado), lambda: None)
    ficha2.abrir()
    ficha2.remuneracion.value = "abc"
    _correr(app, ficha2._guardar())
    assert ficha2.pestana == "pago" and ficha2.remuneracion.error


def test_programacion_de_turnos_y_rotacion(app, empleado):
    from interfaz.horarios import Horarios
    vista = Horarios(app)
    vista.al_mostrar()
    vista._nuevo("manana")
    assert vista.nombre.value == "Turno mañana" and vista.color == "#D97706"
    vista._guardar()
    vista._nuevo("tarde")
    vista._guardar()
    vista.selector.selected = ["programacion"]
    vista._cambiar_vista(type("E", (), {"control": vista.selector})())
    prog = vista.programacion
    prog.asignar()
    dialogo = _abiertos(app)[-1]
    columna = dialogo.content.content
    modo = columna.controls[0]
    modo.selected = ["rotacion"]
    _correr(app, modo.on_change(None))
    lista_trabajadores = columna.controls[6].content
    for casilla in lista_trabajadores.controls:
        casilla.value = True
    _correr(app, dialogo.actions[1].on_click(None))
    asignaciones = app.db.asignaciones(empleado_id=empleado)
    assert len(asignaciones) == 4 and {a["horario"] for a in asignaciones} >= {"Turno mañana"}
    prog.pintar()
    prog._turnos_de(app.db.empleado(empleado))


def test_remuneraciones(app, empleado):
    from datetime import timedelta

    from interfaz.remuneraciones import Remuneraciones
    from nucleo import planilla
    app.db.guardar_empleado({"remuneracion": 3000, "asignacion_familiar": 1, "pension": "AFP"}, empleado)
    vista = Remuneraciones(app)
    vista.al_mostrar()
    desde, hasta, _ = vista.periodo()
    app.db.guardar_movimiento(empleado, max(desde, app.hoy() - timedelta(days=1)), "ingreso", "Bonificación", 100)
    filas = planilla.calcular(app.db, desde, min(hasta, app.hoy()))
    vista._listo(filas)
    fila = next(f for f in filas if f.empleado["id"] == empleado)
    assert fila.total_ingresos == 100
    vista.detalle(fila)
    vista.movimiento(None)
    vista._ficha(fila.empleado)
    assert _abiertos(app)


def test_importar_columnas_nuevas(db, horario, tmp_path):
    from nucleo import importar
    archivo = tmp_path / "personal.csv"
    archivo.write_text("DNI;Nombres;Apellidos;Sueldo;Contrato;Fecha de nacimiento;Fin de contrato\n"
                       "12345678;Rosa;Mamani;1,850.50;Plazo fijo;15/08/1990;31/12/2026\n", encoding="utf-8-sig")
    creados, _, errores = importar.importar(db, importar.leer(str(archivo)))
    e = db.empleado_por_documento("12345678")
    assert creados == 1 and not errores
    assert (e["remuneracion"], e["tipo_contrato"], e["fecha_nacimiento"], e["fin_contrato"]) == \
        (1850.5, "plazo_fijo", "1990-08-15", "2026-12-31")


def test_bienvenida(app):
    from interfaz.bienvenida import Bienvenida
    asistente = Bienvenida(app)
    asistente.nombre.value = "Mi Empresa"
    asistente._mover(1)
    asistente._mover(-1)
    asistente.paso = 2
    asistente._pintar()
