"""Reportes: arman los datos (columnas y filas) que la interfaz muestra y exportar.py guarda en Excel, PDF o CSV.

Los valores se guardan crudos (minutos, fechas, horas) y cada exportador les da el formato que corresponde.
"""

from dataclasses import dataclass, field
from datetime import date, datetime, time

from . import config
from .asistencia import ESTADOS, calcular_periodo, resumir
from .utils import fecha_corta, fecha_media, fh_desde, hhmm, hora_texto

TIPOS = {
    "registro": ("Registro de control de asistencia",
                 "Formato del D.S. 004-2006-TR: ingreso, salida y sobretiempo por trabajador, con firmas."),
    "detallado": ("Asistencia detallada", "Cada trabajador en cada día: marcas, horas, tardanza y estado."),
    "resumen": ("Resumen por trabajador", "Totales del período: asistencias, faltas, tardanzas y horas."),
    "tardanzas": ("Tardanzas", "Solo los días con tardanza, con los minutos de cada una."),
    "faltas": ("Faltas e incompletos", "Inasistencias sin justificar y jornadas sin entrada o salida."),
    "sobretiempo": ("Horas extra", "Sobretiempo por día, desde el mínimo configurado."),
    "marcaciones": ("Marcaciones (auditoría)", "Cada marca con su método, terminal y si fue anulada o manual."),
}


@dataclass
class Columna:
    titulo: str
    clave: str
    ancho: float = 10          # ancho relativo (≈ caracteres)
    tipo: str = "texto"        # texto | fecha | hora | minutos | entero | porcentaje | moneda | estado
    alinear: str = ""          # izq | der | centro ("" = según el tipo)

    @property
    def alineacion(self):
        if self.alinear:
            return self.alinear
        return "der" if self.tipo in ("minutos", "entero", "porcentaje", "moneda") else \
            "centro" if self.tipo in ("fecha", "hora", "estado") else "izq"


@dataclass
class Reporte:
    tipo: str
    titulo: str
    periodo: str
    columnas: list
    filas: list
    totales: dict | None = None
    grupos: list | None = None   # [(empleado, filas)] para imprimir una sección por trabajador
    horizontal: bool = True
    firmas: bool = False
    notas: list = field(default_factory=list)
    prefijo_plano: list = field(default_factory=list)  # columnas que se agregan al exportar sin secciones

    @property
    def planas(self):
        """Columnas para Excel, CSV y la vista previa (una sola tabla, sin secciones por trabajador)."""
        return self.prefijo_plano + self.columnas


def formatear(valor, tipo):
    """Texto para mostrar en pantalla, PDF o CSV."""
    if valor is None or valor == "":
        return ""
    if tipo == "fecha":
        return fecha_corta(valor) if isinstance(valor, date) else str(valor)
    if tipo == "hora":
        if isinstance(valor, datetime):
            return valor.strftime("%H:%M")
        return hora_texto(valor) if isinstance(valor, time) else str(valor)
    if tipo == "minutos":
        return hhmm(valor)
    if tipo == "porcentaje":
        return f"{valor:.1f} %"
    if tipo == "moneda":
        return f"{float(valor):,.2f}"
    if tipo == "entero":
        return str(int(valor)) if valor else "0"
    return str(valor)


def _nombre(e):
    return f"{e['apellidos']}, {e['nombres']}"


def _filtrar(db, area_id=None, empleado_id=None):
    if empleado_id:
        e = db.empleado(empleado_id)
        return [e] if e else []
    if area_id:
        return [e for e in db.empleados() if e["area_id"] == area_id]
    return None


def generar(db, tipo, desde, hasta, area_id=None, empleado_id=None, momento=None):
    periodo = f"Del {fecha_corta(desde)} al {fecha_corta(hasta)}" if desde != hasta else fecha_media(desde)
    titulo = TIPOS[tipo][0]
    if tipo == "marcaciones":
        return _marcaciones(db, desde, hasta, area_id, empleado_id, titulo, periodo)
    empleados = _filtrar(db, area_id, empleado_id)
    if empleados is not None and not empleados:
        return Reporte(tipo, titulo, periodo, [], [])
    resultados = calcular_periodo(db, desde, hasta, empleados, momento)
    return {
        "registro": _registro, "detallado": _detallado, "resumen": _resumen, "tardanzas": _tardanzas,
        "faltas": _faltas, "sobretiempo": _sobretiempo,
    }[tipo](resultados, titulo, periodo)


def _fila_dia(r):
    e = r.empleado
    return {
        "fecha": r.fecha, "codigo": e["codigo"], "documento": e["num_doc"], "trabajador": _nombre(e),
        "area": e.get("area") or "", "horario": r.programado.texto(False) if r.programado else "—",
        "entrada": r.entrada, "salida_ref": r.salida_ref, "retorno_ref": r.retorno_ref, "salida": r.salida,
        "trabajado": r.trabajado, "tardanza": r.tardanza, "extra": r.extra,
        "salida_anticipada": r.salida_anticipada, "estado": r.etiqueta, "_color": r.color, "_estado": r.estado,
        "observaciones": "; ".join(filter(None, [r.detalle, *r.observaciones])),
    }


def _detallado(resultados, titulo, periodo):
    columnas = [
        Columna("Fecha", "fecha", 9, "fecha"), Columna("Código", "codigo", 6), Columna("Trabajador", "trabajador", 24),
        Columna("Área", "area", 12), Columna("Horario", "horario", 10, alinear="centro"),
        Columna("Entrada", "entrada", 6, "hora"), Columna("Sal. ref.", "salida_ref", 6, "hora"),
        Columna("Ret. ref.", "retorno_ref", 6, "hora"), Columna("Salida", "salida", 6, "hora"),
        Columna("Trabajado", "trabajado", 7, "minutos"), Columna("Tardanza", "tardanza", 7, "minutos"),
        Columna("Extra", "extra", 6, "minutos"), Columna("Estado", "estado", 9, "estado"),
        Columna("Observaciones", "observaciones", 22),
    ]
    filas = [_fila_dia(r) for r in sorted(resultados, key=lambda r: (r.fecha, _nombre(r.empleado)))]
    totales = {"trabajador": f"{len(filas)} registros", "trabajado": sum(f["trabajado"] for f in filas),
               "tardanza": sum(f["tardanza"] for f in filas), "extra": sum(f["extra"] for f in filas)}
    return Reporte("detallado", titulo, periodo, columnas, filas, totales)


def _registro(resultados, titulo, periodo):
    columnas = [
        Columna("Fecha", "fecha", 10, "fecha"), Columna("Día", "dia", 6, alinear="centro"),
        Columna("Ingreso", "entrada", 7, "hora"), Columna("Salida refrigerio", "salida_ref", 9, "hora"),
        Columna("Retorno refrigerio", "retorno_ref", 9, "hora"), Columna("Salida", "salida", 7, "hora"),
        Columna("Horas laboradas", "trabajado", 8, "minutos"), Columna("Tardanza", "tardanza", 7, "minutos"),
        Columna("Sobretiempo", "extra", 8, "minutos"), Columna("Situación", "estado", 10, "estado"),
        Columna("Observaciones", "observaciones", 22),
    ]
    grupos, filas = [], []
    por_empleado = {}
    for r in resultados:
        por_empleado.setdefault(r.empleado["id"], []).append(r)
    for lista in sorted(por_empleado.values(), key=lambda l: _nombre(l[0].empleado)):
        propias = []
        for r in sorted(lista, key=lambda r: r.fecha):
            fila = _fila_dia(r)
            fila["dia"] = ["Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom"][r.fecha.weekday()]
            propias.append(fila)
        total = {"fecha": "Total", "trabajado": sum(f["trabajado"] for f in propias),
                 "tardanza": sum(f["tardanza"] for f in propias), "extra": sum(f["extra"] for f in propias)}
        grupos.append((lista[0].empleado, propias, total))
        filas.extend(propias)
    reporte = Reporte("registro", titulo, periodo, columnas, filas, None, grupos, horizontal=True, firmas=True,
                      prefijo_plano=[Columna("Código", "codigo", 6), Columna("Documento", "documento", 8),
                                     Columna("Trabajador", "trabajador", 24)])
    reporte.notas.append("Registro permanente de control de asistencia (D.S. N.° 004-2006-TR). Las horas se "
                         "consignan en formato de 24 horas (HH:MM).")
    return reporte


def _resumen(resultados, titulo, periodo):
    columnas = [
        Columna("Código", "codigo", 6), Columna("Trabajador", "trabajador", 26), Columna("Área", "area", 14),
        Columna("Días lab.", "dias", 6, "entero"), Columna("Asistió", "asistencias", 6, "entero"),
        Columna("Faltas", "faltas", 6, "entero"), Columna("Tardanzas", "tardanzas", 7, "entero"),
        Columna("Min. tardanza", "minutos_tardanza", 8, "minutos"), Columna("Justif.", "justificados", 6, "entero"),
        Columna("Incompl.", "incompletos", 6, "entero"), Columna("Trabajado", "trabajado", 8, "minutos"),
        Columna("Extra", "extra", 7, "minutos"), Columna("% asist.", "porcentaje", 7, "porcentaje"),
    ]
    filas = []
    for s in sorted(resumir(resultados), key=lambda s: _nombre(s.empleado)):
        e = s.empleado
        filas.append({"codigo": e["codigo"], "trabajador": _nombre(e), "area": e.get("area") or "", "dias": s.dias,
                      "asistencias": s.asistencias, "faltas": s.faltas, "tardanzas": s.tardanzas,
                      "minutos_tardanza": s.minutos_tardanza, "justificados": s.justificados,
                      "incompletos": s.incompletos, "trabajado": s.trabajado, "extra": s.extra,
                      "porcentaje": s.porcentaje_asistencia})
    claves = ("dias", "asistencias", "faltas", "tardanzas", "minutos_tardanza", "justificados", "incompletos",
              "trabajado", "extra")
    totales = {k: sum(f[k] for f in filas) for k in claves}
    totales["trabajador"] = f"{len(filas)} trabajadores"
    base = totales["dias"] - totales["justificados"]
    totales["porcentaje"] = round(100 * totales["asistencias"] / base, 1) if base > 0 else 0.0
    return Reporte("resumen", titulo, periodo, columnas, filas, totales)


def _tardanzas(resultados, titulo, periodo):
    columnas = [
        Columna("Fecha", "fecha", 9, "fecha"), Columna("Código", "codigo", 6), Columna("Trabajador", "trabajador", 26),
        Columna("Área", "area", 14), Columna("Hora programada", "programada", 9, "hora"),
        Columna("Tolerancia", "tolerancia", 8, alinear="centro"), Columna("Hora de entrada", "entrada", 9, "hora"),
        Columna("Tardanza", "tardanza", 8, "minutos"), Columna("Minutos", "minutos", 7, "entero"),
    ]
    filas = []
    for r in sorted((r for r in resultados if r.tardanza), key=lambda r: (r.fecha, _nombre(r.empleado))):
        fila = _fila_dia(r)
        fila.update(programada=r.programado.entrada if r.programado else None,
                    tolerancia=f"{r.programado.tolerancia} min" if r.programado else "", minutos=r.tardanza)
        filas.append(fila)
    totales = {"trabajador": f"{len(filas)} tardanzas", "tardanza": sum(f["tardanza"] for f in filas),
               "minutos": sum(f["tardanza"] for f in filas)}
    return Reporte("tardanzas", titulo, periodo, columnas, filas, totales, horizontal=False)


def _faltas(resultados, titulo, periodo):
    columnas = [
        Columna("Fecha", "fecha", 9, "fecha"), Columna("Código", "codigo", 6), Columna("Trabajador", "trabajador", 26),
        Columna("Área", "area", 14), Columna("Horario", "horario", 10, alinear="centro"),
        Columna("Situación", "estado", 9, "estado"), Columna("Detalle", "observaciones", 26),
    ]
    filas = [_fila_dia(r) for r in sorted((r for r in resultados if r.estado in ("falta", "incompleto")),
                                          key=lambda r: (r.fecha, _nombre(r.empleado)))]
    faltas = sum(1 for f in filas if f["_estado"] == "falta")
    totales = {"trabajador": f"{faltas} faltas · {len(filas) - faltas} incompletos"}
    return Reporte("faltas", titulo, periodo, columnas, filas, totales, horizontal=False)


def _sobretiempo(resultados, titulo, periodo):
    columnas = [
        Columna("Fecha", "fecha", 9, "fecha"), Columna("Código", "codigo", 6), Columna("Trabajador", "trabajador", 26),
        Columna("Área", "area", 14), Columna("Salida programada", "programada", 9, "hora"),
        Columna("Salida real", "salida", 8, "hora"), Columna("Trabajado", "trabajado", 8, "minutos"),
        Columna("Horas extra", "extra", 8, "minutos"), Columna("Observaciones", "observaciones", 20),
    ]
    filas = []
    for r in sorted((r for r in resultados if r.extra), key=lambda r: (r.fecha, _nombre(r.empleado))):
        fila = _fila_dia(r)
        fila["programada"] = r.programado.salida if r.programado else None
        filas.append(fila)
    totales = {"trabajador": f"{len(filas)} días", "trabajado": sum(f["trabajado"] for f in filas),
               "extra": sum(f["extra"] for f in filas)}
    return Reporte("sobretiempo", titulo, periodo, columnas, filas, totales, horizontal=False)


def _marcaciones(db, desde, hasta, area_id, empleado_id, titulo, periodo):
    columnas = [
        Columna("N.°", "id", 5, "entero"), Columna("Jornada", "jornada", 9, "fecha"),
        Columna("Fecha y hora", "fecha_hora", 13, alinear="centro"), Columna("Código", "codigo", 6),
        Columna("Documento", "documento", 8), Columna("Trabajador", "trabajador", 24),
        Columna("Tipo", "tipo", 11), Columna("Método", "metodo", 8), Columna("Terminal", "terminal", 10),
        Columna("Estado", "estado", 8, "estado"), Columna("Observación", "observacion", 26),
    ]
    filas = []
    for m in db.marcaciones(desde, hasta, empleado_id):
        if area_id and m["area_id"] != area_id:
            continue
        anulada = m["anulada_motivo"] is not None
        notas = []
        if m["metodo"] == "manual":
            notas.append(f"Agregada por {m['usuario']}: {m['motivo']}")
        if anulada:
            notas.append(f"Anulada por {m['anulada_por']} ({m['anulada_fecha'][:16]}): {m['anulada_motivo']}")
        filas.append({
            "id": m["id"], "jornada": date.fromisoformat(m["jornada"]), "fecha_hora": fh_desde(m["fecha_hora"]).strftime("%d/%m/%Y %H:%M:%S"),
            "codigo": m["codigo"], "documento": m["num_doc"], "trabajador": f"{m['apellidos']}, {m['nombres']}",
            "tipo": config.TIPOS_MARCA[m["tipo"]], "metodo": config.METODOS.get(m["metodo"], m["metodo"]),
            "terminal": m["terminal"] or "", "estado": "Anulada" if anulada else "Válida",
            "_color": ESTADOS["falta"][1] if anulada else ESTADOS["puntual"][1], "observacion": " · ".join(notas),
        })
    totales = {"trabajador": f"{len(filas)} marcaciones"}
    return Reporte("marcaciones", titulo, periodo, columnas, filas, totales)
