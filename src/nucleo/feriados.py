"""Feriados nacionales del Perú (Ley 31788 y normas anteriores). Se cargan desde Ajustes o Asistencia y
se pueden editar: los días no laborables que decreta el Gobierno cada año se agregan a mano."""

from datetime import date, timedelta


def pascua(anio: int) -> date:
    """Domingo de Pascua (algoritmo anónimo gregoriano)."""
    a, b, c = anio % 19, anio // 100, anio % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l_ = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l_) // 451
    mes = (h + l_ - 7 * m + 114) // 31
    dia = ((h + l_ - 7 * m + 114) % 31) + 1
    return date(anio, mes, dia)


def peru(anio: int):
    """[(fecha, nombre)] de los feriados nacionales del año."""
    domingo = pascua(anio)
    lista = [
        (date(anio, 1, 1), "Año Nuevo"),
        (domingo - timedelta(days=3), "Jueves Santo"),
        (domingo - timedelta(days=2), "Viernes Santo"),
        (date(anio, 5, 1), "Día del Trabajo"),
        (date(anio, 6, 7), "Batalla de Arica y Día de la Bandera"),
        (date(anio, 6, 29), "San Pedro y San Pablo"),
        (date(anio, 7, 23), "Día de la Fuerza Aérea del Perú"),
        (date(anio, 7, 28), "Fiestas Patrias"),
        (date(anio, 7, 29), "Fiestas Patrias"),
        (date(anio, 8, 6), "Batalla de Junín"),
        (date(anio, 8, 30), "Santa Rosa de Lima"),
        (date(anio, 10, 8), "Combate de Angamos"),
        (date(anio, 11, 1), "Día de Todos los Santos"),
        (date(anio, 12, 8), "Inmaculada Concepción"),
        (date(anio, 12, 9), "Batalla de Ayacucho"),
        (date(anio, 12, 25), "Navidad"),
    ]
    return sorted(lista)
