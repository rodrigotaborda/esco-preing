"""Reconstrucción de facturas contra el pliego (datos sintéticos calculados a mano)."""
import dataclasses
import datetime as dt

import pytest

from core.tarifa import reactiva
from core.tarifa.factura_ute import Concepto, FacturaUTE
from core.tarifa.pliego import pliego_vigente, regla_reactiva
from core.tarifa.reconstruccion import reconstruir
from tests.fabrica_facturas import mc1_sintetica


def test_mc1_sintetica_cierra_al_centesimo():
    r = reconstruir(mc1_sintetica())
    assert r.pliego == "pliego_ute_2026.json"
    assert r.cierra, r.diferencias()
    assert r.total_reconstruido == 75087.30
    assert r.diferencia_suma_impresa == 0.0
    assert r.avisos == []


def test_mc1_factura_el_50_por_ciento_de_la_pc():
    lineas = {l.concepto: l for l in reconstruir(mc1_sintetica()).lineas}
    assert lineas["potencia_punta_llano"].cantidad == 50
    assert "50%" in lineas["potencia_punta_llano"].nota


def test_si_no_cierra_lista_la_diferencia_por_concepto_y_no_ajusta():
    f = mc1_sintetica()
    conceptos = dict(f.conceptos)
    conceptos["energia_punta"] = Concepto(13183.00, 1000, 13.182)  # un peso de más en lo impreso
    r = reconstruir(dataclasses.replace(f, conceptos=conceptos))
    assert not r.cierra
    assert r.diferencias() == {"energia_punta": 1.0}
    lineas = {l.concepto: l for l in r.lineas}
    assert lineas["energia_punta"].importe == 13182.00          # lo reconstruido no se mueve
    assert lineas["energia_punta"].diferencia_impresa == 1.0    # tampoco cierra cantidad x precio impresos
    assert r.diferencia_suma_impresa == -1.0                    # y la suma impresa ya no da el total


def test_concepto_impreso_sin_regla_queda_listado():
    f = mc1_sintetica()
    conceptos = dict(f.conceptos, cargo_raro=Concepto(10.0))
    r = reconstruir(dataclasses.replace(f, conceptos=conceptos, total_conceptos=75097.30))
    assert r.diferencias() == {"cargo_raro": None}


def test_precio_segun_fecha_de_fin_del_periodo():
    f = mc1_sintetica(periodo_ini=dt.date(2025, 5, 31), periodo_fin=dt.date(2025, 6, 30))
    lineas = {l.concepto: l for l in reconstruir(f).lineas}
    assert lineas["potencia_valle"].precio == 10.3     # antes del cambio de julio 2025
    f = mc1_sintetica(periodo_ini=dt.date(2025, 6, 30), periodo_fin=dt.date(2025, 7, 31))
    lineas = {l.concepto: l for l in reconstruir(f).lineas}
    assert lineas["potencia_valle"].precio == 20.0


def test_pc_fuera_del_rango_de_la_tarifa_avisa():
    r = reconstruir(mc1_sintetica(pc={"punta_llano": 300, "valle": 300}))
    assert any("valle" in a and "250" in a for a in r.avisos)


def gc2_con_excedente(pmax_punta):
    return FacturaUTE(
        id="SINT-GC2", cuenta="1", tarifa="GC2", periodo_ini=dt.date(2026, 2, 28), periodo_fin=dt.date(2026, 3, 31),
        pc={"punta": 100, "llano": 100, "valle": 100}, pmax={"punta": pmax_punta, "llano": 90, "valle": 80},
        kwh={"punta": 1000, "llano": 1000, "valle": 1000}, kvarh_q1=0, kvarh_q4=0,
        conceptos={}, total_conceptos=None, origen="manual")


def test_excedente_desde_el_primer_kw_sin_banda_libre():
    lineas = {l.concepto: l for l in reconstruir(gc2_con_excedente(120)).lineas}
    assert lineas["potencia_punta"].importe == 42744.00    # 120 kW x 356,2
    assert lineas["excedente_punta"].importe == 7124.00    # 20 kW x 356,2 x 100 %
    lineas = {l.concepto: l for l in reconstruir(gc2_con_excedente(150)).lineas}
    assert lineas["excedente_punta"].importe == 32058.00   # 30 kW x 100 % + 20 kW x 300 %
    assert "excedente_punta" not in {l.concepto for l in reconstruir(gc2_con_excedente(100)).lineas}


def test_sin_reactiva_q4_cuando_el_pliego_la_pide_avisa():
    f = gc2_con_excedente(90)
    f = dataclasses.replace(f, periodo_fin=dt.date(2026, 12, 31), kvarh_q4=None)
    r = reconstruir(f)
    assert any("QIV" in a for a in r.avisos)


@pytest.mark.parametrize("ratio, k1, k2", [
    (0.5, 1.70, 4.59),
    (0.8, 16.30, 26.99),     # con el adicional por encima de 0,7
    (0.2, -5.20, -14.01),    # bonificación
])
def test_coeficientes_mc1(ratio, k1, k2):
    regla = regla_reactiva(pliego_vigente(dt.date(2026, 1, 31)), "MC1")
    k = reactiva.coeficientes(regla, ratio)
    assert (k.k1_pct, k.k2_pct) == (k1, k2)


def test_redondeo_mitad_hacia_arriba():
    assert reactiva.centesimos(0.125) == 0.13
    assert reactiva.importe(15.73, 18235.97) == 2868.52
