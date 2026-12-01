"""Pre-planilla: lo que la asistencia del período significa en remuneración (cálculo referencial).

Sirve para preparar la planilla, no la reemplaza: no calcula renta de 5.ª categoría, CTS, gratificaciones,
vacaciones truncas ni la PLAME. Los porcentajes (ONP, AFP, EsSalud, RMV) se configuran en Ajustes porque
cambian con el tiempo y entre AFP.

Reglas (régimen general de la actividad privada, Perú):
- Valor día = remuneración mensual / 30. Valor hora = valor día / horas de la jornada ordinaria del día.
- Básico del período: mes completo = la remuneración mensual; quincena = la mitad; si ingresó dentro del
  período, la parte proporcional (30 días de base). Pago por día: se toma como mensual = día × 30.
  Pago por hora: horas trabajadas × tarifa (lo no trabajado simplemente no se paga).
- Falta injustificada o licencia sin goce: se descuenta un día. Tardanza: los minutos al valor minuto del día.
- Horas extra (D.S. 007-2002-TR): valor hora + 25 % las dos primeras del día y + 35 % las siguientes.
- Asignación familiar: 10 % de la RMV (proporcional al período).
- Aporte al sistema de pensiones sobre el bruto; EsSalud (9 %) es del empleador y solo se informa.
"""

from dataclasses import dataclass, field
from datetime import date

from . import config
from .asistencia import calcular_periodo, resumir
from .reportes import Columna, Reporte
from .utils import fecha_corta, fecha_desde, fin_mes

MESES_TITULO = ["Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", "Julio", "Agosto", "Septiembre", "Octubre",
                "Noviembre", "Diciembre"]


def periodo(anio, mes, parte="mes"):
    """(desde, hasta, texto) del mes o de una de sus quincenas."""
    inicio = date(anio, mes, 1)
    if parte == "q1":
        return inicio, date(anio, mes, 15), f"1.ª quincena de {MESES_TITULO[mes - 1].lower()} {anio}"
    if parte == "q2":
        return date(anio, mes, 16), fin_mes(inicio), f"2.ª quincena de {MESES_TITULO[mes - 1].lower()} {anio}"
    return inicio, fin_mes(inicio), f"{MESES_TITULO[mes - 1]} {anio}"


@dataclass
class Concepto:
    nombre: str
    monto: float
    detalle: str = ""


@dataclass
class FilaPlanilla:
    empleado: dict
    dias_base: int = 0
    dias_pagados: float = 0
    tipo_pago: str = "mensual"
    remuneracion: float = 0.0
    valor_dia: float = 0.0
    valor_hora: float = 0.0
    basico: float = 0.0
    asignacion: float = 0.0
    faltas: int = 0
    desc_faltas: float = 0.0
    min_tardanza: int = 0
    desc_tardanza: float = 0.0
    min_extra_1: int = 0
    min_extra_2: int = 0
    pago_extra: float = 0.0
    horas_trabajadas: float = 0.0
    ingresos: list = field(default_factory=list)      # [Concepto] bonos, comisiones…
    descuentos: list = field(default_factory=list)    # [Concepto] adelantos, préstamos…
    bruto: float = 0.0
    pension: str = ""
    pct_pension: float = 0.0
    aporte_pension: float = 0.0
    neto: float = 0.0
    essalud: float = 0.0
    observaciones: list = field(default_factory=list)

    @property
    def sin_remuneracion(self):
        return self.remuneracion <= 0

    @property
    def total_ingresos(self):
        return round(sum(c.monto for c in self.ingresos), 2)

    @property
    def total_descuentos(self):
        return round(sum(c.monto for c in self.descuentos), 2)

    @property
    def total_descuentos_asistencia(self):
        return round(self.desc_faltas + self.desc_tardanza, 2)


def _dias_base(desde, hasta):
    if desde.day == 1 and hasta == fin_mes(desde):
        return 30
    if (desde.day, hasta.day) == (1, 15) or (desde.day == 16 and hasta == fin_mes(desde)):
        return 15
    return min(30, (hasta - desde).days + 1)


def calcular(db, desde, hasta, empleados=None, momento=None):
    ajustes = db.ajustes()
    resultados = calcular_periodo(db, desde, hasta, empleados, momento)
    por_empleado = {}
    for r in resultados:
        por_empleado.setdefault(r.empleado["id"], []).append(r)
    resumenes = {s.empleado["id"]: s for s in resumir(resultados)}
    movimientos = {}
    for m in db.movimientos(desde, hasta):
        movimientos.setdefault(m["empleado_id"], []).append(m)
    rmv = float(ajustes.get("rmv") or 0)
    recargo1 = float(ajustes.get("recargo_he_1") or 0) / 100
    recargo2 = float(ajustes.get("recargo_he_2") or 0) / 100
    base = _dias_base(desde, hasta)
    filas = []
    for empleado_id, dias in por_empleado.items():
        e = dias[0].empleado
        f = FilaPlanilla(empleado=e, dias_base=base, tipo_pago=e.get("tipo_pago") or "mensual",
                         remuneracion=float(e.get("remuneracion") or 0), pension=e.get("pension") or "")
        resumen = resumenes[empleado_id]
        ingreso = fecha_desde(e.get("fecha_ingreso")) if e.get("fecha_ingreso") else None
        inicio = max(desde, ingreso) if ingreso else desde
        dias_vinculo = (hasta - inicio).days + 1
        proporcion = base if inicio == desde else min(base, dias_vinculo)  # días del período con vínculo
        f.dias_pagados = proporcion
        jornadas = [r.programado.minutos_jornada() for r in dias if r.programado and r.programado.minutos_jornada()]
        jornada_media = (sum(jornadas) / len(jornadas)) if jornadas else 480
        f.horas_trabajadas = round(resumen.trabajado / 60, 2)

        if f.tipo_pago == "hora":
            f.valor_hora = f.remuneracion
            f.valor_dia = round(f.valor_hora * jornada_media / 60, 2)
            f.basico = round(resumen.trabajado / 60 * f.valor_hora, 2)
            f.dias_pagados = resumen.asistencias
        else:
            mensual = f.remuneracion * 30 if f.tipo_pago == "diario" else f.remuneracion
            f.valor_dia = mensual / 30
            f.valor_hora = f.valor_dia / (jornada_media / 60)
            f.basico = round(mensual * proporcion / 30, 2)
            sin_goce = [r for r in dias if r.estado == "justificado" and r.justificacion
                        and r.justificacion.get("tipo") in config.JUSTIFICACIONES_SIN_GOCE]
            f.faltas = resumen.faltas + len(sin_goce)
            if ajustes.get("descontar_faltas", True):
                f.desc_faltas = round(f.faltas * f.valor_dia, 2)
            f.min_tardanza = resumen.minutos_tardanza
            if ajustes.get("descontar_tardanzas", True):
                f.desc_tardanza = round(sum(
                    r.tardanza * f.valor_dia / (r.programado.minutos_jornada() or jornada_media)
                    for r in dias if r.tardanza and r.programado), 2)
        if ajustes.get("pagar_horas_extra", True):
            pago = 0.0
            for r in dias:
                if not r.extra:
                    continue
                primeros, resto = min(r.extra, 120), max(0, r.extra - 120)
                f.min_extra_1 += primeros
                f.min_extra_2 += resto
                valor_minuto = f.valor_hora / 60
                if f.tipo_pago == "hora":  # las horas extra ya están en el básico: solo se agrega el recargo
                    pago += valor_minuto * (primeros * recargo1 + resto * recargo2)
                else:
                    pago += valor_minuto * (primeros * (1 + recargo1) + resto * (1 + recargo2))
            f.pago_extra = round(pago, 2)
        if e.get("asignacion_familiar"):
            f.asignacion = round(rmv * 0.10 * proporcion / 30, 2)
        for m in movimientos.get(empleado_id, []):
            concepto = Concepto(m["concepto"], round(float(m["monto"]), 2), m["detalle"] or "")
            (f.ingresos if m["tipo"] == "ingreso" else f.descuentos).append(concepto)
        f.bruto = round(max(0.0, f.basico + f.asignacion + f.pago_extra + f.total_ingresos - f.desc_faltas
                            - f.desc_tardanza), 2)
        if f.pension == "ONP":
            f.pct_pension = float(ajustes.get("pct_onp") or 0)
        elif f.pension == "AFP":
            f.pct_pension = float(ajustes.get("pct_afp") or 0)
        f.aporte_pension = round(f.bruto * f.pct_pension / 100, 2)
        f.neto = round(f.bruto - f.aporte_pension - f.total_descuentos, 2)
        f.essalud = round(f.bruto * float(ajustes.get("pct_essalud") or 0) / 100, 2) if f.bruto else 0.0
        if f.sin_remuneracion:
            f.observaciones.append("Sin remuneración registrada en su ficha")
        if resumen.incompletos:
            f.observaciones.append(f"{resumen.incompletos} jornada(s) incompleta(s) por revisar")
        if f.neto < 0:
            f.observaciones.append("Los descuentos superan los ingresos")
        filas.append(f)
    filas.sort(key=lambda f: (f.empleado["apellidos"], f.empleado["nombres"]))
    return filas


def totales(filas):
    claves = ("basico", "asignacion", "pago_extra", "desc_faltas", "desc_tardanza", "bruto", "aporte_pension",
              "neto", "essalud")
    resultado = {k: round(sum(getattr(f, k) for f in filas), 2) for k in claves}
    resultado["ingresos"] = round(sum(f.total_ingresos for f in filas), 2)
    resultado["descuentos"] = round(sum(f.total_descuentos for f in filas), 2)
    return resultado


def reporte(filas, titulo_periodo, desde, hasta):
    """La pre-planilla como Reporte (para exportar a Excel, PDF o CSV)."""
    columnas = [
        Columna("Código", "codigo", 6), Columna("Trabajador", "trabajador", 24), Columna("Área", "area", 12),
        Columna("Pago", "tipo_pago", 7, alinear="centro"), Columna("Remuneración", "remuneracion", 9, "moneda"),
        Columna("Días", "dias", 5, "entero"), Columna("Básico", "basico", 9, "moneda"),
        Columna("Asig. fam.", "asignacion", 8, "moneda"), Columna("H. extra", "pago_extra", 8, "moneda"),
        Columna("Otros ingresos", "ingresos", 8, "moneda"), Columna("Faltas", "faltas", 5, "entero"),
        Columna("Desc. faltas", "desc_faltas", 8, "moneda"), Columna("Min. tard.", "min_tardanza", 6, "entero"),
        Columna("Desc. tard.", "desc_tardanza", 8, "moneda"), Columna("Bruto", "bruto", 9, "moneda"),
        Columna("Pensión", "pension", 9, alinear="centro"), Columna("Aporte", "aporte_pension", 8, "moneda"),
        Columna("Otros desc.", "descuentos", 8, "moneda"), Columna("Neto", "neto", 9, "moneda"),
        Columna("EsSalud (empl.)", "essalud", 8, "moneda"),
    ]
    datos = []
    for f in filas:
        e = f.empleado
        datos.append({
            "codigo": e["codigo"], "trabajador": f"{e['apellidos']}, {e['nombres']}", "area": e.get("area") or "",
            "tipo_pago": config.TIPOS_PAGO.get(f.tipo_pago, f.tipo_pago), "remuneracion": f.remuneracion,
            "dias": f.dias_pagados, "basico": f.basico, "asignacion": f.asignacion, "pago_extra": f.pago_extra,
            "ingresos": f.total_ingresos, "faltas": f.faltas, "desc_faltas": f.desc_faltas,
            "min_tardanza": f.min_tardanza, "desc_tardanza": f.desc_tardanza, "bruto": f.bruto,
            "pension": f"{f.pension} {f.pct_pension:g} %" if f.pension else "—", "aporte_pension": f.aporte_pension,
            "descuentos": f.total_descuentos, "neto": f.neto, "essalud": f.essalud,
        })
    t = totales(filas)
    total = {"trabajador": f"{len(filas)} trabajadores", **{k: t[k] for k in t}}
    rep = Reporte("planilla", "Pre-planilla de remuneraciones", f"{titulo_periodo} (del {fecha_corta(desde)} al "
                  f"{fecha_corta(hasta)})", columnas, datos, total, horizontal=True)
    rep.notas.append("Cálculo referencial a partir del registro de asistencia. No reemplaza la planilla electrónica "
                     "(PLAME) ni incluye renta de 5.ª categoría, CTS, gratificaciones ni vacaciones.")
    return rep
