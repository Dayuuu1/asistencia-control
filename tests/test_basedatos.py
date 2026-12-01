from datetime import date, datetime

import pytest

from nucleo.basedatos import DatoDuplicado


def test_empleados_y_duplicados(db, empleado):
    e = db.empleado(empleado)
    assert e["area"] == "Ventas" and e["horario"] == "Horario general" and e["huellas"] == 0
    assert db.siguiente_codigo() == "0002"
    with pytest.raises(DatoDuplicado):
        db.guardar_empleado({"codigo": "0002", "num_doc": "45678912", "nombres": "X", "apellidos": "Y"})
    with pytest.raises(DatoDuplicado):
        db.guardar_empleado({"codigo": "0001", "num_doc": "11111111", "nombres": "X", "apellidos": "Y"})


def test_huellas_cifradas(db, empleado):
    hid = db.guardar_huella(empleado, 6, "zkfinger10", b"\x01\x02plantilla", 80)
    crudo = db._valor("SELECT plantilla FROM huellas WHERE id = ?", (hid,))
    assert b"plantilla" not in bytes(crudo)
    assert db.plantillas("zkfinger10") == {hid: (empleado, b"\x01\x02plantilla")}
    assert db.plantillas("otro") == {}
    db.cambiar_estado(empleado, False)
    assert db.plantillas("zkfinger10") == {}  # los inactivos no se identifican


def test_no_se_borra_quien_marco(db, empleado):
    db.registrar_marcacion(empleado, datetime(2026, 11, 30, 8, 0), date(2026, 11, 30), "entrada", "huella")
    with pytest.raises(ValueError):
        db.borrar_empleado(empleado)


def test_cadena_de_integridad(db, empleado):
    for h in (8, 13, 14, 17):
        db.registrar_marcacion(empleado, datetime(2026, 11, 30, h, 0), date(2026, 11, 30), "entrada", "huella")
    db.evento("admin", "prueba", "detalle")
    v = db.verificar_integridad()
    assert v["sqlite"] and v["marcaciones"]["ok"] and v["bitacora"]["ok"] and v["marcaciones"]["total"] == 4

    # Alguien cambia una hora directamente en la base:
    db._ejecutar("UPDATE marcaciones SET fecha_hora = '2026-11-30 07:55:00' WHERE id = 1")
    v = db.verificar_integridad()
    assert not v["marcaciones"]["ok"] and 1 in v["marcaciones"]["problemas"]


def test_borrar_ultima_marca_se_detecta(db, empleado):
    for h in (8, 17):
        db.registrar_marcacion(empleado, datetime(2026, 11, 30, h, 0), date(2026, 11, 30), "entrada", "huella")
    db._ejecutar("DELETE FROM marcaciones WHERE id = 2")
    assert "faltan_filas" in db.verificar_integridad()["marcaciones"]["problemas"]


def test_anular_no_borra(db, empleado):
    m = db.registrar_marcacion(empleado, datetime(2026, 11, 30, 8, 0), date(2026, 11, 30), "entrada", "huella")
    db.anular_marcacion(m["id"], "admin", "Marcó por error")
    assert db.marcaciones_jornada(empleado, date(2026, 11, 30)) == []
    todas = db.marcaciones(date(2026, 11, 30), date(2026, 11, 30))
    assert todas[0]["anulada_motivo"] == "Marcó por error"
    assert db.verificar_integridad()["anulaciones"]["ok"]
    with pytest.raises(ValueError):
        db.anular_marcacion(m["id"], "admin", "otra vez")


def test_autenticacion_y_bloqueo(db):
    db.crear_usuario("admin", "Administrador", "admin", "Clave2026")
    usuario, error = db.autenticar("ADMIN", "Clave2026")
    assert usuario and usuario["rol"] == "admin" and error is None and "clave" not in usuario
    for _ in range(4):
        assert db.autenticar("admin", "mala")[0] is None
    usuario, error = db.autenticar("admin", "mala")
    assert usuario is None and "bloqueada" in error
    usuario, error = db.autenticar("admin", "Clave2026")  # bloqueada aunque ahora acierte
    assert usuario is None and "bloqueada" in error.lower()
    assert db.autenticar("nadie", "x")[1] == "Usuario o contraseña incorrectos"


def test_ajustes_y_archivos(db):
    assert db.ajuste("empresa_nombre") == "Mi Empresa"
    db.guardar_ajustes(empresa_nombre="Agroindustrias Tambopata", color_primario="#0F766E")
    assert db.ajustes()["empresa_nombre"] == "Agroindustrias Tambopata"
    assert "_ancla_marcaciones" not in db.ajustes()
    db.guardar_archivo("logo", b"PNG", "image/png")
    assert db.archivo("logo") == b"PNG"
    db.guardar_archivo("logo", None)
    assert db.archivo("logo") is None
