import os

import pytest

from nucleo.seguridad import (Boveda, ClaveIlegible, hash_contrasena, hash_pin, problema_contrasena,
                              verificar_contrasena, verificar_pin)


def test_contrasena_hash_y_verificacion():
    guardado = hash_contrasena("Clave2026")
    assert guardado.startswith("scrypt$")
    assert verificar_contrasena("Clave2026", guardado)
    assert not verificar_contrasena("clave2026", guardado)
    assert hash_contrasena("Clave2026") != guardado  # sal distinta cada vez
    assert not verificar_contrasena("x", "basura")


def test_politica_de_contrasenas():
    assert problema_contrasena("corta1")
    assert problema_contrasena("solotexto")
    assert problema_contrasena("12345678")
    assert problema_contrasena("admin2026x", usuario="admin")
    assert problema_contrasena("Asistencia2026") is None


def test_pin():
    guardado = hash_pin("4321")
    assert verificar_pin("4321", guardado)
    assert not verificar_pin("1234", guardado)


def test_boveda_cifra_con_contexto(boveda):
    blob = boveda.cifrar(b"plantilla", "huella:1")
    assert boveda.descifrar(blob, "huella:1") == b"plantilla"
    with pytest.raises(Exception):
        boveda.descifrar(blob, "huella:2")  # no se puede pasar la plantilla a otro trabajador


def test_boveda_persiste_y_protege(tmp_path):
    ruta = str(tmp_path / "clave.dat")
    a = Boveda(ruta)
    firma = a.firmar("x", 1)
    b = Boveda(ruta)
    assert b.coincide(firma, "x", 1)
    contenido = open(ruta, "rb").read()
    assert a.exportar() not in contenido  # la clave nunca queda en claro en el disco (DPAPI)
    if os.name == "nt":
        assert a.protegida_por_windows


def test_boveda_danada(tmp_path):
    ruta = tmp_path / "clave.dat"
    ruta.write_bytes(b"HCK1\x01" + b"\x00" * 40)
    with pytest.raises(ClaveIlegible):
        Boveda(str(ruta))


def test_secretos_de_ajustes(boveda):
    assert boveda.revelar(boveda.secreto("Respaldo2026")) == "Respaldo2026"
