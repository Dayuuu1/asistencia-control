import os
import sys
import tempfile

# Los datos de las pruebas nunca tocan la carpeta real del programa.
os.environ["HUELLACONTROL_DATOS"] = tempfile.mkdtemp(prefix="hc-pruebas-")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

import pytest  # noqa: E402

from nucleo.basedatos import BaseDatos  # noqa: E402
from nucleo.seguridad import Boveda  # noqa: E402

DIAS_LV = {d: {"entrada": "08:00", "salida": "17:00", "ref_inicio": "13:00", "ref_fin": "14:00"} for d in range(5)}


@pytest.fixture
def carpeta(tmp_path):
    return tmp_path


@pytest.fixture
def boveda(tmp_path):
    return Boveda(str(tmp_path / "clave.dat"))


@pytest.fixture
def db(boveda, tmp_path):
    base = BaseDatos(boveda, str(tmp_path / "asistencia.db"))
    yield base
    base.cerrar()


@pytest.fixture
def horario(db):
    return db.guardar_horario("Horario general", 10, DIAS_LV)


@pytest.fixture
def empleado(db, horario):
    return db.guardar_empleado({"codigo": "0001", "tipo_doc": "DNI", "num_doc": "45678912", "nombres": "Ana",
                                "apellidos": "Quispe", "horario_id": horario, "area_id": db.area_id("Ventas")})
