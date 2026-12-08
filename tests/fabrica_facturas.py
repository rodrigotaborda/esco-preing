"""Facturas UTE sintéticas para tests (números inventados, calculados a mano con el pliego 2026)."""
import datetime as dt

from core.tarifa.factura_ute import Concepto, FacturaUTE


def mc1_sintetica(**cambios) -> FacturaUTE:
    """MC1, ene-2026. PC 100/100, medida 45/30 -> se factura el 50% de PC (50 kW) en los dos tramos.
    Ea 10.000 kWh, QI 5.000 -> r = 0,5 -> K1 1,70 %, K2 4,59 %."""
    conceptos = {
        "cargo_fijo": Concepto(574.80),
        "potencia_punta_llano": Concepto(19720.00, 50, 394.4),
        "potencia_valle": Concepto(1045.00, 50, 20.9),
        "energia_punta": Concepto(13182.00, 1000, 13.182),
        "energia_llano": Concepto(28970.00, 5000, 5.794),
        "energia_valle": Concepto(10528.00, 4000, 2.632),
        "reactiva_k1": Concepto(224.09, 1.70, 13182.00),
        "reactiva_k2_punta_llano": Concepto(814.63, 4.59, 17748.00),
        "reactiva_k2_valle": Concepto(28.78, 4.59, 627.00),
    }
    datos = dict(
        id="SINT-MC1", cuenta="000", tarifa="MC1",
        periodo_ini=dt.date(2025, 12, 31), periodo_fin=dt.date(2026, 1, 31),
        pc={"punta_llano": 100, "valle": 100}, pmax={"punta_llano": 45, "valle": 30},
        kwh={"punta": 1000, "llano": 5000, "valle": 4000}, kvarh_q1=5000, kvarh_q4=None,
        conceptos=conceptos, total_conceptos=75087.30, origen="manual", fuente="sintética",
    )
    datos.update(cambios)
    return FacturaUTE(**datos)


def gc2_mes(periodo_fin: dt.date, cuenta: str = "111", pmax: float = 100, pc: float = 200) -> FacturaUTE:
    """GC2 sintética para series de 12 meses (solo lo que usan potencia y reactiva).
    Ea 10.000 kWh, QI + QIV = 4.290 -> r = 0,429."""
    ini = (periodo_fin.replace(day=1) - dt.timedelta(days=1))
    return FacturaUTE(
        id=f"SINT-{periodo_fin}", cuenta=cuenta, tarifa="GC2", periodo_ini=ini, periodo_fin=periodo_fin,
        pc={t: pc for t in ("punta", "llano", "valle")}, pmax={t: pmax for t in ("punta", "llano", "valle")},
        kwh={"punta": 2000, "llano": 5000, "valle": 3000}, kvarh_q1=4000, kvarh_q4=290,
        conceptos={}, total_conceptos=None, origen="pdf", fuente="sintética",
    )


def fin_de_mes(anio: int, mes: int) -> dt.date:
    siguiente = dt.date(anio + mes // 12, mes % 12 + 1, 1)
    return siguiente - dt.timedelta(days=1)


def serie_gc2(n: int = 12, desde=(2025, 12), **kw):
    anio, mes = desde
    out = []
    for i in range(n):
        m = mes - 1 + i
        out.append(gc2_mes(fin_de_mes(anio + m // 12, m % 12 + 1), **kw))
    return out
