"""Importa trabajadores desde Excel (.xlsx) o CSV, y genera la plantilla para llenarlos.

Columnas reconocidas (la primera fila son los títulos; se aceptan con o sin tildes, en cualquier orden):
código, tipo doc, documento/dni, nombres, apellidos, área, cargo, horario, teléfono, correo, fecha de ingreso.
Solo documento, nombres y apellidos son obligatorios. Si el documento ya existe, se actualizan sus datos.
"""

import csv
import io
import re
from datetime import date, datetime

from . import config
from .basedatos import DatoDuplicado
from .utils import fecha_de_texto_usuario, para_buscar

COLUMNAS = {
    "codigo": ("codigo", "cod", "id"),
    "tipo_doc": ("tipo doc", "tipo documento", "tipo de documento"),
    "num_doc": ("documento", "dni", "num doc", "numero documento", "nro documento", "n documento", "doc"),
    "nombres": ("nombres", "nombre"),
    "apellidos": ("apellidos", "apellido"),
    "area": ("area", "departamento", "oficina"),
    "cargo": ("cargo", "puesto"),
    "horario": ("horario", "turno"),
    "telefono": ("telefono", "celular"),
    "correo": ("correo", "email", "e-mail", "correo electronico"),
    "fecha_ingreso": ("fecha ingreso", "fecha de ingreso", "ingreso"),
    "fecha_nacimiento": ("fecha nacimiento", "fecha de nacimiento", "nacimiento"),
    "remuneracion": ("remuneracion", "sueldo", "salario", "remuneracion mensual", "sueldo mensual"),
    "tipo_contrato": ("contrato", "tipo contrato", "tipo de contrato"),
    "fin_contrato": ("fin contrato", "fin de contrato", "vencimiento contrato"),
}
TITULOS_PLANTILLA = ["Código", "Tipo doc", "Documento", "Nombres", "Apellidos", "Área", "Cargo", "Horario",
                     "Teléfono", "Correo", "Fecha de ingreso", "Fecha de nacimiento", "Sueldo", "Contrato",
                     "Fin de contrato"]


def _clave(titulo):
    t = re.sub(r"[^a-z0-9 -]", " ", para_buscar(str(titulo or "")))
    t = re.sub(r"\s+", " ", t).strip()
    for clave, nombres in COLUMNAS.items():
        if t in nombres:
            return clave
    return None


def leer(ruta):
    """Filas como diccionarios con las claves de COLUMNAS."""
    if ruta.lower().endswith(".xlsx"):
        from openpyxl import load_workbook
        libro = load_workbook(ruta, read_only=True, data_only=True)
        filas = [list(f) for f in libro.active.iter_rows(values_only=True)]
        libro.close()
    else:
        with open(ruta, "rb") as f:
            crudo = f.read()
        texto = crudo.decode("utf-8-sig") if crudo.startswith(b"\xef\xbb\xbf") else _decodificar(crudo)
        separador = ";" if texto.split("\n", 1)[0].count(";") >= texto.split("\n", 1)[0].count(",") else ","
        filas = list(csv.reader(io.StringIO(texto), delimiter=separador))
    filas = [f for f in filas if any(v not in (None, "") for v in f)]
    if not filas:
        return []
    claves = [_clave(t) for t in filas[0]]
    if "num_doc" not in claves or "nombres" not in claves or "apellidos" not in claves:
        raise ValueError("El archivo debe tener columnas Documento, Nombres y Apellidos en la primera fila")
    resultado = []
    for fila in filas[1:]:
        datos = {}
        for clave, valor in zip(claves, fila):
            if clave and valor not in (None, ""):
                datos[clave] = valor
        resultado.append(datos)
    return resultado


def _decodificar(crudo):
    try:
        return crudo.decode("utf-8")
    except UnicodeDecodeError:
        return crudo.decode("cp1252")


def _texto(valor):
    if isinstance(valor, float) and valor.is_integer():
        valor = int(valor)
    return str(valor).strip() if valor is not None else ""


def importar(db, filas):
    """Crea o actualiza trabajadores. Devuelve (creados, actualizados, errores [(fila, motivo)])."""
    horarios = {para_buscar(h["nombre"]): h["id"] for h in db.horarios()}
    creados = actualizados = 0
    errores = []
    for numero, f in enumerate(filas, start=2):
        documento = re.sub(r"\s", "", _texto(f.get("num_doc")))
        nombres, apellidos = _texto(f.get("nombres")), _texto(f.get("apellidos"))
        tipo = _texto(f.get("tipo_doc")).upper() or "DNI"
        tipo = {"CARNE DE EXTRANJERIA": "CE", "PASAPORTE": "PAS"}.get(tipo, tipo)
        if tipo not in ("DNI", "CE", "PAS", "OTRO"):
            tipo = "OTRO"
        if tipo == "DNI" and documento.isdigit() and len(documento) < 8:
            documento = documento.zfill(8)  # Excel quita los ceros iniciales
        if not documento or not nombres or not apellidos:
            errores.append((numero, "Faltan el documento, los nombres o los apellidos"))
            continue
        if tipo == "DNI" and not re.fullmatch(r"\d{8}", documento):
            errores.append((numero, f"DNI no válido: {documento}"))
            continue
        datos = {"tipo_doc": tipo, "num_doc": documento, "nombres": nombres.title() if nombres.isupper() else nombres,
                 "apellidos": apellidos.title() if apellidos.isupper() else apellidos,
                 "cargo": _texto(f.get("cargo")), "telefono": _texto(f.get("telefono")),
                 "correo": _texto(f.get("correo"))}
        if f.get("area"):
            datos["area_id"] = db.area_id(_texto(f["area"]))
        if f.get("horario"):
            horario_id = horarios.get(para_buscar(_texto(f["horario"])))
            if horario_id is None:
                errores.append((numero, f"No existe el horario «{_texto(f['horario'])}» (se importó sin horario)"))
            else:
                datos["horario_id"] = horario_id
        for clave, nombre in (("fecha_ingreso", "ingreso"), ("fecha_nacimiento", "nacimiento"),
                              ("fin_contrato", "fin de contrato")):
            valor = f.get(clave)
            if not valor:
                continue
            try:
                if isinstance(valor, datetime):
                    valor = valor.date()
                datos[clave] = str(valor if isinstance(valor, date) else fecha_de_texto_usuario(_texto(valor)))
            except ValueError:
                errores.append((numero, f"Fecha de {nombre} no válida: {valor}"))
        if f.get("remuneracion") not in (None, ""):
            try:
                datos["remuneracion"] = round(float(_texto(f["remuneracion"]).replace(",", "")), 2)
            except ValueError:
                errores.append((numero, f"Sueldo no válido: {f['remuneracion']}"))
        if f.get("tipo_contrato"):
            buscado = para_buscar(_texto(f["tipo_contrato"]))
            clave = next((k for k, v in config.TIPOS_CONTRATO.items()
                          if buscado in (k, para_buscar(v)) or para_buscar(v).startswith(buscado)), None)
            if clave:
                datos["tipo_contrato"] = clave
            else:
                errores.append((numero, f"Tipo de contrato no reconocido: {f['tipo_contrato']}"))
        existente = db.empleado_por_documento(documento)
        try:
            if existente:
                if f.get("codigo"):
                    datos["codigo"] = _texto(f["codigo"])
                db.guardar_empleado(datos, existente["id"])
                actualizados += 1
            else:
                datos["codigo"] = _texto(f.get("codigo")) or db.siguiente_codigo()
                if "horario_id" not in datos and len(horarios) == 1:
                    datos["horario_id"] = next(iter(horarios.values()))
                db.guardar_empleado(datos)
                creados += 1
        except DatoDuplicado as e:
            errores.append((numero, str(e)))
    return creados, actualizados, errores


def plantilla(ruta):
    """Excel vacío con los títulos y una fila de ejemplo."""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    libro = Workbook()
    hoja = libro.active
    hoja.title = "Trabajadores"
    hoja.append(TITULOS_PLANTILLA)
    hoja.append(["0001", "DNI", "45678912", "Ana María", "Quispe Huamán", "Administración", "Asistente",
                 "Horario general", "987654321", "ana@empresa.pe", "01/03/2024", "15/08/1990", 1800,
                 "Plazo indeterminado", ""])
    for i, celda in enumerate(hoja[1], 1):
        celda.font = Font(bold=True, color="FFFFFF")
        celda.fill = PatternFill("solid", fgColor="2563EB")
        hoja.column_dimensions[celda.column_letter].width = 18
    for celda in hoja["C"]:
        celda.number_format = "@"
    libro.save(ruta)
