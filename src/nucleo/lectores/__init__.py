"""Lectores de huellas disponibles.

Para agregar una marca nueva: crear `lectores/<marca>.py` con una subclase de `LectorHuellas` y sumarla a
DRIVERS. Ver docs/LECTORES.md.
"""

from .base import Captura, ErrorLector, InfoLector, LectorHuellas
from .simulado import LectorSimulado
from .zkteco import LectorZKTeco

DRIVERS = {cls.ID: cls for cls in (LectorZKTeco, LectorSimulado)}


def crear(driver_id: str) -> LectorHuellas:
    return DRIVERS.get(driver_id, LectorZKTeco)()


def lista():
    """[(id, nombre, modelos, disponible, motivo)] para mostrar en Ajustes."""
    resultado = []
    for cls in DRIVERS.values():
        ok, motivo = cls.disponible()
        resultado.append((cls.ID, cls.NOMBRE, cls.MODELOS, ok, motivo))
    return resultado


__all__ = ["Captura", "ErrorLector", "InfoLector", "LectorHuellas", "DRIVERS", "crear", "lista"]
