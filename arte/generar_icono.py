"""Dibuja el ícono de HuellaControl (huella blanca sobre un cuadrado redondeado azul) en src/assets.

    .venv\\Scripts\\python.exe arte\\generar_icono.py
"""

import os

from PIL import Image, ImageDraw

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASSETS = os.path.join(RAIZ, "src", "assets")
ESCALA = 4  # se dibuja grande y se reduce: bordes suaves


def degradado(tam, arriba, abajo):
    base = Image.new("RGB", (tam, tam), arriba)
    pintor = ImageDraw.Draw(base)
    for y in range(tam):
        t = y / (tam - 1)
        color = tuple(round(a + (b - a) * t) for a, b in zip(arriba, abajo))
        pintor.line([(0, y), (tam, y)], fill=color)
    return base


def icono(tam=1024):
    grande = tam * ESCALA
    fondo = degradado(grande, (37, 99, 235), (30, 58, 138))
    mascara = Image.new("L", (grande, grande), 0)
    ImageDraw.Draw(mascara).rounded_rectangle([0, 0, grande - 1, grande - 1], radius=int(grande * 0.23), fill=255)
    lienzo = Image.new("RGBA", (grande, grande), (0, 0, 0, 0))
    lienzo.paste(fondo, (0, 0), mascara)
    pintor = ImageDraw.Draw(lienzo)
    cx, cy = grande * 0.47, grande * 0.53
    grosor = int(grande * 0.03)
    blanco = (255, 255, 255, 255)

    def cresta(rx, desde, hasta):
        """Arco de un lazo ovalado (más alto que ancho). Ángulos de PIL: 0 = derecha, 90 = abajo."""
        ry = rx * 1.32
        pintor.arc([cx - rx, cy - ry, cx + rx, cy + ry], start=desde, end=hasta, fill=blanco, width=grosor)

    # Núcleo: un lazo estrecho y las crestas que lo rodean, abiertas abajo y con cortes como en una huella.
    paso = grande * 0.049
    cortes = {1: (250, 268), 3: (300, 318), 4: (200, 214)}
    for i in range(6):
        rx = grande * 0.04 + i * paso
        desde, hasta = 150 - i * 4, 390 + i * 4
        if i in cortes:
            a, b = cortes[i]
            cresta(rx, desde, a)
            cresta(rx, b, hasta)
        else:
            cresta(rx, desde, hasta)
    # Crestas exteriores que bajan por los costados (la base del dedo).
    rx = grande * 0.04 + 6 * paso
    cresta(rx, 175, 300)
    cresta(rx, 318, 365)
    # Marca de verificación en la esquina (asistencia registrada).
    rc = grande * 0.13
    ccx, ccy = grande * 0.76, grande * 0.76
    pintor.ellipse([ccx - rc, ccy - rc, ccx + rc, ccy + rc], fill=(22, 163, 74, 255),
                   outline=(255, 255, 255, 255), width=int(grande * 0.018))
    puntos = [(ccx - rc * 0.45, ccy + rc * 0.02), (ccx - rc * 0.1, ccy + rc * 0.38), (ccx + rc * 0.5, ccy - rc * 0.35)]
    pintor.line(puntos, fill=blanco, width=int(grande * 0.026), joint="curve")
    return lienzo.resize((tam, tam), Image.LANCZOS)


def main():
    os.makedirs(ASSETS, exist_ok=True)
    imagen = icono(1024)
    imagen.save(os.path.join(ASSETS, "icon.png"))
    imagen.resize((256, 256), Image.LANCZOS).save(os.path.join(ASSETS, "icono-256.png"))
    imagen.save(os.path.join(ASSETS, "icon.ico"), sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64),
                                                         (128, 128), (256, 256)])
    print("Ícono generado en", ASSETS)


if __name__ == "__main__":
    main()
