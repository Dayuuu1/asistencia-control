from datetime import date, datetime, timedelta

from nucleo.asistencia import (Registrador, calcular_dia, calcular_periodo, programado, resumir, siguiente_tipo,
                               validar_dia)

LUNES = date(2026, 11, 30)


def momento(h, m=0, dia=LUNES):
    return datetime.combine(dia, datetime.min.time()) + timedelta(hours=h, minutes=m)


def test_programado_y_validacion(db, horario):
    h = db.horario(horario)
    p = programado(h, LUNES)
    assert p.minutos_jornada() == 8 * 60 and p.minutos_refrigerio() == 60
    assert programado(h, LUNES + timedelta(days=5)) is None  # sábado: descanso
    assert validar_dia("08:00", "17:00", "18:00", "19:00")
    assert validar_dia("08:00", "17:00", "13:00", None)
    assert validar_dia("25:00", "17:00")
    assert validar_dia("22:00", "06:00", "02:00", "02:30") is None  # turno nocturno


def test_secuencia_automatica(db, horario):
    p = programado(db.horario(horario), LUNES)
    assert siguiente_tipo([], p, LUNES, momento(7, 50)) == "entrada"
    assert siguiente_tipo([], p, LUNES, momento(16, 0)) == "salida"  # olvidó marcar la entrada
    assert siguiente_tipo([{"tipo": "entrada"}], p, LUNES, momento(13, 2)) == "salida_refrigerio"
    assert siguiente_tipo([{"tipo": "entrada"}], p, LUNES, momento(17, 5)) == "salida"
    assert siguiente_tipo([{"tipo": "salida_refrigerio"}], p, LUNES, momento(14, 0)) == "retorno_refrigerio"
    assert siguiente_tipo([{"tipo": "retorno_refrigerio"}], p, LUNES, momento(17, 0)) == "salida"
    assert siguiente_tipo([{"tipo": "entrada"}], None, LUNES, momento(17, 0)) == "salida"


def test_marcar_jornada_completa(db, empleado):
    r = Registrador(db)
    entrada = r.marcar(empleado, momento=momento(8, 12))
    assert entrada.ok and entrada.tipo == "entrada" and entrada.tardanza == 12
    rebote = r.marcar(empleado, momento=momento(8, 13))
    assert not rebote.ok and rebote.repetida and "entrada" in rebote.mensaje
    assert r.marcar(empleado, momento=momento(13, 1)).tipo == "salida_refrigerio"
    assert r.marcar(empleado, momento=momento(14, 10)).tipo == "retorno_refrigerio"
    assert r.marcar(empleado, momento=momento(18, 0)).tipo == "salida"
    [dia] = calcular_periodo(db, LUNES, LUNES, momento=momento(20, 0))
    assert dia.estado == "tardanza" and dia.tardanza == 12
    assert dia.trabajado == (13 * 60 + 1 - (8 * 60 + 12)) + (18 * 60 - (14 * 60 + 10))
    assert dia.exceso_ref == 9
    assert dia.extra == 60


def test_tolerancia_y_puntualidad(db, empleado):
    r = Registrador(db)
    assert r.marcar(empleado, momento=momento(8, 10)).tardanza == 0  # dentro de la tolerancia
    r.marcar(empleado, momento=momento(17, 0), tipo="salida")
    [dia] = calcular_periodo(db, LUNES, LUNES, momento=momento(20))
    assert dia.estado == "puntual"
    assert dia.trabajado == 8 * 60 - 10  # se descuenta el refrigerio programado que no marcó


def test_estados_sin_marcas(db, empleado):
    e = db.empleado(empleado)
    p = programado(db.horario(e["horario_id"]), LUNES)
    assert calcular_dia(e, LUNES, p, [], momento=momento(7, 0)).estado == "pendiente"
    assert calcular_dia(e, LUNES, p, [], momento=momento(9, 0)).estado == "falta"
    assert calcular_dia(e, LUNES, p, [], justificacion={"tipo": "vacaciones"}).estado == "justificado"
    assert calcular_dia(e, LUNES, p, [], feriado="Navidad").estado == "feriado"
    assert calcular_dia(e, LUNES, None, []).estado == "descanso"


def test_justificacion_no_convierte_descansos_ni_feriados(db, empleado):
    domingo = LUNES + timedelta(days=6)
    db.guardar_justificacion(empleado, LUNES, domingo, "vacaciones", "", "rrhh")
    db.guardar_feriado(LUNES + timedelta(days=1), "Feriado de prueba")
    resultados = calcular_periodo(db, LUNES, domingo, momento=momento(23, 0, domingo))
    estados = [r.estado for r in resultados]
    assert estados == ["justificado", "feriado", "justificado", "justificado", "justificado", "descanso",
                       "descanso"]
    [s] = resumir(resultados)
    assert s.dias == 4 and s.justificados == 4 and s.faltas == 0 and s.porcentaje_asistencia == 0.0


def test_incompleto_y_en_jornada(db, empleado):
    Registrador(db).marcar(empleado, momento=momento(8, 0))
    [dia] = calcular_periodo(db, LUNES, LUNES, momento=momento(11, 0))
    assert dia.estado == "en_jornada"
    [dia] = calcular_periodo(db, LUNES, LUNES, momento=momento(23, 0))
    assert dia.estado == "incompleto"


def test_turno_nocturno(db):
    dias = {d: {"entrada": "22:00", "salida": "06:00"} for d in range(7)}
    h = db.guardar_horario("Noche", 5, dias)
    e = db.guardar_empleado({"codigo": "N1", "num_doc": "11111111", "nombres": "Luis", "apellidos": "Ramos",
                             "horario_id": h})
    r = Registrador(db)
    assert r.marcar(e, momento=momento(21, 58)).tipo == "entrada"
    salida = r.marcar(e, momento=momento(6, 3, LUNES + timedelta(days=1)))
    assert salida.tipo == "salida" and salida.marcacion["jornada"] == str(LUNES)
    [dia] = calcular_periodo(db, LUNES, LUNES, [db.empleado(e)], momento=momento(12, 0, LUNES + timedelta(days=1)))
    assert dia.estado == "puntual" and dia.trabajado == 8 * 60 + 5


def test_resumen_del_periodo(db, empleado):
    r = Registrador(db)
    r.marcar(empleado, momento=momento(8, 30))
    r.marcar(empleado, momento=momento(17, 0), tipo="salida")
    domingo = LUNES + timedelta(days=6)
    resultados = calcular_periodo(db, LUNES, domingo, momento=momento(23, 0, domingo))
    [s] = resumir(resultados)
    assert s.dias == 5 and s.asistencias == 1 and s.faltas == 4 and s.tardanzas == 1 and s.minutos_tardanza == 30
    assert s.porcentaje_asistencia == 20.0


def test_marcacion_manual_no_tiene_rebote(db, empleado):
    r = Registrador(db)
    r.marcar(empleado, momento=momento(8, 0))
    manual = r.marcar(empleado, metodo="manual", tipo="salida_refrigerio", momento=momento(8, 1), usuario="rrhh",
                      motivo="Corrección")
    assert manual.ok and manual.marcacion["usuario"] == "rrhh"
