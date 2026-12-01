# Lectores de huellas

HuellaControl habla con los lectores a través de una interfaz común (`src/nucleo/lectores/base.py`). Cada marca
es un *driver*: una clase que envuelve el SDK del fabricante. El resto del programa (marcación, registro de
huellas, ajustes) no sabe qué lector hay detrás.

## Compatibles hoy

| Driver | SDK | Modelos | Formato de plantilla |
|---|---|---|---|
| `zkteco` | ZKFinger SDK 5.x / 10.0 (`libzkfp.dll`) | ZK9500, ZK4500, ZK6500, ZK8500R, SLK20R, Live20R | `zkfinger10` |
| `simulado` | — | Pruebas y demostraciones sin lector | `simulado` |

### ZK9500 (y demás ZKTeco USB)

1. En cada PC donde se marcará, instala el controlador: `ZKFinger SDK V10.0-Windows-Lite\setup.exe`. Deja
   `libzkfp.dll` (64 bits) en `C:\Windows\System32` y los controladores USB del lector.
2. Conecta el lector. En **Ajustes › Lector de huellas** debe decir «SDK instalado» y, arriba, «Lector conectado»
   con el modelo y el número de serie.
3. Usa **Probar lectura** para comprobarlo: muestra la imagen del dedo y si la huella está registrada.

El programa busca `libzkfp.dll` en este orden: la variable de entorno `HUELLACONTROL_ZKFP`, la carpeta
`zkfinger\` junto al ejecutable y `System32`.

Detalles de la integración (según el manual «ZKFinger Reader SDK C API» V2 y el demo oficial en C#):

- Se sondea `ZKFPM_AcquireFingerprint` cada ~150 ms en un hilo propio; una captura nueva solo cuenta si el dedo
  se levantó desde la anterior.
- Registro: 3 capturas del mismo dedo (cada una se compara con la anterior con `ZKFPM_DBMatch`); antes se revisa
  con `ZKFPM_DBIdentify` que la huella no sea de otra persona; al final `ZKFPM_DBMerge` y `ZKFPM_DBAdd`.
- Identificación 1:N en la memoria del SDK (`ZKFPM_DBIdentify`). El identificador de cada huella en esa memoria
  es el `id` de la tabla `huellas`.
- Luces y zumbador: parámetros 102 (verde), 103 (roja) y 104 (zumbador) con `ZKFPM_SetParameters`.
- Si el lector se desconecta, el programa lo detecta, avisa en pantalla y se reconecta solo cuando vuelve.

## Cambiar de marca

Las plantillas de cada fabricante son distintas y no se pueden convertir entre sí. Cada huella se guarda con su
`formato`; al cambiar de lector en Ajustes, las huellas anteriores se conservan pero hay que registrar de nuevo
al personal con el lector nuevo. Mientras tanto puede convivir una marca y la otra.

## Agregar una marca nueva

1. Crea `src/nucleo/lectores/<marca>.py` con una subclase de `LectorHuellas`:

```python
from .base import Captura, ErrorLector, InfoLector, LectorHuellas


class LectorMiMarca(LectorHuellas):
    ID = "mimarca"                    # se guarda en los ajustes
    NOMBRE = "Mi Marca (SDK X)"       # se muestra en Ajustes
    FORMATO = "mimarca-v1"            # formato de plantilla: no se mezcla con otros
    MODELOS = "Modelo A, Modelo B"
    CAPTURAS_REGISTRO = 3             # veces que se pone el dedo al registrar

    @classmethod
    def disponible(cls):
        # (True, "") si el SDK está instalado; si no, (False, "qué falta")
        ...

    def abrir(self) -> InfoLector:    # conecta con el primer lector; ErrorLector si no hay
        ...

    def cerrar(self):
        ...

    def capturar(self) -> Captura | None:
        # Mira si hay un dedo: devuelve Captura(plantilla, imagen, ancho, alto) o None. No bloquear > 200 ms.
        ...

    def fusionar(self, plantillas: list[bytes]) -> bytes:   # une las capturas del registro
        ...

    def comparar(self, a: bytes, b: bytes) -> int:         # puntuación 1:1 (0 = no coinciden)
        ...

    # Opcional: conectado(), senal(exito) y, si el SDK tiene memoria 1:N propia,
    # cargar(), agregar(), quitar() e identificar(). Si no, la clase base compara una por una.
```

2. Regístrala en `src/nucleo/lectores/__init__.py`:

```python
from .mimarca import LectorMiMarca
DRIVERS = {cls.ID: cls for cls in (LectorZKTeco, LectorMiMarca, LectorSimulado)}
```

3. Aparecerá en **Ajustes › Lector de huellas**. Agrega pruebas en `tests/` siguiendo `test_respaldo_reportes.py`
   (`test_servicio_con_lector_simulado`).

SDK habituales de otras marcas: DigitalPersona / HID U.are.U (`dpfpdd.dll` + `dpfj.dll`), SecuGen FDx SDK Pro
(`sgfplib.dll`), Suprema BioMini (`UFScanner.dll`), Futronic (`ftrScanAPI.dll`). Algunos SDK pueden generar
plantillas estándar ISO/IEC 19794-2 o ANSI 378; si dos marcas comparten ese formato, pueden usar el mismo `FORMATO`.
