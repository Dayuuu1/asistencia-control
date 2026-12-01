"""Exporta los reportes a Excel (.xlsx), PDF y CSV con los datos y el logo de la empresa."""

import csv
import io
import os
from datetime import date, datetime, time

from . import config
from .reportes import formatear
from .utils import ahora, escribir_atomico

FUENTES_WINDOWS = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "Fonts")


def _rgb(color):
    color = (color or "#2563EB").lstrip("#")
    return tuple(int(color[i:i + 2], 16) for i in (0, 2, 4))


def _color_titulo(color):
    """El color de la marca oscurecido lo justo para que el texto blanco encima se lea (contraste AA ≥ 4.5)."""
    def luminancia(rgb):
        canales = [c / 255 for c in rgb]
        canales = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in canales]
        return 0.2126 * canales[0] + 0.7152 * canales[1] + 0.0722 * canales[2]
    base = _rgb(color)
    tono, paso = base, 0.0
    while 1.05 / (luminancia(tono) + 0.05) < 4.5 and paso < 0.9:
        paso += 0.03
        tono = tuple(round(c * (1 - paso)) for c in base)
    return tono


def _empresa_linea(empresa):
    partes = [empresa.get("empresa_ruc") and f"RUC {empresa['empresa_ruc']}", empresa.get("empresa_direccion")]
    return " · ".join(p for p in partes if p)


# ── CSV ──

def a_csv(reporte, ruta):
    """CSV en UTF-8 con BOM y punto y coma: Excel en español lo abre con tildes y columnas correctas."""
    salida = io.StringIO()
    escritor = csv.writer(salida, delimiter=";", quoting=csv.QUOTE_MINIMAL)
    escritor.writerow([c.titulo for c in reporte.planas])
    for fila in reporte.filas:
        escritor.writerow([formatear(fila.get(c.clave), c.tipo) for c in reporte.planas])
    escribir_atomico(ruta, ("\ufeff" + salida.getvalue()).encode("utf-8"))


# ── Excel ──

def a_excel(reporte, ruta, empresa, logo=None):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    color = "%02X%02X%02X" % _color_titulo(empresa.get("color_primario"))
    libro = Workbook()
    hoja = libro.active
    hoja.title = reporte.titulo[:31]
    columnas = reporte.planas
    n = max(1, len(columnas))
    fila_titulo = 1
    columna_texto = 1
    if logo:
        try:
            from openpyxl.drawing.image import Image as ImagenXL
            from PIL import Image
            imagen = Image.open(io.BytesIO(logo))
            imagen.thumbnail((240, 64))
            buffer = io.BytesIO()
            imagen.save(buffer, "PNG")
            buffer.seek(0)
            hoja.add_image(ImagenXL(buffer), "A1")
            columna_texto = 3
        except Exception:
            pass
    hoja.cell(fila_titulo, columna_texto, empresa.get("empresa_nombre", "")).font = Font(size=15, bold=True)
    hoja.cell(fila_titulo + 1, columna_texto, _empresa_linea(empresa)).font = Font(size=10, color="555555")
    hoja.cell(fila_titulo + 2, columna_texto, reporte.titulo).font = Font(size=13, bold=True, color=color)
    hoja.cell(fila_titulo + 3, columna_texto,
              f"{reporte.periodo} · Generado el {ahora():%d/%m/%Y %H:%M}").font = Font(size=10, color="555555")
    for f in range(1, 5):
        hoja.row_dimensions[f].height = 18
    inicio = 6
    borde = Side(style="thin", color="D9D9D9")
    caja = Border(left=borde, right=borde, top=borde, bottom=borde)
    for i, c in enumerate(columnas, 1):
        celda = hoja.cell(inicio, i, c.titulo)
        celda.font = Font(bold=True, color="FFFFFF")
        celda.fill = PatternFill("solid", fgColor=color)
        celda.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        celda.border = caja
        hoja.column_dimensions[get_column_letter(i)].width = max(8, c.ancho * 1.25)
    hoja.row_dimensions[inicio].height = 30
    alinear = {"izq": "left", "der": "right", "centro": "center"}
    franja = PatternFill("solid", fgColor="F5F7FA")
    for numero, fila in enumerate(reporte.filas):
        for i, c in enumerate(columnas, 1):
            valor = fila.get(c.clave)
            celda = hoja.cell(inicio + 1 + numero, i)
            _valor_excel(celda, valor, c.tipo)
            celda.alignment = Alignment(horizontal=alinear[c.alineacion], vertical="center", wrap_text=c.ancho >= 20)
            celda.border = caja
            if numero % 2:
                celda.fill = franja
            if c.tipo == "estado" and fila.get("_color"):
                celda.font = Font(bold=True, color=fila["_color"].lstrip("#").upper())
    ultima = inicio + len(reporte.filas)
    if reporte.totales:
        ultima += 1
        for i, c in enumerate(columnas, 1):
            celda = hoja.cell(ultima, i)
            if c.clave in reporte.totales:
                _valor_excel(celda, reporte.totales[c.clave], c.tipo)
            elif i == 1:
                celda.value = "Total"
            celda.font = Font(bold=True)
            celda.fill = PatternFill("solid", fgColor="E8EDF5")
            celda.border = caja
            celda.alignment = Alignment(horizontal=alinear[c.alineacion])
    hoja.freeze_panes = hoja.cell(inicio + 1, 1)
    if reporte.filas:
        hoja.auto_filter.ref = f"A{inicio}:{get_column_letter(n)}{inicio + len(reporte.filas)}"
    for nota in reporte.notas:
        ultima += 2
        hoja.cell(ultima, 1, nota).font = Font(italic=True, size=9, color="555555")
    hoja.page_setup.orientation = "landscape" if reporte.horizontal else "portrait"
    hoja.page_setup.fitToWidth = 1
    hoja.sheet_properties.pageSetUpPr.fitToPage = True
    hoja.print_title_rows = f"{inicio}:{inicio}"
    libro.properties.creator = config.APP_NOMBRE
    libro.properties.title = reporte.titulo
    buffer = io.BytesIO()
    libro.save(buffer)
    escribir_atomico(ruta, buffer.getvalue())


def _valor_excel(celda, valor, tipo):
    if valor is None or valor == "":
        celda.value = None
    elif tipo == "minutos":
        celda.value = (valor or 0) / 1440 if valor else None
        celda.number_format = "[h]:mm"
    elif tipo == "fecha" and isinstance(valor, date):
        celda.value = valor
        celda.number_format = "DD/MM/YYYY"
    elif tipo == "hora" and isinstance(valor, (datetime, time)):
        celda.value = valor.time() if isinstance(valor, datetime) else valor
        celda.number_format = "HH:MM"
    elif tipo == "porcentaje":
        celda.value = valor / 100
        celda.number_format = "0.0%"
    elif tipo == "moneda":
        celda.value = round(float(valor), 2)
        celda.number_format = "#,##0.00"
    else:
        celda.value = valor


# ── PDF ──

def a_pdf(reporte, ruta, empresa, logo=None, usuario=""):
    from fpdf import FPDF
    from fpdf.fonts import FontFace

    color = _color_titulo(empresa.get("color_primario"))
    arial = os.path.join(FUENTES_WINDOWS, "arial.ttf")
    unicode_ok = os.path.exists(arial) and os.path.exists(os.path.join(FUENTES_WINDOWS, "arialbd.ttf"))
    generado = ahora()

    def limpio(texto):
        texto = "" if texto is None else str(texto)
        if unicode_ok:
            return texto
        for a, b in (("–", "-"), ("—", "-"), ("…", "..."), ("·", "-"), ("“", '"'), ("”", '"'), ("’", "'")):
            texto = texto.replace(a, b)
        return texto.encode("latin-1", "replace").decode("latin-1")

    class Documento(FPDF):
        def header(self):
            y = 9
            x_texto = self.l_margin
            if logo:
                try:
                    info = self.image(io.BytesIO(logo), x=self.l_margin, y=y, h=14)
                    x_texto = self.l_margin + min(60, float(getattr(info, "rendered_width", 26) or 26)) + 4
                except Exception:
                    pass
            self.set_xy(x_texto, y)
            self.set_font(fuente, "B", 13)
            self.set_text_color(25, 25, 30)
            self.cell(0, 6, limpio(empresa.get("empresa_nombre", "")), new_x="LMARGIN", new_y="NEXT")
            self.set_x(x_texto)
            self.set_font(fuente, "", 8.5)
            self.set_text_color(90, 90, 100)
            self.cell(0, 4.5, limpio(_empresa_linea(empresa)), new_x="LMARGIN", new_y="NEXT")
            self.set_xy(self.l_margin, y)
            self.set_font(fuente, "B", 12)
            self.set_text_color(*color)
            self.cell(0, 6, limpio(reporte.titulo), align="R", new_x="LMARGIN", new_y="NEXT")
            self.set_font(fuente, "", 8.5)
            self.set_text_color(90, 90, 100)
            self.cell(0, 4.5, limpio(reporte.periodo), align="R", new_x="LMARGIN", new_y="NEXT")
            self.set_draw_color(*color)
            self.set_line_width(0.6)
            self.line(self.l_margin, 26, self.w - self.r_margin, 26)
            self.set_y(30)
            self.set_text_color(25, 25, 30)

        def footer(self):
            self.set_y(-11)
            self.set_font(fuente, "", 7.5)
            self.set_text_color(120, 120, 130)
            pie = f"Generado con {config.APP_NOMBRE} el {generado:%d/%m/%Y %H:%M}"
            if usuario:
                pie += f" por {usuario}"
            self.cell(0, 5, limpio(pie), align="L")
            self.set_x(self.l_margin)
            self.cell(0, 5, f"Página {self.page_no()} de {{nb}}", align="R")

    pdf = Documento(orientation="L" if reporte.horizontal else "P", unit="mm", format="A4")
    if unicode_ok:
        pdf.add_font("Arial", "", arial)
        pdf.add_font("Arial", "B", os.path.join(FUENTES_WINDOWS, "arialbd.ttf"))
        fuente = "Arial"
    else:
        fuente = "helvetica"
    pdf.set_title(limpio(reporte.titulo))
    pdf.set_author(limpio(empresa.get("empresa_nombre", "")))
    pdf.set_creator(config.APP_NOMBRE)
    pdf.set_auto_page_break(True, margin=15)
    pdf.set_margins(10, 10, 10)
    encabezados = FontFace(emphasis="BOLD", color=(255, 255, 255), fill_color=color, size_pt=7.5)
    alinear = {"izq": "LEFT", "der": "RIGHT", "centro": "CENTER"}

    def tabla(filas, totales=None, columnas=None):
        columnas = columnas or reporte.columnas
        pdf.set_font(fuente, "", 7.5)
        anchos = [c.ancho for c in columnas]
        with pdf.table(col_widths=anchos, text_align=[alinear[c.alineacion] for c in columnas],
                       headings_style=encabezados, line_height=4.2, cell_fill_color=(245, 247, 250),
                       cell_fill_mode="ROWS", borders_layout="HORIZONTAL_LINES", padding=(1.2, 1.2),
                       repeat_headings=1, v_align="MIDDLE") as t:
            fila_t = t.row()
            for c in columnas:
                fila_t.cell(limpio(c.titulo))
            for f in filas:
                fila_t = t.row()
                for c in columnas:
                    estilo = None
                    if c.tipo == "estado" and f.get("_color"):
                        estilo = FontFace(emphasis="BOLD", color=_rgb(f["_color"]))
                    fila_t.cell(limpio(formatear(f.get(c.clave), c.tipo)), style=estilo)
            if totales:
                fila_t = t.row()
                negrita = FontFace(emphasis="BOLD", fill_color=(232, 237, 245))
                for i, c in enumerate(columnas):
                    valor = formatear(totales[c.clave], c.tipo) if c.clave in totales else ("Total" if i == 0 else "")
                    fila_t.cell(limpio(valor), style=negrita)

    if reporte.grupos:
        for empleado, filas, total in reporte.grupos:
            pdf.add_page()
            pdf.set_font(fuente, "B", 10)
            pdf.cell(0, 6, limpio(f"{empleado['apellidos']}, {empleado['nombres']}"), new_x="LMARGIN", new_y="NEXT")
            pdf.set_font(fuente, "", 8.5)
            pdf.set_text_color(70, 70, 80)
            datos = [f"{config.TIPOS_DOCUMENTO.get(empleado['tipo_doc'], 'Doc.')}: {empleado['num_doc']}",
                     f"Código: {empleado['codigo']}"]
            if empleado.get("area"):
                datos.append(f"Área: {empleado['area']}")
            if empleado.get("cargo"):
                datos.append(f"Cargo: {empleado['cargo']}")
            pdf.cell(0, 5, limpio("   ·   ".join(datos)), new_x="LMARGIN", new_y="NEXT")
            pdf.set_text_color(25, 25, 30)
            pdf.ln(2)
            tabla(filas, total)
            if reporte.firmas:
                _firmas(pdf, fuente, limpio)
    else:
        pdf.add_page()
        if reporte.filas:
            tabla(reporte.filas, reporte.totales, reporte.planas)
        else:
            pdf.set_font(fuente, "", 10)
            pdf.cell(0, 10, "No hay datos para el período elegido.", align="C")
    if reporte.notas:
        pdf.ln(4)
        pdf.set_font(fuente, "", 7.5)
        pdf.set_text_color(90, 90, 100)
        for nota in reporte.notas:
            pdf.multi_cell(0, 4, limpio(nota), new_x="LMARGIN", new_y="NEXT")
    escribir_atomico(ruta, bytes(pdf.output()))


def _firmas(pdf, fuente, limpio):
    if pdf.get_y() > pdf.h - 45:
        pdf.add_page()
    pdf.ln(18)
    ancho = (pdf.w - pdf.l_margin - pdf.r_margin) / 2
    y = pdf.get_y()
    pdf.set_draw_color(80, 80, 90)
    pdf.set_line_width(0.3)
    for i, texto in enumerate(("Firma del trabajador", "Firma y sello del empleador")):
        x = pdf.l_margin + i * ancho + ancho * 0.15
        pdf.line(x, y, x + ancho * 0.7, y)
        pdf.set_xy(x, y + 1)
        pdf.set_font(fuente, "", 8)
        pdf.cell(ancho * 0.7, 5, limpio(texto), align="C")


def exportar(reporte, formato, ruta, empresa, logo=None, usuario=""):
    if formato == "xlsx":
        a_excel(reporte, ruta, empresa, logo)
    elif formato == "pdf":
        a_pdf(reporte, ruta, empresa, logo, usuario)
    elif formato == "csv":
        a_csv(reporte, ruta)
    else:
        raise ValueError(f"Formato no soportado: {formato}")
    return ruta
