"""Seguridad: contraseñas, clave maestra del equipo, cifrado de plantillas e integridad de registros.

- Contraseñas: scrypt (hashlib) con sal aleatoria; comparación en tiempo constante.
- Clave maestra: 32 bytes aleatorios guardados en `clave.dat`, protegidos con DPAPI de Windows en el ámbito
  del equipo (solo se pueden leer en esta PC). Si alguien copia la base de datos a otra PC, las plantillas de
  huellas no se pueden descifrar allí: para migrar se usa el respaldo cifrado con contraseña (respaldo.py).
- Plantillas biométricas (dato sensible, Ley 29733): AES-256-GCM con la subclave «plantillas»; los datos
  asociados (AAD) atan cada plantilla a su fila, así no se pueden intercambiar entre trabajadores.
- Integridad: HMAC-SHA256 encadenado de las marcaciones y de la bitácora con la subclave «integridad»:
  cualquier cambio, borrado o inserción hecha fuera del programa se detecta al verificar.
"""

import base64
import ctypes
import hashlib
import hmac
import os
import re
import secrets
import threading

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from . import config
from .utils import escribir_atomico

# ── Contraseñas ──

_SCRYPT = {"n": 2 ** 14, "r": 8, "p": 1}
LONGITUD_MINIMA = 8


def hash_contrasena(contrasena: str) -> str:
    sal = secrets.token_bytes(16)
    clave = hashlib.scrypt(contrasena.encode("utf-8"), salt=sal, dklen=32, **_SCRYPT)
    return "scrypt${n}${r}${p}${sal}${clave}".format(
        **_SCRYPT, sal=base64.b64encode(sal).decode(), clave=base64.b64encode(clave).decode())


def verificar_contrasena(contrasena: str, guardado: str) -> bool:
    try:
        esquema, n, r, p, sal, clave = (guardado or "").split("$")
        if esquema != "scrypt":
            return False
        calculada = hashlib.scrypt(contrasena.encode("utf-8"), salt=base64.b64decode(sal), dklen=32,
                                   n=int(n), r=int(r), p=int(p))
        return hmac.compare_digest(calculada, base64.b64decode(clave))
    except (ValueError, TypeError):
        return False


def problema_contrasena(contrasena: str, usuario: str = "") -> str | None:
    """Política mínima (OWASP ASVS nivel 1): None si la contraseña sirve, o el motivo si no."""
    if len(contrasena) < LONGITUD_MINIMA:
        return f"Debe tener al menos {LONGITUD_MINIMA} caracteres"
    if not re.search(r"[A-Za-zÁÉÍÓÚÑáéíóúñ]", contrasena) or not re.search(r"\d", contrasena):
        return "Debe combinar letras y números"
    if usuario and usuario.lower() in contrasena.lower():
        return "No debe contener el nombre de usuario"
    if contrasena.lower() in {"12345678", "password1", "contraseña1", "admin123", "qwerty123", "abc12345"}:
        return "Es demasiado común"
    return None


def hash_pin(pin: str) -> str:
    return hash_contrasena(f"pin:{pin}")


def verificar_pin(pin: str, guardado: str) -> bool:
    return verificar_contrasena(f"pin:{pin}", guardado)


# ── DPAPI (Windows) ──

class _Blob(ctypes.Structure):
    _fields_ = [("cbData", ctypes.c_uint32), ("pbData", ctypes.POINTER(ctypes.c_char))]


_ENTROPIA = b"HuellaControl/clave-maestra/v1"
_CRYPTPROTECT_UI_FORBIDDEN = 0x1
_CRYPTPROTECT_LOCAL_MACHINE = 0x4


def _dpapi(datos: bytes, proteger: bool) -> bytes:
    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    buffer_entrada = ctypes.create_string_buffer(datos, len(datos))
    buffer_entropia = ctypes.create_string_buffer(_ENTROPIA, len(_ENTROPIA))
    entrada = _Blob(len(datos), ctypes.cast(buffer_entrada, ctypes.POINTER(ctypes.c_char)))
    entropia = _Blob(len(_ENTROPIA), ctypes.cast(buffer_entropia, ctypes.POINTER(ctypes.c_char)))
    salida = _Blob()
    banderas = _CRYPTPROTECT_UI_FORBIDDEN | _CRYPTPROTECT_LOCAL_MACHINE
    if proteger:
        ok = crypt32.CryptProtectData(ctypes.byref(entrada), "HuellaControl", ctypes.byref(entropia), None, None,
                                      banderas, ctypes.byref(salida))
    else:
        ok = crypt32.CryptUnprotectData(ctypes.byref(entrada), None, ctypes.byref(entropia), None, None,
                                        banderas, ctypes.byref(salida))
    if not ok:
        raise OSError(ctypes.get_last_error(), "DPAPI no pudo procesar la clave")
    try:
        return ctypes.string_at(salida.pbData, salida.cbData)
    finally:
        kernel32.LocalFree(salida.pbData)


class ClaveIlegible(Exception):
    """La clave del equipo existe pero no se puede abrir (otra PC, Windows reinstalado o archivo dañado)."""


class Boveda:
    """Clave maestra del equipo y las operaciones que la usan."""

    _MAGIA = b"HCK1"

    def __init__(self, ruta=None):
        self.ruta = ruta or config.CLAVE_PATH
        self._candado = threading.Lock()
        self.protegida_por_windows = False
        self._maestra = self._cargar_o_crear()
        self._derivar()

    # Formato de clave.dat: «HCK1» + 1 byte (1 = DPAPI, 0 = sin proteger: solo fuera de Windows) + datos.
    def _cargar_o_crear(self) -> bytes:
        if os.path.exists(self.ruta):
            with open(self.ruta, "rb") as f:
                contenido = f.read()
            if not contenido.startswith(self._MAGIA) or len(contenido) < 6:
                raise ClaveIlegible("El archivo de la clave está dañado")
            modo, datos = contenido[4], contenido[5:]
            if modo == 1:
                try:
                    clave = _dpapi(datos, proteger=False)
                except (OSError, AttributeError) as e:
                    raise ClaveIlegible("Esta clave pertenece a otro equipo o a otra instalación de Windows") from e
                self.protegida_por_windows = True
            else:
                clave = datos
            if len(clave) != 32:
                raise ClaveIlegible("La clave tiene un tamaño inesperado")
            return clave
        clave = secrets.token_bytes(32)
        self._guardar(clave)
        return clave

    def _guardar(self, clave: bytes):
        if os.name == "nt":
            try:
                escribir_atomico(self.ruta, self._MAGIA + b"\x01" + _dpapi(clave, proteger=True))
                self.protegida_por_windows = True
                return
            except (OSError, AttributeError):
                pass
        escribir_atomico(self.ruta, self._MAGIA + b"\x00" + clave)
        self.protegida_por_windows = False
        try:
            os.chmod(self.ruta, 0o600)
        except OSError:
            pass

    def _derivar(self):
        def sub(etiqueta):
            return HKDF(algorithm=hashes.SHA256(), length=32, salt=None,
                        info=f"HuellaControl/{etiqueta}".encode()).derive(self._maestra)
        self._aes = AESGCM(sub("plantillas"))
        self._hmac = sub("integridad")

    # ── Migración ──

    def exportar(self) -> bytes:
        """La clave en claro: solo viaja dentro del respaldo cifrado con la contraseña del usuario."""
        return self._maestra

    def adoptar(self, clave: bytes):
        """Usa en este equipo la clave que venía en un respaldo (migración): se vuelve a proteger con DPAPI."""
        if len(clave) != 32:
            raise ValueError("Clave no válida")
        with self._candado:
            self._guardar(clave)
            self._maestra = clave
            self._derivar()

    # ── Cifrado de plantillas ──

    def cifrar(self, datos: bytes, contexto: str) -> bytes:
        nonce = secrets.token_bytes(12)
        return nonce + self._aes.encrypt(nonce, datos, contexto.encode())

    def descifrar(self, blob: bytes, contexto: str) -> bytes:
        return self._aes.decrypt(bytes(blob[:12]), bytes(blob[12:]), contexto.encode())

    def secreto(self, texto: str) -> str:
        """Cifra un texto corto (p. ej. la contraseña del respaldo automático) para guardarlo en los ajustes."""
        return base64.b64encode(self.cifrar(texto.encode("utf-8"), "ajuste")).decode()

    def revelar(self, guardado: str) -> str:
        return self.descifrar(base64.b64decode(guardado), "ajuste").decode("utf-8")

    # ── Integridad ──

    def firmar(self, *partes) -> str:
        mensaje = "\x1f".join("" if p is None else str(p) for p in partes).encode("utf-8")
        return hmac.new(self._hmac, mensaje, hashlib.sha256).hexdigest()

    def coincide(self, firma: str, *partes) -> bool:
        return hmac.compare_digest(firma or "", self.firmar(*partes))


# ── Respaldo cifrado con contraseña ──

_SCRYPT_RESPALDO = {"n": 2 ** 15, "r": 8, "p": 1}


def clave_de_contrasena(contrasena: str, sal: bytes, parametros=None) -> bytes:
    p = parametros or _SCRYPT_RESPALDO
    return hashlib.scrypt(contrasena.encode("utf-8"), salt=sal, dklen=32, n=p["n"], r=p["r"], p=p["p"],
                          maxmem=128 * 1024 * 1024)


def parametros_respaldo():
    return dict(_SCRYPT_RESPALDO)
