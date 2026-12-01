"""Constantes del producto, rutas de datos y ajustes por defecto."""

import os
import platform

APP_NOMBRE = "HuellaControl"
APP_DESCRIPCION = "Control de asistencia biométrico"
APP_VERSION = "1.1.0"
EDITOR = "Dev_Dayuuu"

# ── Rutas ──
# Los datos van en %LOCALAPPDATA% (no se sincronizan entre equipos: para llevarlos a otra PC se exporta un
# respaldo cifrado). HUELLACONTROL_DATOS permite otra carpeta (pruebas, demostraciones o una unidad aparte).
_BASE_LOCAL = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), ".local", "share")
DATOS_DIR = os.environ.get("HUELLACONTROL_DATOS") or os.path.join(_BASE_LOCAL, APP_NOMBRE)
BASE_DATOS = os.path.join(DATOS_DIR, "asistencia.db")
CLAVE_PATH = os.path.join(DATOS_DIR, "clave.dat")
RESPALDOS_DIR = os.path.join(DATOS_DIR, "respaldos")
REGISTRO_PATH = os.path.join(DATOS_DIR, "eventos.log")
DOCUMENTOS_DIR = os.path.join(os.path.expanduser("~"), "Documents", APP_NOMBRE)

EXTENSION_RESPALDO = ".hcbak"
TERMINAL = (platform.node() or "PC")[:40]

# ── Marcaciones ──
TIPOS_MARCA = {
    "entrada": "Entrada",
    "salida_refrigerio": "Salida a refrigerio",
    "retorno_refrigerio": "Retorno de refrigerio",
    "salida": "Salida",
}
TIPOS_MARCA_CORTO = {"entrada": "Entrada", "salida_refrigerio": "Sal. ref.", "retorno_refrigerio": "Ret. ref.",
                     "salida": "Salida"}
METODOS = {"huella": "Huella", "pin": "DNI y PIN", "manual": "Manual"}

TIPOS_DOCUMENTO = {"DNI": "DNI", "CE": "Carné de extranjería", "PAS": "Pasaporte", "OTRO": "Otro"}

DEDOS = [
    "Meñique izquierdo", "Anular izquierdo", "Medio izquierdo", "Índice izquierdo", "Pulgar izquierdo",
    "Pulgar derecho", "Índice derecho", "Medio derecho", "Anular derecho", "Meñique derecho",
]

JUSTIFICACIONES = {
    "vacaciones": "Vacaciones",
    "descanso_medico": "Descanso médico",
    "licencia": "Licencia",
    "permiso": "Permiso",
    "comision": "Comisión de servicio",
    "capacitacion": "Capacitación",
    "onomastico": "Onomástico",
    "licencia_sin_goce": "Licencia sin goce de haber",
    "otro": "Otro",
}
# Justificaciones que no se pagan: en la pre-planilla se descuentan como un día no laborado.
JUSTIFICACIONES_SIN_GOCE = {"licencia_sin_goce"}

TIPOS_CONTRATO = {
    "indeterminado": "Plazo indeterminado",
    "plazo_fijo": "Plazo fijo",
    "parcial": "Tiempo parcial",
    "formativa": "Modalidad formativa (prácticas)",
    "locacion": "Locación de servicios",
    "otro": "Otro",
}
TIPOS_PAGO = {"mensual": "Mensual", "diario": "Diario", "hora": "Por hora"}
PENSIONES = {"": "Ninguno", "ONP": "ONP", "AFP": "AFP"}
CONCEPTOS = {
    "ingreso": ["Bonificación", "Comisión", "Movilidad", "Reintegro", "Otro ingreso"],
    "descuento": ["Adelanto de remuneración", "Préstamo", "Descuento judicial", "Otro descuento"],
}

ROLES = {
    "admin": ("Administrador", "Acceso total: configuración, usuarios, respaldos y seguridad."),
    "rrhh": ("Recursos humanos", "Personal, huellas, horarios, asistencia y reportes."),
    "consulta": ("Consulta", "Solo ve el panel, la asistencia y los reportes."),
}

# Secciones a las que entra cada rol.
PERMISOS = {
    "admin": {"panel", "personal", "horarios", "asistencia", "remuneraciones", "reportes", "ajustes", "editar"},
    "rrhh": {"panel", "personal", "horarios", "asistencia", "remuneraciones", "reportes", "editar"},
    "consulta": {"panel", "asistencia", "reportes"},   # no ve sueldos
}

# Colores de marca que se ofrecen al personalizar (cualquier otro se puede escribir en hexadecimal).
COLORES_MARCA = ["#2563EB", "#0F766E", "#16A34A", "#7C3AED", "#DB2777", "#E11D48", "#EA580C", "#CA8A04",
                 "#0891B2", "#4F46E5", "#1E293B", "#9333EA"]

AJUSTES_DEFECTO = {
    # Empresa (se muestra en la ventana, el modo marcación y los reportes)
    "empresa_nombre": "Mi Empresa",
    "empresa_ruc": "",
    "empresa_direccion": "",
    "empresa_lema": "",
    "color_primario": "#2563EB",
    "tema": "light",
    # Lector
    "lector_driver": "zkteco",
    "lector_sonido": True,
    "lector_luces": True,
    # Marcación
    "anti_rebote_min": 2,          # minutos en que una segunda marca del mismo trabajador se ignora
    "permitir_pin": True,          # marcar con DNI y PIN (solo quienes tengan PIN asignado)
    "mostrar_foto": True,
    "mensaje_segundos": 4,
    "kiosco_pantalla_completa": False,
    "iniciar_en": "kiosco",        # kiosco | administracion
    "mostrar_lista_kiosco": True,
    # Cálculo
    "tardanza_desde": "entrada",   # entrada: cuenta desde la hora programada | tolerancia: desde el fin de la tolerancia
    "descontar_refrigerio": True,  # si no se marcó el refrigerio, se descuenta el programado
    "minimo_horas_extra": 30,      # minutos: por debajo no se cuenta sobretiempo
    # Remuneraciones (pre-planilla referencial; verificar los valores vigentes)
    "moneda": "S/",
    "rmv": 1130.0,                 # remuneración mínima vital (base de la asignación familiar: 10 %)
    "pct_onp": 13.0,
    "pct_afp": 11.37,              # aporte obligatorio 10 % + prima de seguro; la comisión depende de la AFP
    "pct_essalud": 9.0,            # aporte del empleador (informativo)
    "descontar_faltas": True,
    "descontar_tardanzas": True,
    "pagar_horas_extra": True,
    "recargo_he_1": 25.0,          # % las dos primeras horas extra del día (D.S. 007-2002-TR)
    "recargo_he_2": 35.0,          # % desde la tercera hora
    # Seguridad
    "bloqueo_inactividad_min": 10,
    "intentos_maximos": 5,
    "bloqueo_minutos": 5,
    # Respaldos
    "respaldo_local": True,        # copia diaria dentro del equipo (protege contra daños del archivo)
    "respaldo_carpeta": "",        # copia cifrada diaria en otra unidad (USB, disco externo, red)
    "respaldo_clave": "",          # contraseña de esa copia, cifrada con la clave del equipo
    "respaldo_ultimo": "",
    "respaldo_externo_ultimo": "",
    "configurado": False,
}
