"""Boletas de pago referenciales en PDF: una página por trabajador, a partir de la pre-planilla."""

import io
import os
from datetime import datetime

from . import config
from .exportar import FUENTES_WINDOWS, _color_titulo, _empresa_linea
from .utils import ahora, escribir_atomico


def _fecha(valor):
    if not valor:
        return "—"
    try:
        return datetime.fromisoformat(str(valor)[:10]).strftime("%d/%m/%Y")
    except ValueError:
        return str(valor)


def boletas_pdf(filas, ruta, empresa, logo=None, titulo_periodo="", usuario=""):
    from fpdf import FPDF

    moneda = empresa.get("moneda") or "S/"
    color = _color_titulo(empresa.get("color_primario"))
    arial = os.path.join(FUENTES_WINDOWS, "arial.ttf")
    unicode_ok = os.path.exists(arial) and os.path.exists(os.path.join(FUENTES_WINDOWS, "arialbd.ttf"))

    def limpio(texto):
        texto = "" if texto is None else str(texto)
        if unicode_ok:
            return texto
        return texto.replace("–", "-").replace("—", "-").replace("·", "-").encode("latin-1", "replace").decode("latin-1")

    def dinero(valor):
        return f"{moneda} {valor:,.2f}"

    pdf = FPDF(orientation="P", unit="mm", format="A4")
    if unicode_ok:
        pdf.add_font("Arial", "", arial)
        pdf.add_font("Arial", "B", os.path.join(FUENTES_WINDOWS, "arialbd.ttf"))
        fuente = "Arial"
    else:
        fuente = "helvetica"
    pdf.set_title(limpio(f"Boletas {titulo_periodo}"))
    pdf.set_author(limpio(empresa.get("empresa_nombre", "")))
    pdf.set_creator(config.APP_NOMBRE)
    pdf.set_auto_page_break(False)
    pdf.set_margins(10, 10, 10)
    ancho = 190

    for f in filas:
        e = f.empleado
        pdf.add_page()
        # Encabezado: empresa a la izquierda, título y período a la derecha.
        x_texto = 10
        if logo:
            try:
                info = pdf.image(io.BytesIO(logo), x=10, y=10, h=16)
                x_texto = 10 + min(55, float(getattr(info, "rendered_width", 28) or 28)) + 4
            except Exception:
                pass
        pdf.set_xy(x_texto, 10)
        pdf.set_font(fuente, "B", 12.5)
        pdf.set_text_color(20, 20, 25)
        pdf.cell(0, 6, limpio(empresa.get("empresa_nombre", "")), new_x="LMARGIN", new_y="NEXT")
        pdf.set_x(x_texto)
        pdf.set_font(fuente, "", 8.5)
        pdf.set_text_color(90, 90, 100)
        pdf.cell(0, 4.5, limpio(_empresa_linea(empresa)), new_x="LMARGIN", new_y="NEXT")
        pdf.set_xy(10, 10)
        pdf.set_font(fuente, "B", 13)
        pdf.set_text_color(*color)
        pdf.cell(ancho, 6, "BOLETA DE PAGO", align="R", new_x="LMARGIN", new_y="NEXT")
        pdf.set_font(fuente, "", 8.5)
        pdf.set_text_color(90, 90, 100)
        pdf.cell(ancho, 4.5, limpio(f"{titulo_periodo} · documento referencial"), align="R", new_x="LMARGIN",
                 new_y="NEXT")
        pdf.set_draw_color(*color)
        pdf.set_line_width(0.6)
        pdf.line(10, 29, 200, 29)

        # Datos del trabajador (dos columnas).
        tipo_pago = config.TIPOS_PAGO.get(f.tipo_pago, "").lower()
        datos = [
            ("Trabajador", f"{e['apellidos']}, {e['nombres']}"),
            (config.TIPOS_DOCUMENTO.get(e.get("tipo_doc"), "Documento"), e.get("num_doc")),
            ("Código", e.get("codigo")), ("Cargo", e.get("cargo") or "—"),
            ("Área", e.get("area") or "—"), ("Fecha de ingreso", _fecha(e.get("fecha_ingreso"))),
            ("Contrato", config.TIPOS_CONTRATO.get(e.get("tipo_contrato") or "", "—")),
            ("Pensiones", f"{f.pension} ({f.pct_pension:g} %)" if f.pension else "Ninguno"),
            ("Remuneración", f"{dinero(f.remuneracion)} ({tipo_pago})"),
            ("Días pagados", f"{f.dias_pagados:g}"),
        ]
        pdf.set_y(33)
        for i in range(0, len(datos), 2):
            y = pdf.get_y()
            for j, (etiqueta, valor) in enumerate(datos[i:i + 2]):
                pdf.set_xy(10 + j * 95, y)
                pdf.set_font(fuente, "", 8)
                pdf.set_text_color(100, 100, 110)
                pdf.cell(30, 5.2, limpio(etiqueta))
                pdf.set_font(fuente, "B", 8.5)
                pdf.set_text_color(25, 25, 30)
                pdf.cell(65, 5.2, limpio(valor))
            pdf.set_y(y + 5.2)

        # Asistencia del período.
        resumen = [("Faltas", str(f.faltas)), ("Tardanza", f"{f.min_tardanza} min"),
                   ("Horas extra 25 %", f"{f.min_extra_1 / 60:.2f} h"),
                   ("Horas extra 35 %", f"{f.min_extra_2 / 60:.2f} h"),
                   ("Horas trabajadas", f"{f.horas_trabajadas:.2f} h")]
        y = pdf.get_y() + 2
        pdf.set_fill_color(245, 247, 250)
        pdf.rect(10, y, ancho, 13, style="F")
        celda = ancho / len(resumen)
        for i, (etiqueta, valor) in enumerate(resumen):
            pdf.set_xy(10 + i * celda, y + 1.5)
            pdf.set_font(fuente, "", 7.5)
            pdf.set_text_color(100, 100, 110)
            pdf.cell(celda, 4.5, limpio(etiqueta), align="C")
            pdf.set_xy(10 + i * celda, y + 6)
            pdf.set_font(fuente, "B", 10)
            pdf.set_text_color(25, 25, 30)
            pdf.cell(celda, 5.5, limpio(valor), align="C")

        # Ingresos | descuentos | aportes del empleador.
        ingresos = [("Remuneración básica", f.basico)]
        if f.asignacion:
            ingresos.append(("Asignación familiar", f.asignacion))
        if f.pago_extra:
            ingresos.append(("Horas extra", f.pago_extra))
        ingresos += [(c.nombre, c.monto) for c in f.ingresos]
        descuentos = []
        if f.desc_faltas:
            descuentos.append((f"Inasistencias ({f.faltas} d)", f.desc_faltas))
        if f.desc_tardanza:
            descuentos.append((f"Tardanzas ({f.min_tardanza} min)", f.desc_tardanza))
        if f.aporte_pension:
            descuentos.append((f"{f.pension} {f.pct_pension:g} %", f.aporte_pension))
        descuentos += [(c.nombre, c.monto) for c in f.descuentos]
        aportes = [("EsSalud", f.essalud)] if f.essalud else []
        bloques = [("INGRESOS", ingresos), ("DESCUENTOS", descuentos), ("APORTES DEL EMPLEADOR", aportes)]
        ancho_col = ancho / 3
        y0 = y + 18
        for i, (titulo_col, conceptos) in enumerate(bloques):
            x = 10 + i * ancho_col
            pdf.set_xy(x + 1, y0 + 1)
            pdf.set_fill_color(*color)
            pdf.set_text_color(255, 255, 255)
            pdf.set_font(fuente, "B", 8)
            pdf.cell(ancho_col - 2, 6, limpio(titulo_col), fill=True, align="C")
            yy = y0 + 9
            pdf.set_text_color(25, 25, 30)
            for nombre, monto in conceptos[:9]:
                pdf.set_xy(x + 2, yy)
                pdf.set_font(fuente, "", 8)
                pdf.cell(ancho_col - 32, 5, limpio(nombre))
                pdf.cell(28, 5, limpio(dinero(monto)), align="R")
                yy += 5
            pdf.set_xy(x + 2, y0 + 57)
            pdf.set_font(fuente, "B", 8.5)
            pdf.set_fill_color(232, 237, 245)
            pdf.cell(ancho_col - 32, 6, "Total", fill=True)
            pdf.cell(28, 6, limpio(dinero(sum(m for _, m in conceptos))), fill=True, align="R")
        pdf.set_draw_color(220, 224, 230)
        pdf.set_line_width(0.2)
        pdf.rect(10, y0, ancho, 65)

        # Neto, firmas y nota.
        pdf.set_xy(10, y0 + 70)
        pdf.set_font(fuente, "B", 13)
        pdf.set_text_color(*color)
        pdf.cell(ancho, 8, limpio(f"NETO A PAGAR: {dinero(f.neto)}"), align="R")
        y_firma = y0 + 102
        pdf.set_draw_color(80, 80, 90)
        pdf.set_line_width(0.3)
        for i, texto in enumerate(("Empleador", "Trabajador")):
            x = 10 + i * 95 + 15
            pdf.line(x, y_firma, x + 65, y_firma)
            pdf.set_xy(x, y_firma + 1)
            pdf.set_font(fuente, "", 8)
            pdf.set_text_color(60, 60, 70)
            pdf.cell(65, 5, texto, align="C")
        pdf.set_xy(10, y_firma + 12)
        pdf.set_font(fuente, "", 7)
        pdf.set_text_color(120, 120, 130)
        firma = f" por {usuario}" if usuario else ""
        pdf.multi_cell(ancho, 3.6, limpio(
            f"Documento referencial calculado por {config.APP_NOMBRE} a partir del registro de asistencia. No "
            "reemplaza la boleta de pago oficial ni la planilla electrónica (PLAME); no incluye renta de 5.ª "
            f"categoría, CTS, gratificaciones ni vacaciones. Generado el {ahora():%d/%m/%Y %H:%M}{firma}."))
    if not filas:
        pdf.add_page()
        pdf.set_font(fuente, "", 11)
        pdf.cell(0, 10, "No hay trabajadores en el período.", align="C")
    escribir_atomico(ruta, bytes(pdf.output()))
    return ruta
