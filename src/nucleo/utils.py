"""Funciones auxiliares: fechas y horas en español, minutos, texto y archivos."""

import json
import os
import re
import unicodedata
from datetime import date, datetime, time, timedelta

DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
DIAS_CORTOS = ["Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom"]
MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
         "noviembre", "diciembre"]
FORMATO_FH = "%Y-%m-%d %H:%M:%S"


# ── Fechas y horas ──

def ahora():
    """Fecha y hora local sin microsegundos (las marcaciones se guardan en hora local)."""
    return datetime.now().replace(microsecond=0)


def hoy():
    return date.today()


def fh_texto(valor: datetime) -> str:
    return valor.strftime(FORMATO_FH)


def fh_desde(texto):
    if not texto:
        return None
    if isinstance(texto, datetime):
        return texto
    return datetime.strptime(texto[:19], FORMATO_FH)


def fecha_desde(texto):
    if not texto:
        return None
    if isinstance(texto, date):
        return texto
    return date.fromisoformat(str(texto)[:10])


def hora_desde(texto):
    """«8:05», «08:05» o «0805» → time. None si está vacío; ValueError si no es una hora válida."""
    if texto is None:
        return None
    if isinstance(texto, time):
        return texto
    texto = str(texto).strip()
    if not texto:
        return None
    m = re.fullmatch(r"(\d{1,2}):?(\d{2})(?::(\d{2}))?", texto)
    if not m:
        raise ValueError(f"Hora no válida: {texto}")
    h, mi = int(m.group(1)), int(m.group(2))
    if h > 23 or mi > 59:
        raise ValueError(f"Hora no válida: {texto}")
    return time(h, mi)


def hora_texto(valor, segundos=False):
    if valor is None:
        return ""
    return valor.strftime("%H:%M:%S" if segundos else "%H:%M")


def combinar(dia: date, hora: time, dias_despues=0) -> datetime:
    return datetime.combine(dia + timedelta(days=dias_despues), hora)


def minutos_entre(inicio: datetime, fin: datetime) -> int:
    """Minutos completos entre dos momentos (los segundos sueltos no cuentan)."""
    return int((fin - inicio).total_seconds() // 60)


def fecha_larga(dia: date) -> str:
    return f"{DIAS[dia.weekday()]}, {dia.day} de {MESES[dia.month - 1]} de {dia.year}"


def fecha_media(dia: date) -> str:
    return f"{DIAS_CORTOS[dia.weekday()]} {dia.day:02d}/{dia.month:02d}/{dia.year}"


def fecha_corta(dia: date) -> str:
    return dia.strftime("%d/%m/%Y")


def fecha_de_texto_usuario(texto):
    """«30/11/2026», «30-11-2026» o «2026-11-30» → date (ValueError si no es válida)."""
    texto = (texto or "").strip()
    m = re.fullmatch(r"(\d{1,2})[/-](\d{1,2})[/-](\d{4})", texto)
    if m:
        return date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
    return date.fromisoformat(texto)


def inicio_semana(dia: date) -> date:
    return dia - timedelta(days=dia.weekday())


def inicio_mes(dia: date) -> date:
    return dia.replace(day=1)


def fin_mes(dia: date) -> date:
    siguiente = (dia.replace(day=28) + timedelta(days=4)).replace(day=1)
    return siguiente - timedelta(days=1)


def rango_fechas(desde: date, hasta: date):
    dia = desde
    while dia <= hasta:
        yield dia
        dia += timedelta(days=1)


def saludo(momento: datetime = None) -> str:
    h = (momento or datetime.now()).hour
    return "Buenos días" if h < 12 else "Buenas tardes" if h < 19 else "Buenas noches"


# ── Minutos ──

def duracion(minutos, vacio="—") -> str:
    """95 → «1 h 35 min»; 0 → vacío."""
    minutos = int(minutos or 0)
    if minutos <= 0:
        return vacio
    h, m = divmod(minutos, 60)
    if h and m:
        return f"{h} h {m:02d} min"
    return f"{h} h" if h else f"{m} min"


def hhmm(minutos, vacio="") -> str:
    """95 → «01:35» (para reportes y hojas de cálculo)."""
    minutos = int(minutos or 0)
    if minutos <= 0:
        return vacio
    return f"{minutos // 60:02d}:{minutos % 60:02d}"


# ── Texto ──

def sin_tildes(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", texto or "") if unicodedata.category(c) != "Mn")


def para_buscar(texto: str) -> str:
    return sin_tildes(texto).lower().strip()


def iniciales(nombres: str, apellidos: str = "") -> str:
    partes = [p for p in (nombres or "").split() if p][:1] + [p for p in (apellidos or "").split() if p][:1]
    return "".join(p[0] for p in partes).upper() or "?"


def nombre_archivo(texto: str, defecto="reporte") -> str:
    texto = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', " ", sin_tildes(texto or "")).strip(" .")
    return re.sub(r"\s+", "_", texto)[:80] or defecto


def plural(n, singular, plural_=None):
    return f"{n} {singular if n == 1 else plural_ or singular + 's'}"


def formatear_bytes(n):
    n = float(n or 0)
    for unidad in ("B", "KB", "MB", "GB"):
        if n < 1024 or unidad == "GB":
            return f"{n:.0f} {unidad}" if unidad == "B" else f"{n:.1f} {unidad}"
        n /= 1024
    return f"{n:.1f} GB"


# ── Archivos ──

def leer_json(ruta, defecto):
    try:
        with open(ruta, encoding="utf-8") as f:
            datos = json.load(f)
        return datos if isinstance(datos, type(defecto)) else defecto
    except (OSError, ValueError):
        return defecto


def escribir_atomico(ruta, datos: bytes):
    """Escribe en un temporal y lo reemplaza de una vez: nunca queda un archivo a medias."""
    os.makedirs(os.path.dirname(ruta) or ".", exist_ok=True)
    temporal = ruta + ".tmp"
    with open(temporal, "wb") as f:
        f.write(datos)
        f.flush()
        os.fsync(f.fileno())
    os.replace(temporal, ruta)


def abrir_con_sistema(ruta):
    """Abre un archivo o carpeta con el programa predeterminado de Windows."""
    try:
        if os.name == "nt":
            os.startfile(ruta)  # noqa: S606 - ruta elegida o creada por la propia app
        else:
            import subprocess
            subprocess.Popen(["xdg-open", ruta])
        return True
    except OSError:
        return False
