"""Gestión de personal: migración v2, turnos por período, pre-planilla y boletas."""

import os
import sqlite3
from datetime import date, datetime, timedelta

import pytest

from nucleo import basedatos, boletas, exportar, planilla
from nucleo.asistencia import PLANTILLAS, Registrador, calcular_periodo, validar_dia
from nucleo.basedatos import BaseDatos

LUNES = date(2026, 11, 2)   # semana sin feriados: 2 al 8 de noviembre de 2026
NOCHE = {d: {"entrada": "22:00", "salida": "06:00"} for d in range(7)}


def marca(registrador, empleado, dia, hora, minuto=0, tipo=None):
    return registrador.marcar(empleado, momento=datetime.combine(dia, datetime.min.time()) +
                              timedelta(hours=hora, minutes=minuto), tipo=tipo)


def test_migracion_de_una_base_version_1(tmp_path, boveda):
    ruta = str(tmp_path / "v1.db")
    con = sqlite3.connect(ruta)
    con.executescript(basedatos.ESQUEMA)  # tablas originales, sin las columnas nuevas
    con.execute("INSERT INTO empleados (codigo, num_doc, nombres, apellidos, creado) VALUES ('1', '11111111', 'A', "
                "'B', '2026-01-01 00:00:00')")
    con.commit()
    con.close()
    db = BaseDatos(boveda, ruta)
    try:
        e = db.empleado(1)
        assert e["tipo_pago"] == "mensual" and e["remuneracion"] == 0 and e["fin_contrato"] is None
        assert db._valor("PRAGMA user_version") == basedatos.VERSION_ESQUEMA == 2
    finally:
        db.cerrar()


def test_cambiar_de_horario_conserva_el_pasado(db, empleado):
    r = Registrador(db)
    marca(r, empleado, LUNES, 8)
    marca(r, empleado, LUNES, 17, tipo="salida")
    noche = db.guardar_horario("Noche", 5, NOCHE)
    # Desde el martes trabaja de noche: el lunes debe seguir calculándose con su horario de oficina.
    e = db.empleado(empleado)
    db.cambiar_horario_base(empleado, e["horario_id"], None, LUNES)
    db.guardar_empleado({"horario_id": noche}, empleado)
    martes = LUNES + timedelta(days=1)
    lunes_r, martes_r = calcular_periodo(db, LUNES, martes, momento=datetime(2026, 11, 3, 23, 30))
    assert lunes_r.estado == "puntual" and lunes_r.horario_nombre == "Horario general"
    assert martes_r.horario_nombre == "Noche" and martes_r.estado == "falta"


def test_turno_por_periodo_y_rotacion(db, empleado, horario):
    manana = db.guardar_horario(*[PLANTILLAS["manana"][i] for i in (0, 2, 3)], color=PLANTILLAS["manana"][1])
    tarde = db.guardar_horario(*[PLANTILLAS["tarde"][i] for i in (0, 2, 3)], color=PLANTILLAS["tarde"][1])
    # Semana 1 mañana, semana 2 tarde (rotación), fuera de eso el horario de base.
    db.asignar_horario([empleado], manana, LUNES, LUNES + timedelta(days=6), "Rotación")
    db.asignar_horario([empleado], tarde, LUNES + timedelta(days=7), LUNES + timedelta(days=13), "Rotación")
    resultados = calcular_periodo(db, LUNES - timedelta(days=1), LUNES + timedelta(days=14),
                                  momento=datetime(2026, 12, 1))
    nombres = [r.horario_nombre for r in resultados]
    assert nombres[0] == "Horario general" and nombres[1] == "Turno mañana" and nombres[8] == "Turno tarde"
    assert nombres[-1] == "Horario general"
    assert resultados[1].programado.texto(False) == "07:00–15:00"
    # La marca usa el turno del día: llegar 07:20 al turno mañana es tardanza (tolerancia 5).
    res = marca(Registrador(db), empleado, LUNES + timedelta(days=2), 7, 20)
    assert res.tipo == "entrada" and res.tardanza == 20


def test_plantillas_validas():
    for nombre, color, tolerancia, dias in PLANTILLAS.values():
        assert dias and all(validar_dia(d["entrada"], d["salida"], d.get("ref_inicio"), d.get("ref_fin")) is None
                            for d in dias.values()), nombre


def _semana_con_incidencias(db, empleado):
    r = Registrador(db)
    marca(r, empleado, LUNES, 8)
    marca(r, empleado, LUNES, 19, 30, tipo="salida")            # 150 min de sobretiempo
    marca(r, empleado, LUNES + timedelta(days=1), 8, 30)       # 30 min tarde
    marca(r, empleado, LUNES + timedelta(days=1), 17, tipo="salida")
    for d in (3, 4):                                           # el miércoles falta
        marca(r, empleado, LUNES + timedelta(days=d), 8)
        marca(r, empleado, LUNES + timedelta(days=d), 17, tipo="salida")


def test_preplanilla_mensual(db, empleado):
    db.guardar_empleado({"remuneracion": 3000, "tipo_pago": "mensual", "asignacion_familiar": 1, "pension": "ONP",
                         "fecha_ingreso": "2025-01-01"}, empleado)
    _semana_con_incidencias(db, empleado)
    db.guardar_movimiento(empleado, LUNES + timedelta(days=4), "ingreso", "Bonificación", 200)
    db.guardar_movimiento(empleado, LUNES + timedelta(days=4), "descuento", "Adelanto de remuneración", 500)
    [f] = planilla.calcular(db, LUNES, LUNES + timedelta(days=6), momento=datetime(2026, 11, 9))
    assert f.dias_base == 7 and f.basico == 700.0                # 3000 / 30 × 7
    assert f.valor_dia == 100 and f.valor_hora == 12.5           # jornada de 8 h
    assert f.faltas == 1 and f.desc_faltas == 100.0
    assert f.min_tardanza == 30 and f.desc_tardanza == 6.25
    assert (f.min_extra_1, f.min_extra_2) == (120, 30) and f.pago_extra == 39.69   # 31.25 + 8.44
    assert f.asignacion == 26.37                                 # 10 % de 1130 × 7 / 30
    assert f.bruto == 859.81                                     # 700 + 26.37 + 39.69 + 200 − 100 − 6.25
    assert f.aporte_pension == 111.78 and f.neto == 248.03 and f.essalud == 77.38


def test_preplanilla_por_hora_y_licencia_sin_goce(db, empleado, horario):
    db.guardar_empleado({"remuneracion": 10, "tipo_pago": "hora", "fecha_ingreso": "2025-01-01"}, empleado)
    _semana_con_incidencias(db, empleado)
    [f] = planilla.calcular(db, LUNES, LUNES + timedelta(days=6), momento=datetime(2026, 11, 9))
    # Horas trabajadas (descontado el refrigerio no marcado): 10 h 30 + 7 h 30 + 8 h + 8 h = 34 h.
    assert f.horas_trabajadas == 34 and f.basico == 340 and f.desc_faltas == 0 and f.desc_tardanza == 0
    assert f.pago_extra == round(10 / 60 * (120 * 0.25 + 30 * 0.35), 2)   # solo el recargo
    otro = db.guardar_empleado({"codigo": "0002", "num_doc": "22222222", "nombres": "Eva", "apellidos": "Soto",
                                "horario_id": horario, "remuneracion": 3000, "fecha_ingreso": "2025-01-01"})
    db.guardar_justificacion(otro, LUNES, LUNES + timedelta(days=4), "licencia_sin_goce", "", "rrhh")
    eva = next(x for x in planilla.calcular(db, LUNES, LUNES + timedelta(days=6), momento=datetime(2026, 11, 9))
               if x.empleado["id"] == otro)
    assert eva.faltas == 5 and eva.desc_faltas == 500


def test_quincenas_e_ingreso_a_mitad_de_mes(db, empleado):
    assert planilla.periodo(2026, 11, "q2")[:2] == (date(2026, 11, 16), date(2026, 11, 30))
    db.guardar_empleado({"remuneracion": 3000, "fecha_ingreso": "2026-11-17"}, empleado)
    desde, hasta, _ = planilla.periodo(2026, 11)
    [f] = planilla.calcular(db, desde, hasta, momento=datetime(2026, 12, 1))
    assert f.dias_base == 30 and f.dias_pagados == 14 and f.basico == 1400


def test_reporte_y_boletas(db, empleado, tmp_path):
    db.guardar_empleado({"remuneracion": 3000, "asignacion_familiar": 1, "pension": "AFP",
                         "fecha_ingreso": "2025-01-01"}, empleado)
    _semana_con_incidencias(db, empleado)
    filas = planilla.calcular(db, LUNES, LUNES + timedelta(days=6), momento=datetime(2026, 11, 9))
    rep = planilla.reporte(filas, "Semana de prueba", LUNES, LUNES + timedelta(days=6))
    empresa = db.ajustes()
    for formato in ("xlsx", "pdf", "csv"):
        ruta = str(tmp_path / f"planilla.{formato}")
        exportar.exportar(rep, formato, ruta, empresa)
        assert os.path.getsize(ruta) > 200
    ruta = boletas.boletas_pdf(filas, str(tmp_path / "boletas.pdf"), empresa, titulo_periodo="Semana de prueba")
    assert os.path.getsize(ruta) > 1000


def test_movimiento_invalido(db, empleado):
    with pytest.raises(ValueError):
        db.guardar_movimiento(empleado, LUNES, "ingreso", "Bono", 0)
