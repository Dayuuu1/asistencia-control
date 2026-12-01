"""Interfaz común de los lectores de huellas.

Cada marca (ZKTeco, DigitalPersona, SecuGen, Suprema, Futronic…) trae su propio SDK y su propio formato de
plantilla. Para agregar una, se crea una subclase de `LectorHuellas` en esta carpeta y se registra en
`lectores/__init__.py` (ver docs/LECTORES.md). El resto del programa solo usa esta interfaz.

Las plantillas se guardan con el `FORMATO` del lector que las creó: un mismo trabajador puede tener huellas de
dos marcas a la vez (útil al cambiar de lector), pero cada lector solo compara las de su formato.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field


class ErrorLector(Exception):
    """Fallo del lector o de su SDK (desconectado, sin controlador, error de captura…)."""


@dataclass
class InfoLector:
    driver: str
    modelo: str = ""
    fabricante: str = ""
    serie: str = ""
    ancho: int = 0
    alto: int = 0
    dpi: int = 0

    def descripcion(self):
        partes = [p for p in (self.fabricante, self.modelo) if p]
        texto = " ".join(partes) or self.driver
        return f"{texto} · S/N {self.serie}" if self.serie else texto


@dataclass
class Captura:
    plantilla: bytes
    imagen: bytes | None = None     # escala de grises de 8 bits, fila por fila (solo para mostrarla en pantalla)
    ancho: int = 0
    alto: int = 0
    calidad: int | None = None
    extra: dict = field(default_factory=dict)


class LectorHuellas(ABC):
    ID = "base"
    NOMBRE = "Lector genérico"
    FORMATO = "base"
    MODELOS = ""
    CAPTURAS_REGISTRO = 3   # veces que se pone el dedo al registrar una huella

    def __init__(self):
        self._plantillas = {}

    @classmethod
    def disponible(cls) -> tuple[bool, str]:
        """(True, "") si el SDK está instalado; si no, (False, qué falta)."""
        return True, ""

    @abstractmethod
    def abrir(self) -> InfoLector:
        """Conecta con el primer lector. ErrorLector si no hay ninguno."""

    @abstractmethod
    def cerrar(self):
        ...

    @abstractmethod
    def capturar(self) -> Captura | None:
        """Mira si hay un dedo puesto: devuelve la captura o None. No debe bloquear más de ~200 ms."""

    @abstractmethod
    def fusionar(self, plantillas: list[bytes]) -> bytes:
        """Une las capturas del registro en una plantilla de registro."""

    @abstractmethod
    def comparar(self, a: bytes, b: bytes) -> int:
        """Puntuación de coincidencia 1:1 (0 = no coinciden)."""

    def conectado(self) -> bool:
        """Comprobación rápida de que el lector sigue enchufado."""
        return True

    def senal(self, exito: bool):
        """Luz y sonido del lector (si los tiene). Debe volver rápido."""

    def configurar_senales(self, sonido=True, luces=True):
        self.sonido, self.luces = sonido, luces

    # ── Identificación 1:N ── (los SDK con memoria propia la sobrescriben)

    def cargar(self, plantillas: dict[int, bytes]):
        self._plantillas = dict(plantillas)

    def agregar(self, fid: int, plantilla: bytes):
        self._plantillas[fid] = plantilla

    def quitar(self, fid: int):
        self._plantillas.pop(fid, None)

    def identificar(self, plantilla: bytes) -> tuple[int, int] | None:
        """(fid, puntuación) de la plantilla guardada que más se parece, o None."""
        mejor = None
        for fid, guardada in self._plantillas.items():
            puntos = self.comparar(plantilla, guardada)
            if puntos > 0 and (mejor is None or puntos > mejor[1]):
                mejor = (fid, puntos)
        return mejor
