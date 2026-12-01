"""Respaldos y migración entre equipos.

Archivo .hcbak (respaldo cifrado, portátil):
    «HCBAK» + 0x01 | largo de la cabecera (4 bytes) | cabecera JSON | datos cifrados
- Cabecera (sin datos personales): versión del formato, fecha de creación, parámetros de scrypt, sal y nonce.
- Datos: un ZIP con la copia consistente de la base (API de respaldo de SQLite), la clave del equipo y un
  manifiesto (resumen y SHA-256), cifrado con AES-256-GCM. La clave sale de la contraseña con scrypt
  (2^15, 8, 1) y la cabecera va como dato asociado: si se toca un solo byte, el archivo no abre.

Restaurar en otra PC reemplaza los datos de esa PC (antes guarda una copia de seguridad local) y adopta la
clave que venía en el respaldo, protegida de nuevo con DPAPI: las huellas y la cadena de integridad siguen
siendo válidas en el equipo nuevo.

Copias locales: una por día (base SQLite + la clave protegida del equipo) en %LOCALAPPDATA%\\HuellaControl\\
respaldos; se guardan las últimas 14. Respaldo automático externo: un .hcbak diario en la carpeta elegida
(USB, disco externo, carpeta de red), se guardan los últimos 30.
"""

import base64
import glob
import hashlib
import io
import json
import os
import secrets
import shutil
import sqlite3
import tempfile
import zipfile
from datetime import datetime

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from . import config
from .basedatos import VERSION_ESQUEMA
from .seguridad import clave_de_contrasena, parametros_respaldo
from .utils import ahora, escribir_atomico, fh_texto, nombre_archivo

MAGIA = b"HCBAK\x01"
LOCALES_A_GUARDAR = 14
EXTERNOS_A_GUARDAR = 30


class RespaldoNoValido(Exception):
    pass


class ContrasenaIncorrecta(Exception):
    pass


# ── Exportar ──

def exportar(db, boveda, destino, contrasena, usuario=""):
    """Crea el respaldo cifrado en `destino`. Devuelve el manifiesto."""
    if len(contrasena or "") < 8:
        raise ValueError("La contraseña del respaldo debe tener al menos 8 caracteres")
    with tempfile.TemporaryDirectory(prefix="hc-") as temporal:
        copia = os.path.join(temporal, "asistencia.db")
        db.copiar_a(copia)
        with open(copia, "rb") as f:
            datos_db = f.read()
    resumen = db.resumen()
    manifiesto = {
        "app": config.APP_NOMBRE, "version": config.APP_VERSION, "esquema": VERSION_ESQUEMA,
        "creado": fh_texto(ahora()), "terminal": config.TERMINAL, "usuario": usuario,
        "empresa": db.ajuste("empresa_nombre"), "filas": resumen["filas"],
        "sha256_db": hashlib.sha256(datos_db).hexdigest(),
    }
    paquete = io.BytesIO()
    with zipfile.ZipFile(paquete, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("asistencia.db", datos_db)
        z.writestr("clave.bin", boveda.exportar())
        z.writestr("manifiesto.json", json.dumps(manifiesto, ensure_ascii=False, indent=2))
    sal, nonce = secrets.token_bytes(16), secrets.token_bytes(12)
    parametros = parametros_respaldo()
    cabecera = json.dumps({"formato": 1, "creado": manifiesto["creado"], "kdf": "scrypt", "parametros": parametros,
                           "sal": base64.b64encode(sal).decode(), "nonce": base64.b64encode(nonce).decode()},
                          separators=(",", ":")).encode()
    asociado = MAGIA + cabecera
    cifrado = AESGCM(clave_de_contrasena(contrasena, sal, parametros)).encrypt(nonce, paquete.getvalue(), asociado)
    escribir_atomico(destino, MAGIA + len(cabecera).to_bytes(4, "big") + cabecera + cifrado)
    return manifiesto


# ── Abrir y restaurar ──

def leer_cabecera(ruta):
    with open(ruta, "rb") as f:
        contenido = f.read()
    if not contenido.startswith(MAGIA) or len(contenido) < len(MAGIA) + 4:
        raise RespaldoNoValido("El archivo no es un respaldo de HuellaControl")
    largo = int.from_bytes(contenido[len(MAGIA):len(MAGIA) + 4], "big")
    inicio = len(MAGIA) + 4
    try:
        cabecera = json.loads(contenido[inicio:inicio + largo])
    except ValueError as e:
        raise RespaldoNoValido("La cabecera del respaldo está dañada") from e
    return cabecera, contenido[inicio:inicio + largo], contenido[inicio + largo:]


def abrir(ruta, contrasena):
    """Descifra y valida el respaldo. Devuelve {"manifiesto", "db": bytes, "clave": bytes}."""
    cabecera, cabecera_bytes, cifrado = leer_cabecera(ruta)
    try:
        sal, nonce = base64.b64decode(cabecera["sal"]), base64.b64decode(cabecera["nonce"])
        clave = clave_de_contrasena(contrasena, sal, cabecera["parametros"])
    except (KeyError, ValueError, TypeError) as e:
        raise RespaldoNoValido("La cabecera del respaldo está incompleta") from e
    try:
        datos = AESGCM(clave).decrypt(nonce, cifrado, MAGIA + cabecera_bytes)
    except InvalidTag as e:
        raise ContrasenaIncorrecta("Contraseña incorrecta o archivo modificado") from e
    try:
        with zipfile.ZipFile(io.BytesIO(datos)) as z:
            manifiesto = json.loads(z.read("manifiesto.json"))
            datos_db, clave_equipo = z.read("asistencia.db"), z.read("clave.bin")
    except (KeyError, zipfile.BadZipFile, ValueError) as e:
        raise RespaldoNoValido("El contenido del respaldo está incompleto") from e
    if hashlib.sha256(datos_db).hexdigest() != manifiesto.get("sha256_db"):
        raise RespaldoNoValido("La base de datos del respaldo no coincide con su huella SHA-256")
    if int(manifiesto.get("esquema", 0)) > VERSION_ESQUEMA:
        raise RespaldoNoValido("El respaldo es de una versión más nueva de HuellaControl: actualiza el programa")
    if len(clave_equipo) != 32:
        raise RespaldoNoValido("La clave del respaldo no es válida")
    _validar_base(datos_db)
    return {"manifiesto": manifiesto, "db": datos_db, "clave": clave_equipo}


def _validar_base(datos_db):
    with tempfile.TemporaryDirectory(prefix="hc-") as temporal:
        ruta = os.path.join(temporal, "prueba.db")
        with open(ruta, "wb") as f:
            f.write(datos_db)
        try:
            con = sqlite3.connect(ruta)
            try:
                if con.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                    raise RespaldoNoValido("La base de datos del respaldo está dañada")
                tablas = {f[0] for f in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
            finally:
                con.close()
        except sqlite3.DatabaseError as e:
            raise RespaldoNoValido("El respaldo no contiene una base de datos válida") from e
    if not {"empleados", "marcaciones", "usuarios", "huellas"} <= tablas:
        raise RespaldoNoValido("El respaldo no contiene las tablas de HuellaControl")


def copia_de_seguridad_previa(ruta_db=None, ruta_clave=None):
    """Guarda los datos actuales antes de reemplazarlos (la base ya debe estar cerrada)."""
    ruta_db, ruta_clave = ruta_db or config.BASE_DATOS, ruta_clave or config.CLAVE_PATH
    carpeta = os.path.join(config.RESPALDOS_DIR, f"antes-de-restaurar-{datetime.now():%Y%m%d-%H%M%S}")
    os.makedirs(carpeta, exist_ok=True)
    for ruta in (ruta_db, ruta_db + "-wal", ruta_clave):
        if os.path.exists(ruta):
            shutil.copy2(ruta, carpeta)
    return carpeta


def restaurar(paquete, boveda, ruta_db=None):
    """Reemplaza la base por la del respaldo y adopta su clave. La base debe estar cerrada."""
    ruta_db = ruta_db or config.BASE_DATOS
    copia_de_seguridad_previa(ruta_db, boveda.ruta)
    for sufijo in ("-wal", "-shm"):
        if os.path.exists(ruta_db + sufijo):
            os.remove(ruta_db + sufijo)
    escribir_atomico(ruta_db, paquete["db"])
    boveda.adoptar(paquete["clave"])


# ── Copias automáticas ──

def copia_local(db, boveda, forzar=False):
    """Una copia por día dentro del equipo. Devuelve la ruta creada o None si ya había una hoy."""
    carpeta = os.path.join(config.RESPALDOS_DIR, "diarios")
    destino = os.path.join(carpeta, f"asistencia-{datetime.now():%Y%m%d}.db")
    if os.path.exists(destino) and not forzar:
        return None
    db.copiar_a(destino)
    if os.path.exists(boveda.ruta):
        shutil.copy2(boveda.ruta, os.path.join(carpeta, "clave.dat"))
    _limpiar(os.path.join(carpeta, "asistencia-*.db"), LOCALES_A_GUARDAR)
    return destino


def nombre_respaldo(empresa):
    return f"HuellaControl-{nombre_archivo(empresa, 'empresa')}-{datetime.now():%Y%m%d-%H%M}{config.EXTENSION_RESPALDO}"


def copia_externa(db, boveda, carpeta, contrasena, empresa):
    if not os.path.isdir(carpeta):
        raise FileNotFoundError(f"La carpeta de respaldo no está disponible: {carpeta}")
    destino = os.path.join(carpeta, nombre_respaldo(empresa))
    exportar(db, boveda, destino, contrasena, usuario="automático")
    _limpiar(os.path.join(carpeta, f"HuellaControl-*{config.EXTENSION_RESPALDO}"), EXTERNOS_A_GUARDAR)
    return destino


def _limpiar(patron, conservar):
    archivos = sorted(glob.glob(patron))
    for viejo in archivos[:-conservar]:
        try:
            os.remove(viejo)
        except OSError:
            pass


def respaldos_locales():
    carpeta = os.path.join(config.RESPALDOS_DIR, "diarios")
    return sorted(glob.glob(os.path.join(carpeta, "asistencia-*.db")), reverse=True)
