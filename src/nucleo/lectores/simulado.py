"""Lector simulado: para probar y demostrar el sistema sin un lector conectado.

Las «huellas» son 64 bytes aleatorios; dos coinciden si son iguales. La interfaz muestra un panel para
«poner el dedo» de un trabajador registrado o uno desconocido. Las plantillas quedan con formato
«simulado», así que nunca se confunden con las de un lector real.
"""

import math
import queue
import random
import secrets

from .base import Captura, InfoLector, LectorHuellas

_PREFIJO = b"SIM1"


def imagen_sintetica(semilla: bytes, ancho=200, alto=250) -> bytes:
    """Imagen en escala de grises parecida a una huella (crestas onduladas), distinta para cada semilla."""
    r = random.Random(semilla)
    cx, cy = ancho * r.uniform(0.42, 0.58), alto * r.uniform(0.38, 0.52)
    frecuencia, giro = r.uniform(0.33, 0.42), r.uniform(-0.6, 0.6)
    pixeles = bytearray(ancho * alto)
    for y in range(alto):
        for x in range(ancho):
            dx, dy = (x - cx) / (ancho * 0.46), (y - cy) / (alto * 0.47)
            if dx * dx + dy * dy > 1:
                pixeles[y * ancho + x] = 255
                continue
            px, py = x - cx, (y - cy) * 1.15
            radio = math.hypot(px, py) + 6 * math.sin(math.atan2(py, px) * 2 + giro)
            valor = 0.5 + 0.5 * math.sin(radio * frecuencia)
            pixeles[y * ancho + x] = int(40 + 190 * valor)
    return bytes(pixeles)


class LectorSimulado(LectorHuellas):
    ID = "simulado"
    NOMBRE = "Simulador (sin lector físico)"
    FORMATO = "simulado"
    MODELOS = "Modo de prueba y demostración"

    def __init__(self):
        super().__init__()
        self._cola = queue.Queue()
        self.abierto = False

    def abrir(self):
        self.abierto = True
        return InfoLector(driver=self.ID, modelo="Lector simulado", fabricante="HuellaControl", serie="DEMO",
                          ancho=200, alto=250, dpi=500)

    def cerrar(self):
        self.abierto = False

    # La interfaz llama a esto en lugar de poner un dedo de verdad.
    def poner_dedo(self, plantilla: bytes | None = None):
        """Encola una captura: la plantilla dada (dedo registrado) o una nueva al azar (dedo desconocido)."""
        self._cola.put(plantilla or self.nueva_plantilla())

    @staticmethod
    def nueva_plantilla():
        return _PREFIJO + secrets.token_bytes(60)

    def plantilla_de(self, fid):
        return self._plantillas.get(fid)

    def capturar(self):
        try:
            plantilla = self._cola.get_nowait()
        except queue.Empty:
            return None
        return Captura(plantilla=plantilla, imagen=imagen_sintetica(plantilla), ancho=200, alto=250, calidad=80)

    def fusionar(self, plantillas):
        return plantillas[0]

    def comparar(self, a, b):
        return 100 if a and b and bytes(a) == bytes(b) else 0
