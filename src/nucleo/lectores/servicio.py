"""Servicio del lector: un hilo que abre el lector, lo vigila y entrega cada captura a quien la espera.

- Si el lector se desconecta (o no hay ninguno), reintenta cada 3 s y avisa el estado a la interfaz.
- Cada captura va al «consumidor» actual: el modo marcación (identifica y registra) o la ventana de registro
  de huellas (junta las 3 capturas). El consumidor corre en este hilo: la interfaz recibe el resultado con
  `despachar`.
- Una nueva captura solo cuenta si se levantó el dedo desde la anterior (o pasaron 4 s): el mismo toque no
  marca dos veces.
- Todas las llamadas al SDK pasan por un candado: los SDK de huellas no suelen ser seguros entre hilos.
"""

import logging
import threading
import time

from . import crear
from .base import ErrorLector

log = logging.getLogger("huellacontrol.lector")

ESTADOS = {
    "detenido": "Lector detenido",
    "conectando": "Conectando con el lector…",
    "listo": "Lector listo",
    "desconectado": "Lector desconectado",
}


class ServicioLector:
    def __init__(self, db, al_cambiar_estado=None):
        self.db = db
        self.driver = None
        self.estado = "detenido"
        self.mensaje = ""
        self.info = None
        self.ilegibles = 0
        self._mapa = {}              # huella_id → empleado_id
        self._consumidor = None
        self._candado = threading.RLock()
        self._parar = threading.Event()
        self._hilo = None
        self._al_estado = al_cambiar_estado

    # ── Ciclo de vida ──

    def iniciar(self, driver_id=None):
        self.detener()
        ajustes = self.db.ajustes()
        self.driver = crear(driver_id or ajustes["lector_driver"])
        self.driver.configurar_senales(bool(ajustes["lector_sonido"]), bool(ajustes["lector_luces"]))
        self.recargar_plantillas()
        self._parar.clear()
        self._hilo = threading.Thread(target=self._bucle, name="lector-huellas", daemon=True)
        self._hilo.start()

    def detener(self):
        if self._hilo and self._hilo.is_alive():
            self._parar.set()
            self._hilo.join(timeout=3)
        self._hilo = None
        if self.driver:
            with self._candado:
                try:
                    self.driver.cerrar()
                except Exception:
                    pass
        self._cambiar("detenido", "")

    def configurar_senales(self, sonido, luces):
        if self.driver:
            self.driver.configurar_senales(sonido, luces)

    def _cambiar(self, estado, mensaje, info=None):
        cambio = (estado, mensaje) != (self.estado, self.mensaje)
        self.estado, self.mensaje = estado, mensaje
        if info is not None or estado != "listo":
            self.info = info
        if cambio and self._al_estado:
            try:
                self._al_estado(estado, mensaje, self.info)
            except Exception:
                log.exception("Aviso de estado del lector")

    def _bucle(self):
        abierto = False
        libre, ultima_captura, ultima_revision = True, 0.0, 0.0
        while not self._parar.is_set():
            if not abierto:
                self._cambiar("conectando", "")
                try:
                    with self._candado:
                        info = self.driver.abrir()
                        self.driver.cargar({fid: p for fid, (_, p) in self._plantillas_actuales().items()})
                    abierto = True
                    self._cambiar("listo", info.descripcion(), info)
                except ErrorLector as e:
                    self._cambiar("desconectado", str(e))
                    self._parar.wait(3)
                    continue
                except Exception as e:  # SDK con fallas inesperadas: no tumbar la app
                    log.exception("Abrir el lector")
                    self._cambiar("desconectado", f"Error del lector: {e}")
                    self._parar.wait(5)
                    continue
            try:
                with self._candado:
                    captura = self.driver.capturar()
            except Exception as e:
                log.warning("Captura fallida: %s", e)
                abierto = self._reiniciar(str(e))
                continue
            momento = time.monotonic()
            if captura is None:
                libre = True
                if momento - ultima_revision > 3:
                    ultima_revision = momento
                    with self._candado:
                        sigue = self.driver.conectado()
                    if not sigue:
                        abierto = self._reiniciar("El lector se desconectó")
                        continue
                self._parar.wait(0.15)
                continue
            if not libre and momento - ultima_captura < 4:
                self._parar.wait(0.15)
                continue
            libre, ultima_captura = False, momento
            consumidor = self._consumidor
            if consumidor:
                try:
                    consumidor(captura)
                except Exception:
                    log.exception("Procesar la captura")
            self._parar.wait(0.1)

    def _reiniciar(self, motivo):
        with self._candado:
            try:
                self.driver.cerrar()
            except Exception:
                pass
        self._cambiar("desconectado", motivo)
        self._parar.wait(2)
        return False

    # ── Consumidores ──

    def consumir(self, funcion):
        """Pone `funcion(captura)` como destino de las capturas y devuelve el anterior (para restaurarlo)."""
        anterior, self._consumidor = self._consumidor, funcion
        return anterior

    # ── Plantillas ──

    @property
    def formato(self):
        return self.driver.FORMATO if self.driver else ""

    @property
    def capturas_registro(self):
        return self.driver.CAPTURAS_REGISTRO if self.driver else 3

    @property
    def es_simulado(self):
        return bool(self.driver) and self.driver.ID == "simulado"

    def _plantillas_actuales(self):
        plantillas = self.db.plantillas(self.formato)
        self.ilegibles = getattr(self.db, "plantillas_ilegibles", 0)
        self._mapa = {fid: emp for fid, (emp, _) in plantillas.items()}
        return plantillas

    def recargar_plantillas(self):
        if not self.driver:
            return
        plantillas = self._plantillas_actuales()
        with self._candado:
            self.driver.cargar({fid: p for fid, (_, p) in plantillas.items()})

    def agregar(self, huella_id, empleado_id, plantilla):
        with self._candado:
            self.driver.agregar(huella_id, plantilla)
        self._mapa[huella_id] = empleado_id

    def quitar(self, huella_id):
        with self._candado:
            self.driver.quitar(huella_id)
        self._mapa.pop(huella_id, None)

    def huellas_cargadas(self):
        return len(self._mapa)

    def empleados_con_huella(self):
        return dict(self._mapa)

    # ── Operaciones ──

    def identificar(self, plantilla):
        """(empleado_id, huella_id, puntuación) o None."""
        with self._candado:
            resultado = self.driver.identificar(plantilla)
        if not resultado:
            return None
        fid, puntos = resultado
        empleado_id = self._mapa.get(fid)
        return (empleado_id, fid, puntos) if empleado_id else None

    def comparar(self, a, b):
        with self._candado:
            return self.driver.comparar(a, b)

    def fusionar(self, plantillas):
        with self._candado:
            return self.driver.fusionar(plantillas)

    def senal(self, exito):
        """Luz y sonido sin frenar a quien llama."""
        def emitir():
            with self._candado:
                try:
                    self.driver.senal(exito)
                except Exception:
                    pass
        if self.driver and self.estado == "listo":
            threading.Thread(target=emitir, daemon=True).start()

    def poner_dedo(self, plantilla=None):
        """Solo con el simulador."""
        if self.es_simulado:
            self.driver.poner_dedo(plantilla)

    def plantilla_simulada(self, huella_id):
        if self.es_simulado:
            return self.driver.plantilla_de(huella_id)
        return None
