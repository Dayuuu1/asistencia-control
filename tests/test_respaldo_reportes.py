import os
import time
from datetime import date, datetime

import pytest

from nucleo import exportar, importar, reportes, respaldo
from nucleo.asistencia import Registrador
from nucleo.basedatos import BaseDatos
from nucleo.lectores.servicio import ServicioLector
from nucleo.lectores.simulado import LectorSimulado
from nucleo.seguridad import Boveda

LUNES = date(2026, 11, 30)


def _jornada(db, empleado):
    r = Registrador(db)
    for h, m, tipo in ((8, 5, None), (13, 0, None), (14, 0, None), (17, 40, None)):
        r.marcar(empleado, momento=datetime(2026, 11, 30, h, m), tipo=tipo)


def test_respaldo_y_migracion(db, boveda, empleado, tmp_path):
    db.guardar_huella(empleado, 6, "zkfinger10", b"plantilla-real", 90)
    _jornada(db, empleado)
    archivo = str(tmp_path / "copia.hcbak")
    manifiesto = respaldo.exportar(db, boveda, archivo, "Respaldo2026")
    assert manifiesto["filas"]["marcaciones"] == 4
    contenido = open(archivo, "rb").read()
    assert b"Quispe" not in contenido and b"45678912" not in contenido  # nada legible sin la contraseña

    with pytest.raises(respaldo.ContrasenaIncorrecta):
        respaldo.abrir(archivo, "OtraClave99")
    alterado = tmp_path / "alterado.hcbak"
    alterado.write_bytes(contenido[:-10] + bytes(10))
    with pytest.raises(respaldo.ContrasenaIncorrecta):
        respaldo.abrir(str(alterado), "Respaldo2026")

    # «Otra PC»: carpeta nueva con su propia clave.
    otra = tmp_path / "otra_pc"
    otra.mkdir()
    boveda_nueva = Boveda(str(otra / "clave.dat"))
    paquete = respaldo.abrir(archivo, "Respaldo2026")
    respaldo.restaurar(paquete, boveda_nueva, str(otra / "asistencia.db"))
    db2 = BaseDatos(boveda_nueva, str(otra / "asistencia.db"))
    try:
        assert db2.empleado(empleado)["apellidos"] == "Quispe"
        assert list(db2.plantillas("zkfinger10").values()) == [(empleado, b"plantilla-real")]
        assert db2.verificar_integridad()["marcaciones"]["ok"]
    finally:
        db2.cerrar()


def test_respaldo_rechaza_archivos_ajenos(tmp_path):
    falso = tmp_path / "x.hcbak"
    falso.write_bytes(b"no soy un respaldo")
    with pytest.raises(respaldo.RespaldoNoValido):
        respaldo.abrir(str(falso), "loquesea123")


@pytest.mark.parametrize("tipo", list(reportes.TIPOS))
def test_reportes_y_exportacion(db, empleado, horario, tmp_path, tipo):
    _jornada(db, empleado)  # puntual, con refrigerio y 40 min de sobretiempo
    tarde = db.guardar_empleado({"codigo": "0002", "num_doc": "22222222", "nombres": "Luis", "apellidos": "Ramos",
                                 "horario_id": horario})
    Registrador(db).marcar(tarde, momento=datetime(2026, 11, 30, 8, 25))  # tardanza y sin salida
    db.guardar_empleado({"codigo": "0003", "num_doc": "33333333", "nombres": "Eva", "apellidos": "Soto",
                         "horario_id": horario})  # falta
    db.guardar_ajustes(minimo_horas_extra=30)
    rep = reportes.generar(db, tipo, LUNES, LUNES, momento=datetime(2026, 11, 30, 23, 0))
    assert rep.filas, tipo
    empresa = db.ajustes()
    for formato in ("xlsx", "pdf", "csv"):
        ruta = str(tmp_path / f"{tipo}.{formato}")
        exportar.exportar(rep, formato, ruta, empresa, usuario="admin")
        assert os.path.getsize(ruta) > 100
    texto = open(str(tmp_path / f"{tipo}.csv"), encoding="utf-8-sig").read()
    assert "Quispe" in texto or "Ramos" in texto or "Soto" in texto


def test_contenido_de_reportes(db, empleado, horario):
    _jornada(db, empleado)
    tarde = db.guardar_empleado({"codigo": "0002", "num_doc": "22222222", "nombres": "Luis", "apellidos": "Ramos",
                                 "horario_id": horario})
    Registrador(db).marcar(tarde, momento=datetime(2026, 11, 30, 8, 25))
    momento = datetime(2026, 11, 30, 23, 0)
    tardanzas = reportes.generar(db, "tardanzas", LUNES, LUNES, momento=momento)
    assert [(f["trabajador"], f["minutos"]) for f in tardanzas.filas] == [("Ramos, Luis", 25)]
    faltas = reportes.generar(db, "faltas", LUNES, LUNES, momento=momento)
    assert [f["_estado"] for f in faltas.filas] == ["incompleto"]
    extra = reportes.generar(db, "sobretiempo", LUNES, LUNES, momento=momento)
    assert [f["extra"] for f in extra.filas] == [40]
    registro = reportes.generar(db, "registro", LUNES, LUNES, momento=momento)
    assert len(registro.grupos) == 2 and registro.firmas


def test_importar_csv(db, horario, tmp_path):
    archivo = tmp_path / "personal.csv"
    archivo.write_text("Código;DNI;Nombres;Apellidos;Área;Horario\n"
                       "0010;4567891;JUAN CARLOS;PÉREZ ROJAS;Logística;Horario general\n"
                       ";;Sin;Documento;;\n"
                       "0011;12345678;Rosa;Mamani;Logística;Turno raro\n", encoding="utf-8-sig")
    creados, actualizados, errores = importar.importar(db, importar.leer(str(archivo)))
    assert creados == 2 and actualizados == 0 and len(errores) == 2
    juan = db.empleado_por_documento("04567891")
    assert juan["nombres"] == "Juan Carlos" and juan["area"] == "Logística" and juan["horario_id"] == horario
    importar.plantilla(str(tmp_path / "plantilla.xlsx"))
    assert importar.leer(str(tmp_path / "plantilla.xlsx"))[0]["num_doc"] == "45678912"


def test_servicio_con_lector_simulado(db, empleado):
    db.guardar_ajustes(lector_driver="simulado")
    servicio = ServicioLector(db)
    recibidas = []
    servicio.consumir(recibidas.append)
    servicio.iniciar()
    try:
        for _ in range(50):
            if servicio.estado == "listo":
                break
            time.sleep(0.05)
        assert servicio.estado == "listo" and servicio.es_simulado
        plantilla = LectorSimulado.nueva_plantilla()
        hid = db.guardar_huella(empleado, 6, servicio.formato, servicio.fusionar([plantilla] * 3))
        servicio.agregar(hid, empleado, plantilla)
        assert servicio.identificar(plantilla)[:2] == (empleado, hid)
        assert servicio.identificar(LectorSimulado.nueva_plantilla()) is None
        servicio.poner_dedo(plantilla)
        for _ in range(40):
            if recibidas:
                break
            time.sleep(0.05)
        assert recibidas and recibidas[0].plantilla == plantilla and recibidas[0].imagen
    finally:
        servicio.detener()
    assert servicio.estado == "detenido"
