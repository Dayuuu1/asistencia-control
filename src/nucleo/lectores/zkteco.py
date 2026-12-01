"""Lectores ZKTeco con el SDK ZKFinger 5.x / 10.0 (libzkfp.dll).

Modelos USB compatibles: ZK9500, ZK4500, ZK6500, ZK8500R, SLK20R, Live20R. Hace falta instalar el controlador
del SDK («ZKFinger SDK V10.0-Windows-Lite\\setup.exe»), que deja libzkfp.dll en Windows\\System32.
También se busca la DLL junto al programa (carpeta `zkfinger`) o en la ruta de HUELLACONTROL_ZKFP.

Referencia: «ZKFinger Reader SDK C API» V2 (libzkfp.h, libzkfperrdef.h) y el demo oficial en C#:
- Se sondea con ZKFPM_AcquireFingerprint (0 = hay una captura nueva) cada ~200 ms.
- Registro: 3 capturas del mismo dedo (cada una se compara con la anterior con ZKFPM_DBMatch) que se unen
  con ZKFPM_DBMerge. Identificación 1:N en la memoria del SDK: ZKFPM_DBAdd / ZKFPM_DBIdentify.
- Parámetros (apéndice 1): 1 ancho, 2 alto, 3 DPI, 106 tamaño de imagen, 1101 fabricante, 1102 producto,
  1103 número de serie; 101/102/103 luz blanca/verde/roja y 104 zumbador (se encienden con 1 y hay que
  apagarlos con 0, salvo en el Live20R).
"""

import ctypes
import os
import sys
import threading
import time
from ctypes import POINTER, byref, c_int, c_uint, c_ubyte, c_void_p

from .base import Captura, ErrorLector, InfoLector, LectorHuellas

TAM_PLANTILLA = 2048

ERRORES = {
    1: "El SDK ya estaba iniciado", -1: "No se pudo iniciar la biblioteca de algoritmos",
    -2: "No se pudo iniciar la biblioteca de captura", -3: "No hay ningún lector conectado",
    -4: "Función no soportada", -5: "Parámetro no válido", -6: "No se pudo abrir el lector",
    -7: "Identificador no válido", -8: "Falló la captura", -9: "No se pudo extraer la plantilla",
    -10: "Operación interrumpida", -11: "Memoria insuficiente", -12: "El lector está ocupado",
    -13: "No se pudo agregar la plantilla", -14: "No se pudo borrar la plantilla", -17: "La operación falló",
    -18: "Captura cancelada", -20: "Las huellas no coinciden", -22: "No se pudieron unir las capturas",
    -23: "El lector no está abierto", -24: "El SDK no está iniciado", -25: "El lector ya estaba abierto",
    -26: "No se pudo cargar la imagen", -27: "No se pudo analizar la imagen", -28: "Tiempo de espera agotado",
}

P_ANCHO, P_ALTO, P_DPI = 1, 2, 3
P_LUZ_BLANCA, P_LUZ_VERDE, P_LUZ_ROJA, P_ZUMBADOR = 101, 102, 103, 104
P_FABRICANTE, P_PRODUCTO, P_SERIE = 1101, 1102, 1103


def _rutas_dll():
    nombre = "libzkfp.dll"
    propias = []
    if os.environ.get("HUELLACONTROL_ZKFP"):
        propias.append(os.environ["HUELLACONTROL_ZKFP"])
    base = getattr(sys, "_MEIPASS", None) or os.path.dirname(os.path.abspath(sys.argv[0] or "."))
    propias.append(os.path.join(base, "zkfinger", nombre))
    sistema = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", nombre)
    return [r for r in propias if os.path.isfile(r)] + [sistema, nombre]


_dll = None
_dll_error = ""
_dll_candado = threading.Lock()


def _cargar_dll():
    global _dll, _dll_error
    with _dll_candado:
        if _dll is not None:
            return _dll
        if os.name != "nt":
            _dll_error = "El SDK ZKFinger solo está disponible para Windows"
            return None
        for ruta in _rutas_dll():
            try:
                dll = ctypes.WinDLL(ruta)
                break
            except OSError as e:
                _dll_error = str(e)
        else:
            _dll_error = ("No se encontró libzkfp.dll. Instala el controlador del SDK ZKFinger (setup.exe) "
                          "en este equipo.")
            return None
        H = c_void_p
        firmas = {
            "ZKFPM_Init": ([], c_int), "ZKFPM_Terminate": ([], c_int), "ZKFPM_GetDeviceCount": ([], c_int),
            "ZKFPM_OpenDevice": ([c_int], H), "ZKFPM_CloseDevice": ([H], c_int),
            "ZKFPM_SetParameters": ([H, c_int, POINTER(c_ubyte), c_uint], c_int),
            "ZKFPM_GetParameters": ([H, c_int, POINTER(c_ubyte), POINTER(c_uint)], c_int),
            "ZKFPM_AcquireFingerprint": ([H, POINTER(c_ubyte), c_uint, POINTER(c_ubyte), POINTER(c_uint)], c_int),
            "ZKFPM_DBInit": ([], H), "ZKFPM_DBFree": ([H], c_int),
            "ZKFPM_DBMerge": ([H, POINTER(c_ubyte), POINTER(c_ubyte), POINTER(c_ubyte), POINTER(c_ubyte),
                               POINTER(c_uint)], c_int),
            "ZKFPM_DBAdd": ([H, c_uint, POINTER(c_ubyte), c_uint], c_int),
            "ZKFPM_DBDel": ([H, c_uint], c_int), "ZKFPM_DBClear": ([H], c_int),
            "ZKFPM_DBIdentify": ([H, POINTER(c_ubyte), c_uint, POINTER(c_uint), POINTER(c_uint)], c_int),
            "ZKFPM_DBMatch": ([H, POINTER(c_ubyte), c_uint, POINTER(c_ubyte), c_uint], c_int),
        }
        for nombre, (argumentos, resultado) in firmas.items():
            funcion = getattr(dll, nombre)
            funcion.argtypes, funcion.restype = argumentos, resultado
        _dll = dll
        return dll


def _buffer(datos: bytes):
    return (c_ubyte * len(datos)).from_buffer_copy(datos)


def _mensaje(codigo):
    return f"{ERRORES.get(codigo, 'Error del SDK')} (código {codigo})"


class LectorZKTeco(LectorHuellas):
    ID = "zkteco"
    NOMBRE = "ZKTeco (SDK ZKFinger)"
    FORMATO = "zkfinger10"
    MODELOS = "ZK9500, ZK4500, ZK6500, ZK8500R, SLK20R, Live20R"

    def __init__(self):
        super().__init__()
        self._dll = None
        self._dispositivo = None
        self._cache = None
        self._imagen = None
        self._plantilla = (c_ubyte * TAM_PLANTILLA)()
        self.info = None
        self.sonido = self.luces = True

    @classmethod
    def disponible(cls):
        return (True, "") if _cargar_dll() else (False, _dll_error)

    def abrir(self):
        self._dll = _cargar_dll()
        if not self._dll:
            raise ErrorLector(_dll_error)
        codigo = self._dll.ZKFPM_Init()
        if codigo in (-1, -2, -3):
            # El algoritmo del SDK se licencia con el sensor: sin un lector ZKTeco enchufado, Init falla con -1.
            raise ErrorLector(f"No se detecta ningún lector ZKTeco. Conéctelo a un puerto USB (código {codigo})")
        if codigo not in (0, 1):
            raise ErrorLector(_mensaje(codigo))
        if self._dll.ZKFPM_GetDeviceCount() <= 0:
            self._dll.ZKFPM_Terminate()
            raise ErrorLector("No hay ningún lector ZKTeco conectado")
        self._dispositivo = self._dll.ZKFPM_OpenDevice(0)
        if not self._dispositivo:
            self._dll.ZKFPM_Terminate()
            raise ErrorLector("No se pudo abrir el lector (¿lo está usando otro programa?)")
        self._cache = self._dll.ZKFPM_DBInit()
        if not self._cache:
            self.cerrar()
            raise ErrorLector("No se pudo iniciar la memoria de huellas del SDK")
        ancho, alto = self._entero(P_ANCHO), self._entero(P_ALTO)
        if not ancho or not alto:
            self.cerrar()
            raise ErrorLector("El lector no informó el tamaño de imagen")
        self._imagen = (c_ubyte * (ancho * alto))()
        self.info = InfoLector(driver=self.ID, modelo=self._texto(P_PRODUCTO) or "Lector ZKTeco",
                               fabricante=self._texto(P_FABRICANTE) or "ZKTeco", serie=self._texto(P_SERIE),
                               ancho=ancho, alto=alto, dpi=self._entero(P_DPI) or 500)
        if self._plantillas:
            self.cargar(self._plantillas)
        return self.info

    def cerrar(self):
        if not self._dll:
            return
        try:
            if self._cache:
                self._dll.ZKFPM_DBFree(self._cache)
            if self._dispositivo:
                self._dll.ZKFPM_CloseDevice(self._dispositivo)
            self._dll.ZKFPM_Terminate()
        except OSError:
            pass
        self._cache = self._dispositivo = None

    # ── Parámetros ──

    def _parametro(self, codigo, tamano=64):
        valor, largo = (c_ubyte * tamano)(), c_uint(tamano)
        if self._dll.ZKFPM_GetParameters(self._dispositivo, codigo, valor, byref(largo)) != 0:
            return None
        return bytes(valor[:largo.value])

    def _entero(self, codigo):
        datos = self._parametro(codigo, 4)
        return int.from_bytes(datos[:4].ljust(4, b"\0"), "little") if datos else 0

    def _texto(self, codigo):
        datos = self._parametro(codigo, 64) or b""
        return datos.split(b"\0", 1)[0].decode("ascii", "replace").strip()

    def _fijar(self, codigo, valor):
        datos = _buffer(int(valor).to_bytes(4, "little"))
        return self._dll.ZKFPM_SetParameters(self._dispositivo, codigo, datos, 4) == 0

    def conectado(self):
        return bool(self._dispositivo) and self._entero(P_ANCHO) > 0

    # ── Captura ──

    def capturar(self):
        if not self._dispositivo:
            raise ErrorLector("El lector no está abierto")
        largo = c_uint(TAM_PLANTILLA)
        codigo = self._dll.ZKFPM_AcquireFingerprint(self._dispositivo, self._imagen, len(self._imagen),
                                                    self._plantilla, byref(largo))
        if codigo != 0 or largo.value == 0:
            return None
        return Captura(plantilla=bytes(self._plantilla[:largo.value]), imagen=bytes(self._imagen),
                       ancho=self.info.ancho, alto=self.info.alto)

    def fusionar(self, plantillas):
        if len(plantillas) != 3:
            raise ErrorLector("El SDK ZKFinger necesita exactamente 3 capturas")
        salida, largo = (c_ubyte * TAM_PLANTILLA)(), c_uint(TAM_PLANTILLA)
        a, b, c = (_buffer(p) for p in plantillas)
        codigo = self._dll.ZKFPM_DBMerge(self._cache, a, b, c, salida, byref(largo))
        if codigo != 0:
            raise ErrorLector(_mensaje(codigo))
        return bytes(salida[:largo.value])

    def comparar(self, a, b):
        puntos = self._dll.ZKFPM_DBMatch(self._cache, _buffer(a), len(a), _buffer(b), len(b))
        return max(0, puntos)

    # ── 1:N en la memoria del SDK ──

    def cargar(self, plantillas):
        self._plantillas = dict(plantillas)
        if not self._cache:
            return
        self._dll.ZKFPM_DBClear(self._cache)
        for fid, plantilla in self._plantillas.items():
            self._dll.ZKFPM_DBAdd(self._cache, int(fid), _buffer(plantilla), len(plantilla))

    def agregar(self, fid, plantilla):
        self._plantillas[fid] = plantilla
        if self._cache:
            self._dll.ZKFPM_DBDel(self._cache, int(fid))
            codigo = self._dll.ZKFPM_DBAdd(self._cache, int(fid), _buffer(plantilla), len(plantilla))
            if codigo != 0:
                raise ErrorLector(_mensaje(codigo))

    def quitar(self, fid):
        self._plantillas.pop(fid, None)
        if self._cache:
            self._dll.ZKFPM_DBDel(self._cache, int(fid))

    def identificar(self, plantilla):
        if not self._cache or not self._plantillas:
            return None
        fid, puntos = c_uint(0), c_uint(0)
        codigo = self._dll.ZKFPM_DBIdentify(self._cache, _buffer(plantilla), len(plantilla), byref(fid), byref(puntos))
        return (int(fid.value), int(puntos.value)) if codigo == 0 and fid.value else None

    # ── Señales ──

    def senal(self, exito):
        if not self._dispositivo:
            return
        luz = P_LUZ_VERDE if exito else P_LUZ_ROJA
        try:
            if self.luces:
                self._fijar(luz, 1)
            if self.sonido:
                self._fijar(P_ZUMBADOR, 1)
            time.sleep(0.12 if exito else 0.35)
            if self.sonido:
                self._fijar(P_ZUMBADOR, 0)
            if self.luces:
                time.sleep(0.4)
                self._fijar(luz, 0)
        except OSError:
            pass
