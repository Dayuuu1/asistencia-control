"""Base de datos local (SQLite) de HuellaControl.

Una sola conexión compartida y protegida con un candado: escriben el hilo de la interfaz y el hilo del lector.
Modo WAL y claves foráneas activas. Reglas de diseño:

- Las marcaciones nunca se modifican ni se borran (D.S. 004-2006-TR y criterio de la Corte Suprema: el
  empleador no puede alterar ni anular retroactivamente el registro). Una corrección es una marcación
  «manual» nueva con usuario y motivo; una marcación errónea se «anula» en otra tabla, también con motivo,
  y sigue visible en el registro de auditoría.
- Marcaciones y bitácora llevan una firma HMAC encadenada (ver seguridad.Boveda): la verificación detecta
  filas alteradas, insertadas o borradas fuera del programa.
- Las plantillas de huellas se guardan cifradas (AES-256-GCM) y nunca se guarda la imagen del dedo.
"""

import json
import os
import sqlite3
import threading
from datetime import timedelta

from . import config
from .seguridad import hash_contrasena, hash_pin, verificar_contrasena
from .utils import ahora, fh_desde, fh_texto, hoy

VERSION_ESQUEMA = 2

ESQUEMA = """
CREATE TABLE IF NOT EXISTS ajustes (
    clave TEXT PRIMARY KEY,
    valor TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS archivos (
    clave       TEXT PRIMARY KEY,          -- logo
    datos       BLOB NOT NULL,
    tipo        TEXT DEFAULT '',
    actualizado TEXT
);
CREATE TABLE IF NOT EXISTS areas (
    id     INTEGER PRIMARY KEY,
    nombre TEXT NOT NULL UNIQUE COLLATE NOCASE
);
CREATE TABLE IF NOT EXISTS horarios (
    id          INTEGER PRIMARY KEY,
    nombre      TEXT NOT NULL UNIQUE COLLATE NOCASE,
    tolerancia  INTEGER NOT NULL DEFAULT 10,   -- minutos de gracia para la entrada
    creado      TEXT NOT NULL,
    actualizado TEXT
);
CREATE TABLE IF NOT EXISTS horario_dias (     -- un día sin fila es día de descanso
    horario_id INTEGER NOT NULL REFERENCES horarios(id) ON DELETE CASCADE,
    dia        INTEGER NOT NULL CHECK (dia BETWEEN 0 AND 6),   -- 0 = lunes
    entrada    TEXT NOT NULL,                  -- HH:MM
    salida     TEXT NOT NULL,                  -- HH:MM (menor que la entrada = turno que pasa la medianoche)
    ref_inicio TEXT,                           -- refrigerio programado (opcional)
    ref_fin    TEXT,
    PRIMARY KEY (horario_id, dia)
);
CREATE TABLE IF NOT EXISTS empleados (
    id            INTEGER PRIMARY KEY,
    codigo        TEXT NOT NULL UNIQUE COLLATE NOCASE,
    tipo_doc      TEXT NOT NULL DEFAULT 'DNI',
    num_doc       TEXT NOT NULL UNIQUE,
    nombres       TEXT NOT NULL,
    apellidos     TEXT NOT NULL,
    area_id       INTEGER REFERENCES areas(id) ON DELETE SET NULL,
    cargo         TEXT DEFAULT '',
    horario_id    INTEGER REFERENCES horarios(id) ON DELETE SET NULL,
    telefono      TEXT DEFAULT '',
    correo        TEXT DEFAULT '',
    fecha_ingreso TEXT,
    pin           TEXT,                        -- hash scrypt del PIN (marcación alternativa)
    foto          BLOB,                        -- JPEG pequeño
    activo        INTEGER NOT NULL DEFAULT 1,
    creado        TEXT NOT NULL,
    actualizado   TEXT
);
CREATE TABLE IF NOT EXISTS huellas (
    id          INTEGER PRIMARY KEY,           -- también es el identificador en la memoria del lector
    empleado_id INTEGER NOT NULL REFERENCES empleados(id) ON DELETE CASCADE,
    dedo        INTEGER NOT NULL CHECK (dedo BETWEEN 0 AND 9),
    formato     TEXT NOT NULL,                 -- formato de plantilla del fabricante (zkfinger10, simulado…)
    plantilla   BLOB NOT NULL,                 -- cifrada: nonce (12) + AES-256-GCM
    calidad     INTEGER,
    creado      TEXT NOT NULL,
    UNIQUE (empleado_id, dedo, formato)
);
CREATE TABLE IF NOT EXISTS marcaciones (
    id          INTEGER PRIMARY KEY,
    empleado_id INTEGER NOT NULL REFERENCES empleados(id),
    fecha_hora  TEXT NOT NULL,                 -- hora local AAAA-MM-DD HH:MM:SS
    jornada     TEXT NOT NULL,                 -- día laboral al que pertenece (turnos nocturnos)
    tipo        TEXT NOT NULL,                 -- entrada | salida_refrigerio | retorno_refrigerio | salida
    metodo      TEXT NOT NULL,                 -- huella | pin | manual
    puntuacion  INTEGER,
    terminal    TEXT DEFAULT '',
    usuario     TEXT,                          -- quién la agregó (solo manuales)
    motivo      TEXT,
    creado      TEXT NOT NULL,
    firma       TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS anulaciones (
    marcacion_id INTEGER PRIMARY KEY REFERENCES marcaciones(id),
    usuario      TEXT NOT NULL,
    motivo       TEXT NOT NULL,
    fecha        TEXT NOT NULL,
    firma        TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS justificaciones (
    id          INTEGER PRIMARY KEY,
    empleado_id INTEGER NOT NULL REFERENCES empleados(id) ON DELETE CASCADE,
    desde       TEXT NOT NULL,
    hasta       TEXT NOT NULL,
    tipo        TEXT NOT NULL,
    detalle     TEXT DEFAULT '',
    usuario     TEXT,
    creado      TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS feriados (
    fecha  TEXT PRIMARY KEY,
    nombre TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS usuarios (
    id              INTEGER PRIMARY KEY,
    usuario         TEXT NOT NULL UNIQUE COLLATE NOCASE,
    nombre          TEXT NOT NULL,
    rol             TEXT NOT NULL,
    clave           TEXT NOT NULL,
    activo          INTEGER NOT NULL DEFAULT 1,
    intentos        INTEGER NOT NULL DEFAULT 0,
    bloqueado_hasta TEXT,
    ultimo_acceso   TEXT,
    creado          TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS bitacora (
    id      INTEGER PRIMARY KEY,
    fecha   TEXT NOT NULL,
    usuario TEXT,
    accion  TEXT NOT NULL,
    detalle TEXT DEFAULT '',
    firma   TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS asignaciones (   -- horario de un trabajador en un período (turnos, rotaciones,
    id          INTEGER PRIMARY KEY,           -- y el historial cuando se le cambia el horario)
    empleado_id INTEGER NOT NULL REFERENCES empleados(id) ON DELETE CASCADE,
    horario_id  INTEGER NOT NULL REFERENCES horarios(id) ON DELETE CASCADE,
    desde       TEXT NOT NULL,
    hasta       TEXT,                          -- NULL = sin fecha de fin
    motivo      TEXT DEFAULT '',
    usuario     TEXT,
    creado      TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS movimientos (     -- bonos, adelantos y otros conceptos de la pre-planilla
    id          INTEGER PRIMARY KEY,
    empleado_id INTEGER NOT NULL REFERENCES empleados(id) ON DELETE CASCADE,
    fecha       TEXT NOT NULL,
    tipo        TEXT NOT NULL,                 -- ingreso | descuento
    concepto    TEXT NOT NULL,
    monto       REAL NOT NULL,
    detalle     TEXT DEFAULT '',
    usuario     TEXT,
    creado      TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_asignaciones ON asignaciones (empleado_id, desde);
CREATE INDEX IF NOT EXISTS idx_movimientos ON movimientos (fecha, empleado_id);
CREATE INDEX IF NOT EXISTS idx_marcaciones_jornada ON marcaciones (jornada, empleado_id);
CREATE INDEX IF NOT EXISTS idx_marcaciones_empleado ON marcaciones (empleado_id, fecha_hora);
CREATE INDEX IF NOT EXISTS idx_justificaciones ON justificaciones (empleado_id, desde, hasta);
CREATE INDEX IF NOT EXISTS idx_bitacora_fecha ON bitacora (fecha);
"""

# Columnas agregadas en versiones posteriores (las bases anteriores las reciben al abrirse).
COLUMNAS_NUEVAS = {
    "empleados": {
        "fecha_nacimiento": "TEXT", "direccion": "TEXT DEFAULT ''", "contacto_emergencia": "TEXT DEFAULT ''",
        "telefono_emergencia": "TEXT DEFAULT ''", "tipo_contrato": "TEXT DEFAULT ''", "fin_contrato": "TEXT",
        "tipo_pago": "TEXT DEFAULT 'mensual'", "remuneracion": "REAL DEFAULT 0",
        "asignacion_familiar": "INTEGER DEFAULT 0", "pension": "TEXT DEFAULT ''",
    },
    "horarios": {"color": "TEXT DEFAULT ''"},
}

CAMPOS_EMPLEADO = ("codigo", "tipo_doc", "num_doc", "nombres", "apellidos", "area_id", "cargo", "horario_id",
                   "telefono", "correo", "fecha_ingreso", "activo", *COLUMNAS_NUEVAS["empleados"])
CAMPOS_MARCA = ("id", "empleado_id", "fecha_hora", "jornada", "tipo", "metodo", "puntuacion", "terminal", "usuario",
                "motivo", "creado")
CAMPOS_BITACORA = ("id", "fecha", "usuario", "accion", "detalle")


class DatoDuplicado(ValueError):
    pass


class BaseDatos:
    def __init__(self, boveda, ruta=None):
        self.ruta = ruta or config.BASE_DATOS
        self.boveda = boveda
        os.makedirs(os.path.dirname(self.ruta), exist_ok=True)
        self._candado = threading.RLock()
        self._con = sqlite3.connect(self.ruta, check_same_thread=False, timeout=15)
        self._con.row_factory = sqlite3.Row
        self._con.execute("PRAGMA journal_mode=WAL")
        self._con.execute("PRAGMA foreign_keys=ON")
        self._con.execute("PRAGMA synchronous=FULL")  # una marcación confirmada no se pierde con un corte de luz
        self._con.executescript(ESQUEMA)
        self._migrar()
        self._con.execute(f"PRAGMA user_version = {VERSION_ESQUEMA}")
        self._con.commit()

    def _migrar(self):
        """Agrega a las tablas de versiones anteriores las columnas nuevas; los datos se conservan."""
        for tabla, columnas in COLUMNAS_NUEVAS.items():
            existentes = {f[1] for f in self._con.execute(f"PRAGMA table_info({tabla})")}
            for nombre, tipo in columnas.items():
                if nombre not in existentes:
                    self._con.execute(f"ALTER TABLE {tabla} ADD COLUMN {nombre} {tipo}")

    def cerrar(self):
        with self._candado:
            try:
                self._con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            except sqlite3.Error:
                pass
            self._con.close()

    # ── Básico ──

    def _ejecutar(self, sql, parametros=()):
        with self._candado, self._con:
            return self._con.execute(sql, parametros)

    def _consultar(self, sql, parametros=()):
        with self._candado:
            return [dict(f) for f in self._con.execute(sql, parametros).fetchall()]

    def _uno(self, sql, parametros=()):
        filas = self._consultar(sql, parametros)
        return filas[0] if filas else None

    def _valor(self, sql, parametros=()):
        with self._candado:
            fila = self._con.execute(sql, parametros).fetchone()
        return fila[0] if fila else None

    # ── Ajustes ──

    def ajustes(self) -> dict:
        datos = dict(config.AJUSTES_DEFECTO)
        for fila in self._consultar("SELECT clave, valor FROM ajustes WHERE clave NOT LIKE '\\_%' ESCAPE '\\'"):
            try:
                datos[fila["clave"]] = json.loads(fila["valor"])
            except ValueError:
                pass
        return datos

    def ajuste(self, clave):
        fila = self._uno("SELECT valor FROM ajustes WHERE clave = ?", (clave,))
        if fila:
            try:
                return json.loads(fila["valor"])
            except ValueError:
                pass
        return config.AJUSTES_DEFECTO.get(clave)

    def guardar_ajustes(self, **cambios):
        with self._candado, self._con:
            for clave, valor in cambios.items():
                self._con.execute("INSERT INTO ajustes (clave, valor) VALUES (?, ?) ON CONFLICT (clave) DO UPDATE "
                                  "SET valor = excluded.valor", (clave, json.dumps(valor, ensure_ascii=False)))

    def archivo(self, clave):
        fila = self._uno("SELECT datos FROM archivos WHERE clave = ?", (clave,))
        return bytes(fila["datos"]) if fila else None

    def guardar_archivo(self, clave, datos, tipo=""):
        if datos is None:
            self._ejecutar("DELETE FROM archivos WHERE clave = ?", (clave,))
        else:
            self._ejecutar("INSERT INTO archivos (clave, datos, tipo, actualizado) VALUES (?, ?, ?, ?) "
                           "ON CONFLICT (clave) DO UPDATE SET datos = excluded.datos, tipo = excluded.tipo, "
                           "actualizado = excluded.actualizado", (clave, datos, tipo, fh_texto(ahora())))

    # ── Áreas ──

    def areas(self):
        return self._consultar("SELECT a.id, a.nombre, (SELECT COUNT(*) FROM empleados e WHERE e.area_id = a.id "
                               "AND e.activo = 1) AS personas FROM areas a ORDER BY a.nombre COLLATE NOCASE")

    def area_id(self, nombre):
        """Id del área (la crea si no existe). None si el nombre está vacío."""
        nombre = (nombre or "").strip()
        if not nombre:
            return None
        with self._candado, self._con:
            fila = self._con.execute("SELECT id FROM areas WHERE nombre = ?", (nombre,)).fetchone()
            if fila:
                return fila[0]
            return self._con.execute("INSERT INTO areas (nombre) VALUES (?)", (nombre,)).lastrowid

    def renombrar_area(self, area_id, nombre):
        try:
            self._ejecutar("UPDATE areas SET nombre = ? WHERE id = ?", (nombre.strip(), area_id))
        except sqlite3.IntegrityError as e:
            raise DatoDuplicado("Ya existe un área con ese nombre") from e

    def borrar_area(self, area_id):
        self._ejecutar("DELETE FROM areas WHERE id = ?", (area_id,))

    # ── Horarios ──

    def horarios(self):
        horarios = self._consultar(
            "SELECT h.*, (SELECT COUNT(*) FROM empleados e WHERE e.horario_id = h.id AND e.activo = 1) AS personas "
            "FROM horarios h ORDER BY h.nombre COLLATE NOCASE")
        dias = self._consultar("SELECT * FROM horario_dias ORDER BY horario_id, dia")
        for h in horarios:
            h["dias"] = {d["dia"]: d for d in dias if d["horario_id"] == h["id"]}
        return horarios

    def horario(self, horario_id):
        if horario_id is None:
            return None
        h = self._uno("SELECT * FROM horarios WHERE id = ?", (horario_id,))
        if h:
            h["dias"] = {d["dia"]: d for d in self._consultar("SELECT * FROM horario_dias WHERE horario_id = ?",
                                                                (horario_id,))}
        return h

    def guardar_horario(self, nombre, tolerancia, dias, horario_id=None, color=""):
        """`dias`: {0..6: {"entrada", "salida", "ref_inicio", "ref_fin"}}; los que faltan son de descanso."""
        momento = fh_texto(ahora())
        try:
            with self._candado, self._con:
                if horario_id:
                    self._con.execute("UPDATE horarios SET nombre = ?, tolerancia = ?, color = ?, actualizado = ? "
                                      "WHERE id = ?", (nombre, int(tolerancia), color or "", momento, horario_id))
                    self._con.execute("DELETE FROM horario_dias WHERE horario_id = ?", (horario_id,))
                else:
                    horario_id = self._con.execute(
                        "INSERT INTO horarios (nombre, tolerancia, color, creado) VALUES (?, ?, ?, ?)",
                        (nombre, int(tolerancia), color or "", momento)).lastrowid
                for dia, d in dias.items():
                    self._con.execute(
                        "INSERT INTO horario_dias (horario_id, dia, entrada, salida, ref_inicio, ref_fin) "
                        "VALUES (?, ?, ?, ?, ?, ?)",
                        (horario_id, int(dia), d["entrada"], d["salida"], d.get("ref_inicio") or None,
                         d.get("ref_fin") or None))
        except sqlite3.IntegrityError as e:
            raise DatoDuplicado("Ya existe un horario con ese nombre") from e
        return horario_id

    def borrar_horario(self, horario_id):
        self._ejecutar("DELETE FROM horarios WHERE id = ?", (horario_id,))

    # ── Asignaciones de horario (turnos por período) ──

    def asignaciones(self, desde=None, hasta=None, empleado_id=None):
        """Asignaciones que se cruzan con el rango, con el nombre y color del horario."""
        sql = ("SELECT a.*, h.nombre AS horario, h.color AS color, e.nombres, e.apellidos, e.codigo "
               "FROM asignaciones a JOIN horarios h ON h.id = a.horario_id JOIN empleados e ON e.id = a.empleado_id "
               "WHERE 1 = 1 ")
        parametros = []
        if desde and hasta:
            sql += "AND a.desde <= ? AND (a.hasta IS NULL OR a.hasta >= ?) "
            parametros += [str(hasta), str(desde)]
        if empleado_id is not None:
            sql += "AND a.empleado_id = ? "
            parametros.append(empleado_id)
        return self._consultar(sql + "ORDER BY a.desde DESC, a.id DESC", parametros)

    def asignar_horario(self, empleado_ids, horario_id, desde, hasta=None, motivo="", usuario=None):
        momento = fh_texto(ahora())
        with self._candado, self._con:
            for empleado_id in empleado_ids:
                self._con.execute(
                    "INSERT INTO asignaciones (empleado_id, horario_id, desde, hasta, motivo, usuario, creado) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (empleado_id, horario_id, str(desde), str(hasta) if hasta else None, motivo, usuario, momento))

    def borrar_asignacion(self, asignacion_id):
        self._ejecutar("DELETE FROM asignaciones WHERE id = ?", (asignacion_id,))

    def horario_id_en(self, empleado_id, horario_base, fecha):
        """Horario que rige ese día: la asignación más específica (la de inicio más reciente) o el de base."""
        fila = self._uno("SELECT horario_id FROM asignaciones WHERE empleado_id = ? AND desde <= ? AND "
                         "(hasta IS NULL OR hasta >= ?) ORDER BY desde DESC, id DESC LIMIT 1",
                         (empleado_id, str(fecha), str(fecha)))
        return fila["horario_id"] if fila else horario_base

    def cambiar_horario_base(self, empleado_id, horario_anterior, desde_ingreso, hasta, usuario=None):
        """Al cambiar el horario de un trabajador, los días hasta `hasta` conservan el anterior (historial)."""
        if not horario_anterior:
            return
        self.asignar_horario([empleado_id], horario_anterior, desde_ingreso or "2000-01-01", hasta,
                             "Horario anterior (historial)", usuario)

    # ── Movimientos (bonos, adelantos…) ──

    def movimientos(self, desde, hasta, empleado_id=None):
        sql = ("SELECT m.*, e.nombres, e.apellidos, e.codigo FROM movimientos m JOIN empleados e "
               "ON e.id = m.empleado_id WHERE m.fecha BETWEEN ? AND ? ")
        parametros = [str(desde), str(hasta)]
        if empleado_id is not None:
            sql += "AND m.empleado_id = ? "
            parametros.append(empleado_id)
        return self._consultar(sql + "ORDER BY m.fecha, m.id", parametros)

    def guardar_movimiento(self, empleado_id, fecha, tipo, concepto, monto, detalle="", usuario=None):
        if tipo not in ("ingreso", "descuento") or float(monto) <= 0:
            raise ValueError("Movimiento no válido")
        return self._ejecutar(
            "INSERT INTO movimientos (empleado_id, fecha, tipo, concepto, monto, detalle, usuario, creado) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (empleado_id, str(fecha), tipo, concepto, round(float(monto), 2), detalle, usuario,
             fh_texto(ahora()))).lastrowid

    def borrar_movimiento(self, movimiento_id):
        self._ejecutar("DELETE FROM movimientos WHERE id = ?", (movimiento_id,))

    # ── Empleados ──

    _SELECT_EMPLEADO = (
        "SELECT e.id, e.codigo, e.tipo_doc, e.num_doc, e.nombres, e.apellidos, e.area_id, e.cargo, e.horario_id, "
        "e.telefono, e.correo, e.fecha_ingreso, e.activo, e.creado, e.actualizado, e.fecha_nacimiento, "
        "e.direccion, e.contacto_emergencia, e.telefono_emergencia, e.tipo_contrato, e.fin_contrato, e.tipo_pago, "
        "e.remuneracion, e.asignacion_familiar, e.pension, h.color AS horario_color, "
        "e.pin IS NOT NULL AND e.pin <> '' AS tiene_pin, e.foto IS NOT NULL AS tiene_foto, "
        "a.nombre AS area, h.nombre AS horario, "
        "(SELECT COUNT(*) FROM huellas hu WHERE hu.empleado_id = e.id) AS huellas "
        "FROM empleados e LEFT JOIN areas a ON a.id = e.area_id LEFT JOIN horarios h ON h.id = e.horario_id ")

    def empleados(self, activos=None):
        where = "" if activos is None else f"WHERE e.activo = {1 if activos else 0} "
        return self._consultar(self._SELECT_EMPLEADO + where + "ORDER BY e.apellidos COLLATE NOCASE, e.nombres")

    def empleado(self, empleado_id):
        return self._uno(self._SELECT_EMPLEADO + "WHERE e.id = ?", (empleado_id,))

    def empleado_por_documento(self, num_doc):
        return self._uno(self._SELECT_EMPLEADO + "WHERE e.num_doc = ?", ((num_doc or "").strip(),))

    def empleado_por_codigo(self, codigo):
        return self._uno(self._SELECT_EMPLEADO + "WHERE e.codigo = ?", ((codigo or "").strip(),))

    def siguiente_codigo(self):
        codigos = [r["codigo"] for r in self._consultar("SELECT codigo FROM empleados")]
        numeros = [int(c) for c in codigos if c.isdigit()]
        return f"{(max(numeros) + 1) if numeros else 1:04d}"

    def guardar_empleado(self, datos, empleado_id=None):
        datos = {k: v for k, v in datos.items() if k in CAMPOS_EMPLEADO}
        momento = fh_texto(ahora())
        try:
            with self._candado, self._con:
                if empleado_id:
                    asignaciones = ", ".join(f"{k} = ?" for k in datos)
                    self._con.execute(f"UPDATE empleados SET {asignaciones}, actualizado = ? WHERE id = ?",
                                      [*datos.values(), momento, empleado_id])
                else:
                    columnas = [*datos, "creado"]
                    empleado_id = self._con.execute(
                        f"INSERT INTO empleados ({', '.join(columnas)}) VALUES ({', '.join('?' * len(columnas))})",
                        [*datos.values(), momento]).lastrowid
        except sqlite3.IntegrityError as e:
            texto = str(e)
            if "codigo" in texto:
                raise DatoDuplicado("Ya hay un trabajador con ese código") from e
            if "num_doc" in texto:
                raise DatoDuplicado("Ya hay un trabajador con ese número de documento") from e
            raise
        return empleado_id

    def fijar_pin(self, empleado_id, pin):
        self._ejecutar("UPDATE empleados SET pin = ? WHERE id = ?", (hash_pin(pin) if pin else None, empleado_id))

    def hash_pin(self, empleado_id):
        return self._valor("SELECT pin FROM empleados WHERE id = ?", (empleado_id,))

    def foto(self, empleado_id):
        valor = self._valor("SELECT foto FROM empleados WHERE id = ?", (empleado_id,))
        return bytes(valor) if valor else None

    def fijar_foto(self, empleado_id, datos):
        self._ejecutar("UPDATE empleados SET foto = ? WHERE id = ?", (datos, empleado_id))

    def cambiar_estado(self, empleado_id, activo):
        self._ejecutar("UPDATE empleados SET activo = ?, actualizado = ? WHERE id = ?",
                       (1 if activo else 0, fh_texto(ahora()), empleado_id))

    def tiene_marcaciones(self, empleado_id):
        return bool(self._valor("SELECT 1 FROM marcaciones WHERE empleado_id = ? LIMIT 1", (empleado_id,)))

    def borrar_empleado(self, empleado_id):
        """Solo si nunca marcó: el registro de asistencia se conserva 5 años (se desactiva en su lugar)."""
        if self.tiene_marcaciones(empleado_id):
            raise ValueError("El trabajador tiene marcaciones: se puede desactivar, pero no borrar")
        self._ejecutar("DELETE FROM empleados WHERE id = ?", (empleado_id,))

    # ── Huellas ──

    def huellas(self, empleado_id=None):
        if empleado_id is None:
            return self._consultar("SELECT id, empleado_id, dedo, formato, calidad, creado FROM huellas")
        return self._consultar("SELECT id, empleado_id, dedo, formato, calidad, creado FROM huellas "
                               "WHERE empleado_id = ? ORDER BY dedo", (empleado_id,))

    def plantillas(self, formato):
        """{huella_id: (empleado_id, plantilla)} de los trabajadores activos, ya descifradas.

        Las que no se pueden descifrar (clave de otro equipo) se cuentan en `self.plantillas_ilegibles`."""
        filas = self._consultar("SELECT h.id, h.empleado_id, h.plantilla FROM huellas h JOIN empleados e "
                                "ON e.id = h.empleado_id WHERE e.activo = 1 AND h.formato = ?", (formato,))
        resultado, ilegibles = {}, 0
        for f in filas:
            try:
                resultado[f["id"]] = (f["empleado_id"], self.boveda.descifrar(f["plantilla"],
                                                                              f"huella:{f['empleado_id']}"))
            except Exception:
                ilegibles += 1
        self.plantillas_ilegibles = ilegibles
        return resultado

    def guardar_huella(self, empleado_id, dedo, formato, plantilla, calidad=None):
        cifrada = self.boveda.cifrar(bytes(plantilla), f"huella:{empleado_id}")
        with self._candado, self._con:
            self._con.execute("DELETE FROM huellas WHERE empleado_id = ? AND dedo = ? AND formato = ?",
                              (empleado_id, dedo, formato))
            return self._con.execute(
                "INSERT INTO huellas (empleado_id, dedo, formato, plantilla, calidad, creado) VALUES (?, ?, ?, ?, ?, ?)",
                (empleado_id, dedo, formato, cifrada, calidad, fh_texto(ahora()))).lastrowid

    def borrar_huella(self, huella_id):
        self._ejecutar("DELETE FROM huellas WHERE id = ?", (huella_id,))

    # ── Cadena de integridad ──

    def _ancla(self, nombre):
        fila = self._con.execute("SELECT valor FROM ajustes WHERE clave = ?", (f"_ancla_{nombre}",)).fetchone()
        if not fila:
            return {"n": 0, "ultima": ""}
        return json.loads(fila[0])

    def _fijar_ancla(self, nombre, n, ultima):
        valor = json.dumps({"n": n, "ultima": ultima, "firma": self.boveda.firmar("A", nombre, n, ultima)})
        self._con.execute("INSERT INTO ajustes (clave, valor) VALUES (?, ?) ON CONFLICT (clave) DO UPDATE "
                          "SET valor = excluded.valor", (f"_ancla_{nombre}", valor))

    def _insertar_encadenado(self, tabla, campos, valores, prefijo):
        """INSERT + firma encadenada dentro de la transacción en curso. Devuelve (id, firma)."""
        ancla = self._ancla(tabla)
        nuevo_id = self._con.execute(
            f"INSERT INTO {tabla} ({', '.join(campos)}) VALUES ({', '.join('?' * len(campos))})", valores).lastrowid
        firma = self.boveda.firmar(prefijo, nuevo_id, *valores, ancla["ultima"])
        self._con.execute(f"UPDATE {tabla} SET firma = ? WHERE id = ?", (firma, nuevo_id))
        self._fijar_ancla(tabla, ancla["n"] + 1, firma)
        return nuevo_id, firma

    # ── Marcaciones ──

    def registrar_marcacion(self, empleado_id, fecha_hora, jornada, tipo, metodo, puntuacion=None, usuario=None,
                            motivo=None, terminal=None):
        valores = (empleado_id, fh_texto(fecha_hora), str(jornada), tipo, metodo, puntuacion,
                   terminal if terminal is not None else config.TERMINAL, usuario, motivo, fh_texto(ahora()))
        with self._candado, self._con:
            nuevo_id, _ = self._insertar_encadenado("marcaciones", CAMPOS_MARCA[1:], valores, "M")
        return self.marcacion(nuevo_id)

    _SELECT_MARCA = ("SELECT m.*, e.nombres, e.apellidos, e.codigo, e.num_doc, e.area_id, "
                     "an.motivo AS anulada_motivo, an.usuario AS anulada_por, an.fecha AS anulada_fecha "
                     "FROM marcaciones m JOIN empleados e ON e.id = m.empleado_id "
                     "LEFT JOIN anulaciones an ON an.marcacion_id = m.id ")

    def marcacion(self, marcacion_id):
        return self._uno(self._SELECT_MARCA + "WHERE m.id = ?", (marcacion_id,))

    def marcaciones(self, desde, hasta, empleado_id=None, incluir_anuladas=True):
        """Marcaciones cuyas jornadas van de `desde` a `hasta` (fechas), en orden cronológico."""
        sql = self._SELECT_MARCA + "WHERE m.jornada BETWEEN ? AND ? "
        parametros = [str(desde), str(hasta)]
        if empleado_id is not None:
            sql += "AND m.empleado_id = ? "
            parametros.append(empleado_id)
        if not incluir_anuladas:
            sql += "AND an.marcacion_id IS NULL "
        return self._consultar(sql + "ORDER BY m.fecha_hora, m.id", parametros)

    def marcaciones_jornada(self, empleado_id, jornada):
        return self.marcaciones(jornada, jornada, empleado_id, incluir_anuladas=False)

    def ultima_marcacion(self, empleado_id):
        return self._uno(self._SELECT_MARCA + "WHERE m.empleado_id = ? AND an.marcacion_id IS NULL "
                                              "ORDER BY m.fecha_hora DESC, m.id DESC LIMIT 1", (empleado_id,))

    def ultimas_marcaciones(self, limite=20, jornada=None):
        if jornada:
            return self._consultar(self._SELECT_MARCA + "WHERE m.jornada = ? AND an.marcacion_id IS NULL "
                                                        "ORDER BY m.fecha_hora DESC, m.id DESC LIMIT ?",
                                   (str(jornada), limite))
        return self._consultar(self._SELECT_MARCA + "WHERE an.marcacion_id IS NULL "
                                                    "ORDER BY m.fecha_hora DESC, m.id DESC LIMIT ?", (limite,))

    def anular_marcacion(self, marcacion_id, usuario, motivo):
        momento = fh_texto(ahora())
        firma = self.boveda.firmar("N", marcacion_id, usuario, motivo, momento)
        try:
            self._ejecutar("INSERT INTO anulaciones (marcacion_id, usuario, motivo, fecha, firma) "
                           "VALUES (?, ?, ?, ?, ?)", (marcacion_id, usuario, motivo, momento, firma))
        except sqlite3.IntegrityError as e:
            raise ValueError("La marcación ya estaba anulada") from e

    # ── Justificaciones y feriados ──

    def justificaciones(self, desde=None, hasta=None, empleado_id=None):
        sql = ("SELECT j.*, e.nombres, e.apellidos, e.codigo FROM justificaciones j "
               "JOIN empleados e ON e.id = j.empleado_id WHERE 1 = 1 ")
        parametros = []
        if desde and hasta:
            sql += "AND j.hasta >= ? AND j.desde <= ? "
            parametros += [str(desde), str(hasta)]
        if empleado_id is not None:
            sql += "AND j.empleado_id = ? "
            parametros.append(empleado_id)
        return self._consultar(sql + "ORDER BY j.desde DESC, e.apellidos", parametros)

    def guardar_justificacion(self, empleado_id, desde, hasta, tipo, detalle, usuario):
        return self._ejecutar(
            "INSERT INTO justificaciones (empleado_id, desde, hasta, tipo, detalle, usuario, creado) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (empleado_id, str(desde), str(hasta), tipo, detalle, usuario, fh_texto(ahora()))).lastrowid

    def borrar_justificacion(self, justificacion_id):
        self._ejecutar("DELETE FROM justificaciones WHERE id = ?", (justificacion_id,))

    def feriados(self, desde=None, hasta=None):
        if desde and hasta:
            return self._consultar("SELECT * FROM feriados WHERE fecha BETWEEN ? AND ? ORDER BY fecha",
                                   (str(desde), str(hasta)))
        return self._consultar("SELECT * FROM feriados ORDER BY fecha")

    def guardar_feriado(self, fecha, nombre):
        self._ejecutar("INSERT INTO feriados (fecha, nombre) VALUES (?, ?) ON CONFLICT (fecha) DO UPDATE "
                       "SET nombre = excluded.nombre", (str(fecha), nombre))

    def borrar_feriado(self, fecha):
        self._ejecutar("DELETE FROM feriados WHERE fecha = ?", (str(fecha),))

    # ── Usuarios ──

    def hay_usuarios(self):
        return bool(self._valor("SELECT 1 FROM usuarios LIMIT 1"))

    def usuarios(self):
        return self._consultar("SELECT id, usuario, nombre, rol, activo, intentos, bloqueado_hasta, ultimo_acceso, "
                               "creado FROM usuarios ORDER BY usuario COLLATE NOCASE")

    def usuario(self, usuario_id):
        return self._uno("SELECT id, usuario, nombre, rol, activo, bloqueado_hasta, ultimo_acceso FROM usuarios "
                         "WHERE id = ?", (usuario_id,))

    def crear_usuario(self, usuario, nombre, rol, contrasena):
        try:
            return self._ejecutar("INSERT INTO usuarios (usuario, nombre, rol, clave, creado) VALUES (?, ?, ?, ?, ?)",
                                  (usuario.strip(), nombre.strip(), rol, hash_contrasena(contrasena),
                                   fh_texto(ahora()))).lastrowid
        except sqlite3.IntegrityError as e:
            raise DatoDuplicado("Ese nombre de usuario ya existe") from e

    def actualizar_usuario(self, usuario_id, nombre=None, rol=None, activo=None):
        campos = {k: v for k, v in (("nombre", nombre), ("rol", rol), ("activo", activo)) if v is not None}
        if "activo" in campos:
            campos["activo"] = 1 if campos["activo"] else 0
        if campos:
            self._ejecutar(f"UPDATE usuarios SET {', '.join(f'{k} = ?' for k in campos)} WHERE id = ?",
                           [*campos.values(), usuario_id])

    def cambiar_contrasena(self, usuario_id, contrasena):
        self._ejecutar("UPDATE usuarios SET clave = ?, intentos = 0, bloqueado_hasta = NULL WHERE id = ?",
                       (hash_contrasena(contrasena), usuario_id))

    def verificar_contrasena_usuario(self, usuario_id, contrasena):
        guardado = self._valor("SELECT clave FROM usuarios WHERE id = ?", (usuario_id,))
        return bool(guardado) and verificar_contrasena(contrasena, guardado)

    def administradores_activos(self):
        return self._valor("SELECT COUNT(*) FROM usuarios WHERE rol = 'admin' AND activo = 1") or 0

    _HASH_FALSO = hash_contrasena("nadie-usa-esta-clave-0")

    def autenticar(self, usuario, contrasena, intentos_maximos=5, bloqueo_minutos=5):
        """(usuario, None) si entra; (None, motivo) si no. Bloquea la cuenta tras varios intentos fallidos."""
        with self._candado:
            fila = self._con.execute("SELECT * FROM usuarios WHERE usuario = ?", ((usuario or "").strip(),)).fetchone()
            fila = dict(fila) if fila else None
        momento = ahora()
        if not fila or not fila["activo"]:
            verificar_contrasena(contrasena, self._HASH_FALSO)  # mismo tiempo de respuesta: no revela si existe
            return None, "Usuario o contraseña incorrectos"
        bloqueo = fh_desde(fila["bloqueado_hasta"])
        if bloqueo and momento < bloqueo:
            return None, f"Cuenta bloqueada por intentos fallidos. Intenta después de las {bloqueo:%H:%M}"
        if verificar_contrasena(contrasena, fila["clave"]):
            self._ejecutar("UPDATE usuarios SET intentos = 0, bloqueado_hasta = NULL, ultimo_acceso = ? WHERE id = ?",
                           (fh_texto(momento), fila["id"]))
            fila.pop("clave", None)
            return fila, None
        intentos = (fila["intentos"] or 0) + 1
        if intentos >= intentos_maximos:
            hasta = momento + timedelta(minutes=bloqueo_minutos)
            self._ejecutar("UPDATE usuarios SET intentos = 0, bloqueado_hasta = ? WHERE id = ?",
                           (fh_texto(hasta), fila["id"]))
            return None, f"Demasiados intentos fallidos: la cuenta queda bloqueada {bloqueo_minutos} minutos"
        self._ejecutar("UPDATE usuarios SET intentos = ? WHERE id = ?", (intentos, fila["id"]))
        restantes = intentos_maximos - intentos
        return None, f"Usuario o contraseña incorrectos ({restantes} intento{'s' if restantes != 1 else ''} más)"

    # ── Bitácora ──

    def evento(self, usuario, accion, detalle=""):
        valores = (fh_texto(ahora()), usuario, accion, detalle)
        with self._candado, self._con:
            self._insertar_encadenado("bitacora", CAMPOS_BITACORA[1:], valores, "B")

    def bitacora(self, desde=None, hasta=None, texto="", limite=500):
        sql, parametros = "SELECT id, fecha, usuario, accion, detalle FROM bitacora WHERE 1 = 1 ", []
        if desde and hasta:
            sql += "AND substr(fecha, 1, 10) BETWEEN ? AND ? "
            parametros += [str(desde), str(hasta)]
        if texto:
            sql += "AND (accion LIKE ? OR detalle LIKE ? OR usuario LIKE ?) "
            parametros += [f"%{texto}%"] * 3
        return self._consultar(sql + "ORDER BY id DESC LIMIT ?", [*parametros, limite])

    # ── Verificación ──

    def _verificar_cadena(self, tabla, campos, prefijo):
        problemas = []
        with self._candado:
            filas = self._con.execute(f"SELECT {', '.join(campos)}, firma FROM {tabla} ORDER BY id").fetchall()
            ancla = self._ancla(tabla)
        anterior = ""
        for f in filas:
            if not self.boveda.coincide(f["firma"], prefijo, *[f[c] for c in campos], anterior):
                problemas.append(f["id"])
            anterior = f["firma"]
        if ancla.get("n", 0) and not self.boveda.coincide(ancla.get("firma", ""), "A", tabla, ancla["n"],
                                                           ancla["ultima"]):
            problemas.append("ancla")
        elif ancla.get("n", 0) != len(filas) or ancla.get("ultima", "") != anterior:
            problemas.append("faltan_filas")
        return {"total": len(filas), "problemas": problemas, "ok": not problemas}

    def verificar_integridad(self):
        """Revisa la base (SQLite), la cadena de marcaciones, la bitácora y las anulaciones."""
        with self._candado:
            sqlite_ok = self._con.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
            anulaciones = [dict(f) for f in self._con.execute("SELECT * FROM anulaciones").fetchall()]
        malas = [a["marcacion_id"] for a in anulaciones
                 if not self.boveda.coincide(a["firma"], "N", a["marcacion_id"], a["usuario"], a["motivo"], a["fecha"])]
        return {
            "sqlite": sqlite_ok,
            "marcaciones": self._verificar_cadena("marcaciones", CAMPOS_MARCA, "M"),
            "bitacora": self._verificar_cadena("bitacora", CAMPOS_BITACORA, "B"),
            "anulaciones": {"total": len(anulaciones), "problemas": malas, "ok": not malas},
        }

    # ── Mantenimiento ──

    def resumen(self):
        tablas = ("empleados", "huellas", "marcaciones", "horarios", "usuarios", "justificaciones", "bitacora")
        with self._candado:
            filas = {t: self._con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in tablas}
            primera = self._con.execute("SELECT MIN(jornada) FROM marcaciones").fetchone()[0]
        try:
            tamano = sum(os.path.getsize(self.ruta + s) for s in ("", "-wal") if os.path.exists(self.ruta + s))
        except OSError:
            tamano = 0
        return {"filas": filas, "tamano": tamano, "primera_marcacion": primera, "sqlite": sqlite3.sqlite_version}

    def copiar_a(self, destino):
        """Copia consistente de la base (API de respaldo de SQLite), aunque se esté usando."""
        os.makedirs(os.path.dirname(destino) or ".", exist_ok=True)
        if os.path.exists(destino):
            os.remove(destino)
        copia = sqlite3.connect(destino)
        try:
            with self._candado:
                self._con.backup(copia)
        finally:
            copia.close()

    def empleados_sin_huella(self):
        return self._consultar(self._SELECT_EMPLEADO + "WHERE e.activo = 1 AND NOT EXISTS "
                                                       "(SELECT 1 FROM huellas hu WHERE hu.empleado_id = e.id) "
                                                       "ORDER BY e.apellidos")

    def hoy(self):
        return hoy()
