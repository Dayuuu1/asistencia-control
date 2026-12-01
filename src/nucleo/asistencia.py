"""Reglas de asistencia: horario del día, tipo de cada marcación y cálculo de la jornada.

Tipos de marcación: entrada → salida a refrigerio → retorno de refrigerio → salida. El tipo se elige solo
según lo que ya marcó la persona y la hora (el modo marcación también deja elegirlo a mano):

- Sin marcas: «entrada», salvo que ya pasó la mitad de la tarde (olvidó marcar al llegar): «salida».
- Tras la entrada: «salida a refrigerio» si el horario tiene refrigerio y aún no pasó la mitad de la tarde;
  si no, «salida».
- Tras salir a refrigerio: «retorno»; tras el retorno: «salida»; tras la salida: otra «entrada» (reingreso).

Cálculo de la jornada (todo en minutos completos):
- Trabajado = suma de los tramos dentro (entrada/retorno → salida a refrigerio/salida). Si el refrigerio no
  se marcó y el horario lo tiene, se descuenta el programado (ajuste «descontar_refrigerio»).
- Tardanza: si la entrada pasa la tolerancia, desde la hora programada (o desde el fin de la tolerancia).
- Salida anticipada, exceso de refrigerio y sobretiempo (desde el mínimo configurado).
- Turnos que pasan la medianoche: la marcación pertenece a la jornada del día en que empezó el turno.
"""

from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta

from . import config
from .utils import (ahora, combinar, duracion, fecha_desde, fh_desde, hora_desde, hora_texto, hoy, minutos_entre,
                    rango_fechas)

SECUENCIA = ["entrada", "salida_refrigerio", "retorno_refrigerio", "salida"]

# estado: (etiqueta, color)
ESTADOS = {
    "puntual": ("Puntual", "#16A34A"),
    "tardanza": ("Tardanza", "#D97706"),
    "falta": ("Falta", "#DC2626"),
    "incompleto": ("Incompleto", "#9333EA"),
    "en_jornada": ("En jornada", "#2563EB"),
    "en_refrigerio": ("En refrigerio", "#0891B2"),
    "pendiente": ("Por llegar", "#64748B"),
    "justificado": ("Justificado", "#0D9488"),
    "feriado": ("Feriado", "#64748B"),
    "descanso": ("Descanso", "#94A3B8"),
    "sin_horario": ("Sin horario", "#94A3B8"),
}
COLORES_TIPO = {"entrada": "#16A34A", "salida_refrigerio": "#D97706", "retorno_refrigerio": "#0891B2",
                "salida": "#DC2626"}
PRESENTES = {"puntual", "tardanza", "en_jornada", "en_refrigerio", "incompleto"}


@dataclass
class DiaProgramado:
    entrada: time
    salida: time
    ref_inicio: time | None = None
    ref_fin: time | None = None
    tolerancia: int = 0

    @property
    def cruza_medianoche(self):
        return self.salida <= self.entrada

    def inicio(self, fecha: date) -> datetime:
        return combinar(fecha, self.entrada)

    def fin(self, fecha: date) -> datetime:
        return combinar(fecha, self.salida, 1 if self.cruza_medianoche else 0)

    def refrigerio(self, fecha: date):
        """(inicio, fin) del refrigerio programado, o None."""
        if not self.ref_inicio or not self.ref_fin:
            return None
        desplazar = lambda h: 1 if self.cruza_medianoche and h < self.entrada else 0  # noqa: E731
        ini = combinar(fecha, self.ref_inicio, desplazar(self.ref_inicio))
        fin = combinar(fecha, self.ref_fin, desplazar(self.ref_fin))
        if fin <= ini:
            fin += timedelta(days=1)
        return ini, fin

    def minutos_refrigerio(self):
        ref = self.refrigerio(date(2000, 1, 3))
        return minutos_entre(*ref) if ref else 0

    def minutos_jornada(self):
        dia = date(2000, 1, 3)
        return max(0, minutos_entre(self.inicio(dia), self.fin(dia)) - self.minutos_refrigerio())

    def texto(self, con_refrigerio=True):
        base = f"{hora_texto(self.entrada)}–{hora_texto(self.salida)}"
        if self.cruza_medianoche:
            base += " (+1)"
        if con_refrigerio and self.ref_inicio and self.ref_fin:
            base += f" · ref. {hora_texto(self.ref_inicio)}–{hora_texto(self.ref_fin)}"
        return base


def programado(horario: dict | None, fecha: date) -> DiaProgramado | None:
    """Horario de ese día (None si es día de descanso o la persona no tiene horario)."""
    if not horario:
        return None
    dia = (horario.get("dias") or {}).get(fecha.weekday())
    if not dia:
        return None
    return DiaProgramado(hora_desde(dia["entrada"]), hora_desde(dia["salida"]), hora_desde(dia.get("ref_inicio")),
                         hora_desde(dia.get("ref_fin")), int(horario.get("tolerancia") or 0))


def _dias(semana, entrada, salida, ref=None):
    dia = {"entrada": entrada, "salida": salida}
    if ref:
        dia.update(ref_inicio=ref[0], ref_fin=ref[1])
    return {d: dict(dia) for d in semana}


LUN_VIE, LUN_SAB = range(5), range(6)
# (nombre, color, tolerancia, días): punto de partida para crear horarios; se pueden editar.
PLANTILLAS = {
    "administrativo": ("Administrativo", "#2563EB", 10, _dias(LUN_VIE, "08:00", "17:00", ("13:00", "14:00"))),
    "manana": ("Turno mañana", "#D97706", 5, _dias(LUN_SAB, "07:00", "15:00", ("11:00", "11:45"))),
    "tarde": ("Turno tarde", "#7C3AED", 5, _dias(LUN_SAB, "15:00", "23:00", ("19:00", "19:45"))),
    "noche": ("Turno noche", "#4F46E5", 5, _dias(LUN_SAB, "23:00", "07:00", ("03:00", "03:45"))),
    "medio_tiempo": ("Medio tiempo", "#0891B2", 10, _dias(LUN_VIE, "08:00", "12:00")),
}


def validar_dia(entrada, salida, ref_inicio=None, ref_fin=None):
    """Revisa un día del horario. Devuelve el texto del problema o None."""
    try:
        e, s = hora_desde(entrada), hora_desde(salida)
        ri, rf = hora_desde(ref_inicio), hora_desde(ref_fin)
    except ValueError as error:
        return str(error)
    if not e or not s:
        return "Indica la hora de entrada y de salida"
    if e == s:
        return "La entrada y la salida no pueden ser a la misma hora"
    if bool(ri) != bool(rf):
        return "Indica el inicio y el fin del refrigerio"
    if ri:
        dia = DiaProgramado(e, s, ri, rf)
        ini, fin = dia.refrigerio(date(2000, 1, 3))
        if not (dia.inicio(date(2000, 1, 3)) < ini < fin < dia.fin(date(2000, 1, 3))):
            return "El refrigerio debe quedar dentro de la jornada"
    return None


class Programacion:
    """Qué horario rige para cada trabajador cada día: la asignación por período más específica (turnos,
    rotaciones, historial al cambiar de horario) o, si no hay ninguna, su horario de base."""

    def __init__(self, db, desde, hasta, horarios=None):
        self.horarios = horarios or {h["id"]: h for h in db.horarios()}
        self._asignaciones = {}
        for a in db.asignaciones(desde, hasta):  # vienen ordenadas: inicio más reciente primero
            self._asignaciones.setdefault(a["empleado_id"], []).append(a)

    def horario(self, empleado, fecha):
        clave = str(fecha)
        for a in self._asignaciones.get(empleado["id"], []):
            if a["desde"] <= clave and (a["hasta"] is None or a["hasta"] >= clave):
                return self.horarios.get(a["horario_id"])
        return self.horarios.get(empleado.get("horario_id"))


# ── Marcar ──

def jornada_para(db, empleado_id, horario_de, momento: datetime) -> date:
    """Día laboral al que pertenece una marca (un turno nocturno termina al día siguiente).

    `horario_de(fecha)` devuelve el horario que rige ese día."""
    ayer = momento.date() - timedelta(days=1)
    prog_ayer = programado(horario_de(ayer), ayer)
    if prog_ayer and prog_ayer.cruza_medianoche and momento <= prog_ayer.fin(ayer) + timedelta(hours=6):
        marcas = db.marcaciones_jornada(empleado_id, ayer)
        if marcas and marcas[-1]["tipo"] != "salida":
            return ayer
    return momento.date()


def siguiente_tipo(marcas, prog: DiaProgramado | None, jornada: date, momento: datetime) -> str:
    ultimo = marcas[-1]["tipo"] if marcas else None
    if prog is None:
        return "salida" if ultimo in ("entrada", "retorno_refrigerio") else "entrada"
    inicio, fin = prog.inicio(jornada), prog.fin(jornada)
    ref = prog.refrigerio(jornada)
    referencia = max(ref[1], inicio) if ref else inicio
    umbral = fin - (fin - referencia) / 2   # mitad de la tarde
    if ultimo is None:
        return "salida" if momento >= umbral else "entrada"
    if ultimo == "entrada":
        return "salida_refrigerio" if ref and momento < umbral else "salida"
    if ultimo == "salida_refrigerio":
        return "retorno_refrigerio"
    if ultimo == "retorno_refrigerio":
        return "salida"
    return "entrada"


@dataclass
class ResultadoMarca:
    ok: bool
    mensaje: str = ""
    empleado: dict | None = None
    marcacion: dict | None = None
    tipo: str = ""
    momento: datetime | None = None
    tardanza: int = 0
    repetida: bool = False
    programado: DiaProgramado | None = None


class Registrador:
    """Registra marcaciones aplicando el anti-rebote y el tipo automático."""

    def __init__(self, db):
        self.db = db

    def marcar(self, empleado_id, metodo="huella", puntuacion=None, tipo=None, momento=None, usuario=None,
               motivo=None, jornada=None) -> ResultadoMarca:
        empleado = self.db.empleado(empleado_id)
        if not empleado:
            return ResultadoMarca(False, "Trabajador no encontrado")
        if not empleado["activo"]:
            return ResultadoMarca(False, "El trabajador está desactivado", empleado)
        momento = momento or ahora()
        referencia = jornada or momento.date()
        dias = Programacion(self.db, min(momento.date() - timedelta(days=1), referencia),
                            max(momento.date(), referencia))
        horario_de = lambda fecha: dias.horario(empleado, fecha)  # noqa: E731
        manual = metodo == "manual"
        if not manual:
            ultima = self.db.ultima_marcacion(empleado_id)
            rebote = int(self.db.ajuste("anti_rebote_min") or 0)
            if ultima and rebote and timedelta(0) <= momento - fh_desde(ultima["fecha_hora"]) < timedelta(minutes=rebote):
                hora = fh_desde(ultima["fecha_hora"])
                return ResultadoMarca(False, f"Ya registraste tu {config.TIPOS_MARCA[ultima['tipo']].lower()} "
                                             f"a las {hora:%H:%M}", empleado, ultima, ultima["tipo"], hora,
                                      repetida=True)
        jornada = jornada or jornada_para(self.db, empleado_id, horario_de, momento)
        feriado = bool(self.db.feriados(jornada, jornada))
        prog = None if feriado else programado(horario_de(jornada), jornada)
        if tipo is None:
            tipo = siguiente_tipo(self.db.marcaciones_jornada(empleado_id, jornada), prog, jornada, momento)
        marca = self.db.registrar_marcacion(empleado_id, momento, jornada, tipo, metodo, puntuacion,
                                            usuario=usuario, motivo=motivo)
        tardanza = 0
        if tipo == "entrada" and prog:
            anteriores = [m for m in self.db.marcaciones_jornada(empleado_id, jornada)
                          if m["tipo"] == "entrada" and m["id"] != marca["id"]]
            if not anteriores:
                tardanza = minutos_tardanza(prog, jornada, momento, self.db.ajuste("tardanza_desde"))
        return ResultadoMarca(True, config.TIPOS_MARCA[tipo], empleado, marca, tipo, momento, tardanza,
                              programado=prog)


def minutos_tardanza(prog: DiaProgramado, jornada: date, entrada: datetime, desde="entrada"):
    inicio = prog.inicio(jornada)
    pasado = minutos_entre(inicio, entrada)
    if pasado <= prog.tolerancia:
        return 0
    return pasado - prog.tolerancia if desde == "tolerancia" else pasado


# ── Cálculo de la jornada ──

@dataclass
class ResultadoDia:
    empleado: dict
    fecha: date
    programado: DiaProgramado | None
    marcas: list = field(default_factory=list)
    entrada: datetime | None = None
    salida_ref: datetime | None = None
    retorno_ref: datetime | None = None
    salida: datetime | None = None
    trabajado: int = 0
    tardanza: int = 0
    exceso_ref: int = 0
    salida_anticipada: int = 0
    extra: int = 0
    estado: str = "falta"
    detalle: str = ""
    observaciones: list = field(default_factory=list)
    manuales: int = 0
    horario_nombre: str = ""
    horario_color: str = ""
    justificacion: dict | None = None

    @property
    def etiqueta(self):
        return ESTADOS[self.estado][0]

    @property
    def color(self):
        return ESTADOS[self.estado][1]

    @property
    def laborable(self):
        return self.programado is not None and self.estado not in ("feriado",)


def calcular_dia(empleado, fecha, prog, marcas, justificacion=None, feriado=None, ajustes=None, momento=None,
                 sin_horario=None):
    ajustes = ajustes or config.AJUSTES_DEFECTO
    if sin_horario is None:
        sin_horario = not empleado.get("horario_id")
    momento = momento or ahora()
    if feriado:
        prog_original, prog = prog, None
    else:
        prog_original = prog
    r = ResultadoDia(empleado=empleado, fecha=fecha, programado=prog_original)
    marcas = sorted(marcas, key=lambda m: (m["fecha_hora"], m["id"]))
    r.marcas = marcas
    r.manuales = sum(1 for m in marcas if m["metodo"] == "manual")
    tiempos = [(m["tipo"], fh_desde(m["fecha_hora"])) for m in marcas]
    for tipo, t in tiempos:
        if tipo == "entrada" and r.entrada is None:
            r.entrada = t
        elif tipo == "salida_refrigerio" and r.salida_ref is None:
            r.salida_ref = t
        elif tipo == "retorno_refrigerio" and r.salida_ref and r.retorno_ref is None and t >= r.salida_ref:
            r.retorno_ref = t
        elif tipo == "salida":
            r.salida = t

    if not marcas:
        # Un descanso o un feriado lo siguen siendo aunque caigan dentro de unas vacaciones o una licencia:
        # la justificación solo cubre los días que se debían trabajar.
        if sin_horario:
            r.estado = "sin_horario"
        elif feriado:
            r.estado, r.detalle = "feriado", feriado
        elif prog is None:
            r.estado = "descanso"
        elif justificacion:
            r.estado, r.detalle = "justificado", config.JUSTIFICACIONES.get(justificacion["tipo"], "Justificado")
        elif momento < prog.inicio(fecha) + timedelta(minutes=prog.tolerancia):
            r.estado = "pendiente"
        else:
            r.estado = "falta"
            if momento < prog.fin(fecha):
                r.observaciones.append("Aún no registra su entrada")
        return r

    # Tramos trabajados.
    abierto, total = None, 0
    for tipo, t in tiempos:
        if tipo in ("entrada", "retorno_refrigerio"):
            if abierto is None:
                abierto = t
        elif abierto is not None:
            total += minutos_entre(abierto, t)
            abierto = None
    ref_prog = prog.refrigerio(fecha) if prog else None
    if ref_prog and ajustes.get("descontar_refrigerio", True) and not (r.salida_ref and r.retorno_ref) \
            and r.entrada and r.salida:
        solape = minutos_entre(max(r.entrada, ref_prog[0]), min(r.salida, ref_prog[1]))
        total -= max(0, solape)
    r.trabajado = max(0, total)

    minimo_extra = int(ajustes.get("minimo_horas_extra") or 0)
    if prog:
        if r.entrada:
            r.tardanza = minutos_tardanza(prog, fecha, r.entrada, ajustes.get("tardanza_desde", "entrada"))
        if r.salida:
            fin = prog.fin(fecha)
            r.salida_anticipada = max(0, minutos_entre(r.salida, fin))
            extra = max(0, minutos_entre(fin, r.salida))
            r.extra = extra if extra >= minimo_extra else 0
        if r.salida_ref and r.retorno_ref and ref_prog:
            r.exceso_ref = max(0, minutos_entre(r.salida_ref, r.retorno_ref) - prog.minutos_refrigerio())
    elif r.trabajado >= minimo_extra:
        r.extra = r.trabajado

    ultimo = tiempos[-1][0]
    abierta = ultimo in ("entrada", "retorno_refrigerio", "salida_refrigerio")
    limite = (prog.fin(fecha) + timedelta(hours=2)) if prog else (tiempos[0][1] + timedelta(hours=16))
    if abierta and momento < limite:
        r.estado = "en_refrigerio" if ultimo == "salida_refrigerio" else "en_jornada"
    elif not r.entrada or not r.salida:
        r.estado = "incompleto"
        r.observaciones.append("Falta marcar la entrada" if not r.entrada else "Falta marcar la salida")
    elif feriado:
        r.estado, r.detalle = "feriado", feriado
        r.observaciones.append("Laboró en feriado")
    elif prog is None:
        r.estado = "descanso"
        r.observaciones.append("Laboró en día de descanso")
    else:
        r.estado = "tardanza" if r.tardanza else "puntual"
    if r.salida_anticipada and r.estado in ("puntual", "tardanza"):
        r.observaciones.append(f"Salida anticipada: {duracion(r.salida_anticipada)}")
    if r.exceso_ref:
        r.observaciones.append(f"Exceso de refrigerio: {duracion(r.exceso_ref)}")
    if justificacion:
        r.observaciones.append(f"Justificación: {config.JUSTIFICACIONES.get(justificacion['tipo'], '')}")
    if r.manuales:
        r.observaciones.append(f"{r.manuales} marcación(es) manual(es)")
    return r


def calcular_periodo(db, desde: date, hasta: date, empleados=None, momento=None):
    """Resultado de cada trabajador en cada día del rango (no incluye días futuros ni previos al ingreso)."""
    momento = momento or ahora()
    hasta = min(hasta, momento.date())
    if hasta < desde:
        return []
    ajustes = db.ajustes()
    dias = Programacion(db, desde, hasta)
    marcas = {}
    for m in db.marcaciones(desde, hasta, incluir_anuladas=False):
        marcas.setdefault((m["empleado_id"], m["jornada"]), []).append(m)
    if empleados is None:
        con_marcas = {k[0] for k in marcas}
        empleados = [e for e in db.empleados() if e["activo"] or e["id"] in con_marcas]
    justificaciones = {}
    for j in db.justificaciones(desde, hasta):
        justificaciones.setdefault(j["empleado_id"], []).append(j)
    feriados = {f["fecha"]: f["nombre"] for f in db.feriados(desde, hasta)}
    resultados = []
    for e in empleados:
        ingreso = fecha_desde(e.get("fecha_ingreso")) if e.get("fecha_ingreso") else None
        for dia in rango_fechas(desde, hasta):
            if ingreso and dia < ingreso:
                continue
            clave = str(dia)
            horario = dias.horario(e, dia)
            just = next((j for j in justificaciones.get(e["id"], []) if j["desde"] <= clave <= j["hasta"]), None)
            r = calcular_dia(e, dia, programado(horario, dia), marcas.get((e["id"], clave), []), just,
                             feriados.get(clave), ajustes, momento, sin_horario=horario is None)
            if horario:
                r.horario_nombre, r.horario_color = horario["nombre"], horario.get("color") or ""
            r.justificacion = just
            resultados.append(r)
    return resultados


@dataclass
class Resumen:
    empleado: dict
    dias: int = 0              # días con horario (laborables)
    asistencias: int = 0
    puntuales: int = 0
    tardanzas: int = 0
    minutos_tardanza: int = 0
    faltas: int = 0
    justificados: int = 0
    incompletos: int = 0
    trabajado: int = 0
    extra: int = 0
    salida_anticipada: int = 0
    exceso_ref: int = 0
    feriados: int = 0

    @property
    def porcentaje_asistencia(self):
        base = self.dias - self.justificados
        return min(100.0, round(100 * self.asistencias / base, 1)) if base > 0 else 0.0


def resumir(resultados):
    """Totales por trabajador (en el orden en que aparecen)."""
    resumenes = {}
    for r in resultados:
        s = resumenes.setdefault(r.empleado["id"], Resumen(r.empleado))
        if r.programado is not None and r.estado not in ("feriado",):
            s.dias += 1
        if r.estado in PRESENTES or (r.marcas and r.entrada):
            s.asistencias += 1
        s.puntuales += r.estado == "puntual"
        if r.tardanza:
            s.tardanzas += 1
            s.minutos_tardanza += r.tardanza
        s.faltas += r.estado == "falta"
        s.justificados += r.estado == "justificado"
        s.incompletos += r.estado == "incompleto"
        s.feriados += r.estado == "feriado"
        s.trabajado += r.trabajado
        s.extra += r.extra
        s.salida_anticipada += r.salida_anticipada
        s.exceso_ref += r.exceso_ref
    return list(resumenes.values())


def estado_hoy(db, momento=None):
    """Indicadores del día para el panel y el modo marcación."""
    momento = momento or ahora()
    resultados = calcular_periodo(db, momento.date(), momento.date(), momento=momento)
    cuenta = {k: 0 for k in ESTADOS}
    for r in resultados:
        cuenta[r.estado] += 1
    programados = sum(1 for r in resultados if r.programado is not None and r.estado != "feriado")
    presentes = sum(1 for r in resultados if r.estado in PRESENTES or r.entrada)
    return {"resultados": resultados, "cuenta": cuenta, "programados": programados, "presentes": presentes,
            "tardanzas": sum(1 for r in resultados if r.tardanza), "faltas": cuenta["falta"],
            "en_refrigerio": cuenta["en_refrigerio"], "por_llegar": cuenta["pendiente"],
            "activos": len([r for r in resultados if r.empleado["activo"]])}


def hoy_texto():
    return str(hoy())
