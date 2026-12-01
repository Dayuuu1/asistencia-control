"""Panel: el estado del día de un vistazo, la última semana y lo que necesita atención."""

from datetime import timedelta

import flet as ft

from nucleo import config
from nucleo.asistencia import COLORES_TIPO, PRESENTES, calcular_periodo, estado_hoy
from nucleo.utils import DIAS_CORTOS, ahora, fecha_larga, fh_desde, plural, saludo

from . import estilo
from .estilo import Marca, accion, actualizar, boton, secundario, tarjeta


class Panel:
    def __init__(self, app):
        self.app = app
        self.saludo = estilo.titulo("")
        self.fecha = secundario("", 13)
        self.kpis = {
            "activos": estilo.kpi("Personal activo", "—", ft.Icons.GROUPS_OUTLINED, Marca.primario),
            "presentes": estilo.kpi("Presentes hoy", "—", ft.Icons.HOW_TO_REG_OUTLINED, estilo.VERDE),
            "tardanzas": estilo.kpi("Tardanzas", "—", ft.Icons.TIMER_OUTLINED, estilo.AMBAR),
            "faltas": estilo.kpi("Sin marcar / faltas", "—", ft.Icons.PERSON_OFF_OUTLINED, estilo.ROJO),
            "refrigerio": estilo.kpi("En refrigerio", "—", ft.Icons.RESTAURANT_OUTLINED, estilo.CIAN),
        }
        self.grafico = ft.Container(height=230, alignment=ft.Alignment.CENTER, content=estilo.girando(22))
        self.ultimas = ft.Column(spacing=0, scroll=ft.ScrollMode.AUTO, expand=True)
        self.alertas = ft.Column(spacing=8)
        self.distribucion = ft.Column(spacing=10)
        acciones = [boton("Ver asistencia de hoy", ft.Icons.EVENT_AVAILABLE_OUTLINED, accion(app.ir, "asistencia"))]
        if app.puede("personal"):
            acciones.append(boton("Nuevo trabajador", ft.Icons.PERSON_ADD_ALT, accion(self._nuevo), "primario"))
        contenido = ft.Column([
            estilo.encabezado("", ft.Column([self.saludo, self.fecha], spacing=2), acciones),
            ft.Row(list(self.kpis.values()), spacing=14),
            ft.Row([
                tarjeta(ft.Column([
                    ft.Row([ft.Text("Asistencia de los últimos 7 días", size=15, weight=ft.FontWeight.W_700),
                            ft.Container(expand=True), estilo.punto(Marca.primario), secundario("Presentes", 12),
                            estilo.punto(estilo.ROJO), secundario("Faltas", 12)], spacing=6),
                    self.grafico], spacing=12), expand=True),
                tarjeta(ft.Column([ft.Text("Estado de hoy", size=15, weight=ft.FontWeight.W_700),
                                   self.distribucion], spacing=14), width=320),
            ], spacing=14, vertical_alignment=ft.CrossAxisAlignment.START),
            ft.Row([
                tarjeta(ft.Column([
                    ft.Row([ft.Text("Últimas marcaciones", size=15, weight=ft.FontWeight.W_700),
                            ft.Container(expand=True),
                            boton("Ver todas", on_click=accion(app.ir, "asistencia"), tipo="fantasma", alto=30)]),
                    ft.Container(self.ultimas, height=300)], spacing=8), expand=True),
                tarjeta(ft.Column([ft.Text("Requiere atención", size=15, weight=ft.FontWeight.W_700),
                                   self.alertas], spacing=12), width=420),
            ], spacing=14, vertical_alignment=ft.CrossAxisAlignment.START),
        ], spacing=18, scroll=ft.ScrollMode.AUTO, expand=True)
        self.control = ft.Container(contenido, padding=ft.Padding.symmetric(horizontal=28, vertical=24), expand=True)

    def al_mostrar(self):
        momento = ahora()
        self.saludo.value = f"{saludo(momento)}, {self.app.usuario['nombre'].split()[0]}"
        self.fecha.value = fecha_larga(momento.date()).capitalize()
        actualizar(self.saludo, self.fecha)
        self.refrescar()
        self.app.en_segundo_plano(self._semana, self._pintar_semana)

    def refrescar(self):
        db = self.app.db
        estado = estado_hoy(db)
        activos = len(db.empleados(activos=True))
        estilo.fijar_kpi(self.kpis["activos"], activos, f"{estado['programados']} con horario hoy")
        estilo.fijar_kpi(self.kpis["presentes"], estado["presentes"],
                         f"de {estado['programados']} programados" if estado["programados"] else "Nadie programado hoy")
        estilo.fijar_kpi(self.kpis["tardanzas"], estado["tardanzas"],
                         f"{sum(r.tardanza for r in estado['resultados'])} min en total")
        estilo.fijar_kpi(self.kpis["faltas"], estado["faltas"], f"{estado['por_llegar']} aún por llegar")
        estilo.fijar_kpi(self.kpis["refrigerio"], estado["en_refrigerio"], "fuera por refrigerio")
        actualizar(*self.kpis.values())
        self._pintar_distribucion(estado)
        self._pintar_ultimas()
        self._pintar_alertas()

    def _pintar_distribucion(self, estado):
        cuenta = estado["cuenta"]
        total = max(1, sum(cuenta.values()))
        filas = []
        for clave in ("puntual", "tardanza", "en_jornada", "en_refrigerio", "pendiente", "falta", "incompleto",
                      "justificado", "descanso", "feriado"):
            n = cuenta.get(clave, 0)
            if not n:
                continue
            etiqueta_, color = estilo_estado(clave)
            filas.append(ft.Column([
                ft.Row([estilo.punto(color), ft.Text(etiqueta_, size=13, expand=True),
                        ft.Text(str(n), size=13, weight=ft.FontWeight.W_700)], spacing=8),
                ft.ProgressBar(value=n / total, color=color, bgcolor=ft.Colors.SURFACE_CONTAINER, bar_height=6,
                               border_radius=3)], spacing=4))
        self.distribucion.controls = filas or [secundario("No hay personal registrado todavía.", 12.5)]
        actualizar(self.distribucion)

    def _pintar_ultimas(self):
        marcas = self.app.db.ultimas_marcaciones(12)
        filas = []
        for m in marcas:
            color = COLORES_TIPO[m["tipo"]]
            momento = fh_desde(m["fecha_hora"])
            filas.append(ft.Container(ft.Row([
                estilo.avatar(m["nombres"], m["apellidos"], tam=32),
                ft.Column([ft.Text(f"{m['apellidos']}, {m['nombres']}", size=13, weight=ft.FontWeight.W_600,
                                   max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
                           secundario(f"{m['codigo']} · {config.METODOS.get(m['metodo'], m['metodo'])}", 11.5)],
                          spacing=0, expand=True, tight=True),
                estilo.insignia(config.TIPOS_MARCA[m["tipo"]], color),
                ft.Column([ft.Text(momento.strftime("%H:%M"), size=14, weight=ft.FontWeight.W_700),
                           secundario(momento.strftime("%d/%m"), 11)], spacing=0,
                          horizontal_alignment=ft.CrossAxisAlignment.END, width=52),
            ], spacing=12), padding=ft.Padding.symmetric(vertical=8),
                border=ft.Border(bottom=ft.BorderSide(1, ft.Colors.OUTLINE_VARIANT))))
        self.ultimas.controls = filas or [estilo.estado_vacio(
            ft.Icons.FINGERPRINT, "Sin marcaciones", "Las marcas del personal aparecerán aquí al instante.", alto=260)]
        actualizar(self.ultimas)

    def _pintar_alertas(self):
        app, db = self.app, self.app.db
        alertas = []
        sin_huella = db.empleados_sin_huella()
        if sin_huella:
            alertas.append((estilo.AMBAR, ft.Icons.FINGERPRINT,
                            f"{plural(len(sin_huella), 'trabajador', 'trabajadores')} sin huella registrada",
                            "Regístralas en Personal para que puedan marcar.", "personal"))
        sin_horario = [e for e in db.empleados(activos=True) if not e["horario_id"]]
        if sin_horario:
            alertas.append((estilo.AMBAR, ft.Icons.SCHEDULE,
                            f"{plural(len(sin_horario), 'trabajador', 'trabajadores')} sin horario",
                            "Sin horario no se calculan tardanzas ni faltas.", "personal"))
        if app.servicio.estado != "listo":
            alertas.append((estilo.ROJO, ft.Icons.USB_OFF, "El lector de huellas no está conectado",
                            app.servicio.mensaje or "Revisa el cable USB y el controlador.", "ajustes"))
        if app.servicio.ilegibles:
            alertas.append((estilo.ROJO, ft.Icons.KEY_OFF_OUTLINED,
                            f"{app.servicio.ilegibles} huellas no se pudieron descifrar",
                            "Restaura el respaldo de la PC original o vuelve a registrarlas.", "ajustes"))
        ayer = app.hoy() - timedelta(days=1)
        incompletos = [r for r in calcular_periodo(db, ayer, ayer) if r.estado == "incompleto"]
        if incompletos:
            alertas.append((estilo.VIOLETA, ft.Icons.RULE,
                            f"{plural(len(incompletos), 'jornada incompleta', 'jornadas incompletas')} ayer",
                            "Falta una entrada o una salida: revisa y corrige con un motivo.", "asistencia"))
        hoy_ = app.hoy()
        activos = db.empleados(activos=True)
        vencidos = [e for e in activos if e.get("fin_contrato") and e["fin_contrato"] < str(hoy_)]
        por_vencer = [e for e in activos if e.get("fin_contrato") and
                      str(hoy_) <= e["fin_contrato"] <= str(hoy_ + timedelta(days=30))]
        if vencidos:
            alertas.append((estilo.ROJO, ft.Icons.ASSIGNMENT_LATE_OUTLINED,
                            f"{plural(len(vencidos), 'contrato vencido', 'contratos vencidos')}",
                            "Renueva el contrato o desactiva al trabajador: "
                            + ", ".join(f"{e['nombres'].split()[0]} {e['apellidos'].split()[0]}" for e in vencidos[:3]),
                            "personal"))
        if por_vencer:
            alertas.append((estilo.AMBAR, ft.Icons.EVENT_NOTE_OUTLINED,
                            f"{plural(len(por_vencer), 'contrato vence', 'contratos vencen')} en los próximos 30 días",
                            ", ".join(f"{e['nombres'].split()[0]} {e['apellidos'].split()[0]} "
                                      f"({e['fin_contrato'][8:10]}/{e['fin_contrato'][5:7]})"
                                      for e in sorted(por_vencer, key=lambda e: e["fin_contrato"])[:3]), "personal"))
        cumpleanos = [e for e in activos if e.get("fecha_nacimiento") and e["fecha_nacimiento"][5:10] ==
                      hoy_.strftime("%m-%d")]
        if cumpleanos:
            alertas.append((Marca.acento_claro, ft.Icons.CAKE_OUTLINED, "¡Hoy hay cumpleaños!",
                            ", ".join(f"{e['nombres']} {e['apellidos'].split()[0]}" for e in cumpleanos), "personal"))
        ultimo = db.ajuste("respaldo_externo_ultimo")
        if not db.ajuste("respaldo_carpeta"):
            alertas.append((estilo.AZUL, ft.Icons.BACKUP_OUTLINED, "Configura un respaldo externo",
                            "Una copia diaria cifrada en USB o disco externo protege tus datos.", "ajustes"))
        elif ultimo and fh_desde(ultimo) < ahora() - timedelta(days=3):
            alertas.append((estilo.AMBAR, ft.Icons.BACKUP_OUTLINED, "El respaldo externo tiene más de 3 días",
                            "¿Está conectada la unidad de respaldo?", "ajustes"))
        filas = []
        for color, icono, titulo_, detalle, destino in alertas:
            permitido = app.puede(destino)
            filas.append(ft.Container(ft.Row([
                estilo.icono_caja(icono, color, 34),
                ft.Column([ft.Text(titulo_, size=13, weight=ft.FontWeight.W_600), secundario(detalle, 12)],
                          spacing=1, expand=True),
                ft.Icon(ft.Icons.CHEVRON_RIGHT, color=ft.Colors.ON_SURFACE_VARIANT, size=18) if permitido else
                ft.Container()], spacing=12), padding=10, border_radius=10,
                bgcolor=ft.Colors.SURFACE_CONTAINER_LOW, on_click=accion(app.ir, destino) if permitido else None))
        if not filas:
            filas = [ft.Container(ft.Row([estilo.icono_caja(ft.Icons.VERIFIED_OUTLINED, estilo.VERDE, 34),
                                          ft.Text("Todo en orden", size=13.5, weight=ft.FontWeight.W_600)],
                                         spacing=12), padding=10)]
        self.alertas.controls = filas
        actualizar(self.alertas)

    # ── Semana ──

    def _semana(self):
        hoy_ = self.app.hoy()
        desde = hoy_ - timedelta(days=6)
        resultados = calcular_periodo(self.app.db, desde, hoy_)
        dias = []
        for i in range(7):
            dia = desde + timedelta(days=i)
            del_dia = [r for r in resultados if r.fecha == dia]
            programados = sum(1 for r in del_dia if r.programado is not None and r.estado not in ("feriado",
                                                                                                    "justificado"))
            presentes = sum(1 for r in del_dia if r.estado in PRESENTES or r.entrada)
            faltas = sum(1 for r in del_dia if r.estado == "falta")
            dias.append((dia, programados, presentes, faltas))
        return dias

    def _pintar_semana(self, dias):
        maximo = max([max(p, pr + f) for _, p, pr, f in dias] + [1])
        alto = 170
        barras = []
        for dia, programados, presentes, faltas in dias:
            def barra(valor, color):
                return ft.Container(width=18, height=max(3, alto * valor / maximo) if valor else 3,
                                    bgcolor=color if valor else ft.Colors.SURFACE_CONTAINER, border_radius=5,
                                    tooltip=str(valor))
            porcentaje = f"{round(100 * presentes / programados)} %" if programados else "—"
            barras.append(ft.Column([
                secundario(porcentaje, 11),
                ft.Row([barra(presentes, Marca.primario), barra(faltas, estilo.ROJO)], spacing=4,
                       vertical_alignment=ft.CrossAxisAlignment.END, height=alto),
                ft.Text(DIAS_CORTOS[dia.weekday()], size=12, weight=ft.FontWeight.W_600 if dia == self.app.hoy()
                        else None),
                secundario(dia.strftime("%d/%m"), 10.5),
            ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=4, expand=True))
        self.grafico.content = ft.Row(barras, spacing=6, vertical_alignment=ft.CrossAxisAlignment.END)
        actualizar(self.grafico)

    def _nuevo(self):
        self.app.ir("personal")
        vista = self.app.secciones.get("personal")
        if vista:
            vista.editar(None)


def estilo_estado(clave):
    from nucleo.asistencia import ESTADOS
    return ESTADOS[clave]
