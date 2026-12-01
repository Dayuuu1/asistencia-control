"""Crea una carpeta de datos de demostración: lector simulado, personal con sueldos y contratos, horarios,
turnos rotativos, cinco semanas de marcas, una justificación y bonos/adelantos.

    .venv\\Scripts\\python.exe scripts\\datos_demo.py C:\\ruta\\demo
    $env:HUELLACONTROL_DATOS = "C:\\ruta\\demo"; .venv\\Scripts\\flet.exe run src\\main.py

Usuario: admin · Contraseña: Demo2026. Nunca usa la carpeta real del programa.
"""

import os
import random
import sys
from datetime import date, datetime, timedelta

if len(sys.argv) < 2:
    sys.exit(__doc__)
os.environ["HUELLACONTROL_DATOS"] = os.path.abspath(sys.argv[1])
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from nucleo import feriados  # noqa: E402
from nucleo.asistencia import PLANTILLAS, Programacion, Registrador, programado  # noqa: E402
from nucleo.basedatos import BaseDatos  # noqa: E402
from nucleo.lectores.simulado import LectorSimulado  # noqa: E402
from nucleo.seguridad import Boveda  # noqa: E402

# nombres, apellidos, área, cargo, (tipo de pago, monto), asignación familiar, pensión, contrato
PERSONAL = [
    ("Ana María", "Quispe Huamán", "Administración", "Asistente administrativa", ("mensual", 1800), 1, "AFP",
     "indeterminado"),
    ("Luis Alberto", "Ramos Soto", "Producción", "Operario", ("mensual", 1350), 1, "ONP", "plazo_fijo"),
    ("Rosa Elena", "Mamani Condori", "Producción", "Supervisora de planta", ("mensual", 2600), 0, "AFP",
     "indeterminado"),
    ("Jorge Luis", "Chávez Flores", "Logística", "Almacenero", ("mensual", 1500), 1, "ONP", "plazo_fijo"),
    ("Carmen Rosa", "Torres Vela", "Contabilidad", "Contadora", ("mensual", 3800), 0, "AFP", "indeterminado"),
    ("Miguel Ángel", "Huanca Ccori", "Producción", "Operario", ("diario", 48), 0, "ONP", "plazo_fijo"),
    ("Patricia", "Salazar Ríos", "Recursos Humanos", "Analista de RR. HH.", ("mensual", 3200), 1, "AFP",
     "indeterminado"),
    ("José Carlos", "Paredes Lima", "Logística", "Chofer", ("mensual", 1700), 1, "ONP", "plazo_fijo"),
    ("Lucía", "Fernández Arce", "Administración", "Recepcionista", ("mensual", 1300), 0, "AFP", "parcial"),
    ("Diego", "Vargas Pinedo", "Seguridad", "Vigilante", ("mensual", 1600), 1, "ONP", "plazo_fijo"),
    ("Karina", "Ruiz Medina", "Ventas", "Ejecutiva de ventas", ("mensual", 2900), 0, "AFP", "indeterminado"),
    ("Óscar", "Mendoza Tapia", "Ventas", "Vendedor", ("hora", 12), 0, "", "parcial"),
]


def main():
    destino = os.environ["HUELLACONTROL_DATOS"]
    if os.path.exists(os.path.join(destino, "asistencia.db")):
        sys.exit(f"Ya hay datos en {destino}: elige una carpeta vacía.")
    random.seed(7)
    db = BaseDatos(Boveda())
    db.guardar_ajustes(empresa_nombre="Agroindustrias Tambopata S.A.C.", empresa_ruc="20601234567",
                       empresa_direccion="Av. Madre de Dios 245, Puerto Maldonado", empresa_lema="Sede central",
                       color_primario="#0F766E", lector_driver="simulado", configurado=True)
    db.crear_usuario("admin", "Rosa Mamani", "admin", "Demo2026")
    db.crear_usuario("rrhh", "Patricia Salazar", "rrhh", "Demo2026")
    general = db.guardar_horario("Horario general", 10, {d: {"entrada": "08:00", "salida": "17:00",
                                                             "ref_inicio": "13:00", "ref_fin": "14:00"}
                                                         for d in range(5)}, color="#2563EB")
    planta = db.guardar_horario("Planta (L-S)", 5, {**{d: {"entrada": "07:00", "salida": "15:30",
                                                          "ref_inicio": "12:00", "ref_fin": "12:30"}
                                                       for d in range(5)},
                                                    5: {"entrada": "07:00", "salida": "12:00"}}, color="#16A34A")
    noche = db.guardar_horario("Vigilancia nocturna", 5, {d: {"entrada": "22:00", "salida": "06:00"}
                                                          for d in range(6)}, color="#4F46E5")
    nombre, color, tolerancia, dias = PLANTILLAS["manana"]
    manana = db.guardar_horario(nombre, tolerancia, dias, color=color)
    nombre, color, tolerancia, dias = PLANTILLAS["tarde"]
    tarde = db.guardar_horario(nombre, tolerancia, dias, color=color)
    hoy = datetime.now().date()
    for anio in (hoy.year, hoy.year + 1):
        for fecha, nombre_feriado in feriados.peru(anio):
            db.guardar_feriado(fecha, nombre_feriado)

    ids = []
    for i, (nombres, apellidos, area, cargo, pago, asignacion, pension, contrato) in enumerate(PERSONAL, 1):
        horario = noche if area == "Seguridad" else planta if area == "Producción" else general
        nacimiento = hoy.replace(year=1992) if i == 1 else date(1975 + i * 2, (i % 12) + 1, (i * 3) % 27 + 1)
        if i == 2:
            fin = hoy + timedelta(days=12)        # contrato por vencer
        elif i == 8:
            fin = hoy + timedelta(days=25)        # contrato por vencer
        elif i == 10:
            fin = hoy - timedelta(days=3)         # contrato vencido
        else:
            fin = date(hoy.year + 1, 6, 30) if contrato == "plazo_fijo" else None
        eid = db.guardar_empleado({
            "codigo": f"{i:04d}", "tipo_doc": "DNI", "num_doc": f"{40000000 + i * 1371:08d}", "nombres": nombres,
            "apellidos": apellidos, "area_id": db.area_id(area), "cargo": cargo, "horario_id": horario,
            "fecha_ingreso": str(hoy - timedelta(days=400 + i * 30)), "fecha_nacimiento": str(nacimiento),
            "tipo_contrato": contrato, "fin_contrato": str(fin) if fin else None, "tipo_pago": pago[0],
            "remuneracion": pago[1], "asignacion_familiar": asignacion, "pension": pension,
            "telefono": f"9{i:02d}{i * 7:03d}{i * 13:03d}"[:9]})
        ids.append((eid, horario))
        if i != 12:  # uno queda sin huella para ver la alerta
            db.guardar_huella(eid, 6, "simulado", LectorSimulado.nueva_plantilla())
    db.fijar_pin(ids[1][0], "2580")

    # Producción rota cada semana entre el turno mañana y el turno tarde (5 semanas atrás y 4 por delante).
    produccion = [eid for eid, hid in ids if hid == planta]
    inicio = hoy - timedelta(days=hoy.weekday() + 35)
    for semana in range(9):
        lunes = inicio + timedelta(days=7 * semana)
        db.asignar_horario(produccion, manana if semana % 2 == 0 else tarde, lunes, lunes + timedelta(days=6),
                           "Rotación semanal", "admin")

    programa = Programacion(db, hoy - timedelta(days=40), hoy)
    empleados = {e["id"]: e for e in db.empleados()}
    registrador = Registrador(db)
    ahora = datetime.now()
    for dias_atras in range(35, -1, -1):
        dia = hoy - timedelta(days=dias_atras)
        if db.feriados(dia, dia):
            continue
        for eid, _ in ids:
            p = programado(programa.horario(empleados[eid], dia), dia)
            if not p or random.random() < 0.05:
                continue
            entrada = p.inicio(dia) + timedelta(minutes=random.choice([-12, -8, -5, -3, -1, 0, 2, 4, 6, 9, 14, 22]))
            marcas = [("entrada", entrada)]
            ref = p.refrigerio(dia)
            if ref:
                salida_ref = ref[0] + timedelta(minutes=random.randint(-3, 8))
                duracion = (ref[1] - ref[0]).seconds // 60
                marcas += [("salida_refrigerio", salida_ref),
                           ("retorno_refrigerio", salida_ref + timedelta(minutes=duracion + random.choice(
                               [-5, -2, 0, 2, 10])))]
            marcas.append(("salida", p.fin(dia) + timedelta(minutes=random.choice([0, 2, 5, 8, 15, 35, 60]))))
            for tipo, momento in marcas:
                momento = momento.replace(second=random.randint(0, 59))
                if momento > ahora:
                    break
                registrador.marcar(eid, "huella", random.randint(60, 95), tipo=tipo, momento=momento, jornada=dia)

    db.guardar_justificacion(ids[4][0], hoy - timedelta(days=3), hoy + timedelta(days=4), "vacaciones",
                             "Vacaciones programadas", "admin")
    db.guardar_movimiento(ids[10][0], hoy - timedelta(days=2), "ingreso", "Comisión", 450, "Ventas del mes", "admin")
    db.guardar_movimiento(ids[2][0], hoy - timedelta(days=5), "ingreso", "Bonificación", 200, "Meta de producción",
                          "admin")
    db.guardar_movimiento(ids[3][0], hoy - timedelta(days=6), "descuento", "Adelanto de remuneración", 300, "",
                          "admin")
    db.evento("admin", "configuracion.inicial", "Datos de demostración")
    db.cerrar()
    print(f"Datos de demostración creados en {destino}\nUsuario: admin · Contraseña: Demo2026")


if __name__ == "__main__":
    main()
