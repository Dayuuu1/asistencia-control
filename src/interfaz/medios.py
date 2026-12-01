"""Imágenes: logo de la empresa, fotos del personal e imagen del dedo que entrega el lector."""

import io

from PIL import Image, ImageOps

MAX_ARCHIVO = 15 * 1024 * 1024


def _abrir(ruta):
    import os
    if os.path.getsize(ruta) > MAX_ARCHIVO:
        raise ValueError("La imagen pesa más de 15 MB")
    imagen = Image.open(ruta)
    imagen.load()
    return ImageOps.exif_transpose(imagen)


def preparar_logo(ruta) -> bytes:
    """PNG de hasta 512 px con transparencia, sin metadatos."""
    imagen = _abrir(ruta).convert("RGBA")
    caja = imagen.getbbox()  # recorta los bordes transparentes
    if caja:
        imagen = imagen.crop(caja)
    imagen.thumbnail((512, 512), Image.LANCZOS)
    salida = io.BytesIO()
    imagen.save(salida, "PNG", optimize=True)
    return salida.getvalue()


def preparar_foto(ruta) -> bytes:
    """JPEG cuadrado de 256 px (recorte centrado), sin metadatos (EXIF con ubicación, etc.)."""
    imagen = _abrir(ruta).convert("RGB")
    imagen = ImageOps.fit(imagen, (256, 256), Image.LANCZOS, centering=(0.5, 0.4))
    salida = io.BytesIO()
    imagen.save(salida, "JPEG", quality=86, optimize=True)
    return salida.getvalue()


def png_huella(crudo: bytes, ancho: int, alto: int, max_lado=260) -> bytes | None:
    """Imagen en escala de grises del lector → PNG para mostrarla (nunca se guarda)."""
    if not crudo or not ancho or not alto or len(crudo) < ancho * alto:
        return None
    imagen = Image.frombytes("L", (ancho, alto), bytes(crudo[:ancho * alto]))
    imagen.thumbnail((max_lado, max_lado), Image.LANCZOS)
    salida = io.BytesIO()
    imagen.save(salida, "PNG")
    return salida.getvalue()
