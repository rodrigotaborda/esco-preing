"""Potencia contratada: mediana, conservadora y R6."""
import datetime as dt

import pytest

from core.tarifa import potencia
from core.tarifa.ahorro import analizar_potencia, analizar_reactiva, r6
from tests.fabrica_facturas import serie_gc2

EXCEDENTE = {"limite": 0.30, "recargo_hasta_limite": 1.0, "recargo_sobre_limite": 3.0}


def test_mediana_de_los_maximos_redondea_hacia_arriba():
    assert potencia.mediana_maximos([10, 12, 14, 16]) == 13
    assert potencia.mediana_maximos([10.2, 11, 15]) == 11
    assert potencia.mediana_maximos([10, 11.5, 12, 30]) == 12


def test_conservadora_maximo_mas_2_por_ciento():
    assert potencia.conservadora([50, 100]) == 102
    assert potencia.conservadora([100.5]) == 103   # 102,51 -> 103


def test_orden_entre_tramos():
    assert potencia.ordenar({"punta": 90, "llano": 80, "valle": 85}, ("punta", "llano", "valle")) == \
        {"punta": 90, "llano": 90, "valle": 90}
    assert potencia.ordenar({"punta_llano": 70, "valle": 50}, ("punta_llano", "valle")) == \
        {"punta_llano": 70, "valle": 70}


def test_sin_piso_la_mediana_es_el_costo_minimo():
    maximos = [100, 104, 98, 110, 95, 102, 107, 99, 101, 103, 96, 105]
    costo = lambda pc: potencia.costo_tramo(maximos, pc, 300.0, 1.0, EXCEDENTE)
    assert costo(potencia.mediana_maximos(maximos)) == pytest.approx(
        costo(potencia.pc_costo_minimo(maximos, 300.0, 1.0, EXCEDENTE)))


def test_cada_kw_sobre_la_pc_paga_excedente():
    assert potencia.costo_mes(101, 100, 10.0, 1.0, EXCEDENTE) == pytest.approx(101 * 10 + 1 * 10)
    assert potencia.costo_mes(140, 100, 10.0, 1.0, EXCEDENTE) == pytest.approx(140 * 10 + 30 * 10 + 10 * 30)


def test_r6_sin_facturas_o_con_menos_de_12_ahorro_cero():
    ok, motivo, _ = r6([])
    assert not ok and "sin facturas" in motivo
    a = analizar_potencia(serie_gc2(4), dt.date(2026, 12, 8))
    assert not a.habilitado and "faltan 8" in a.motivo
    assert a.ahorro_mediana.valor == 0.0 and a.ahorro_conservadora.valor == 0.0
    rx = analizar_reactiva(serie_gc2(11), dt.date(2026, 12, 8))
    assert not rx.habilitado and rx.ahorro.valor == 0.0 and "faltan 1" in rx.ahorro.fuente


def test_r6_exige_meses_consecutivos_y_una_sola_cuenta():
    serie = serie_gc2(13)
    ok, motivo, _ = r6(serie[:5] + serie[6:])
    assert not ok and "falta la factura" in motivo
    ok, motivo, _ = r6(serie_gc2(12) + serie_gc2(1, cuenta="otra"))
    assert not ok and "cuentas" in motivo


def test_ahorro_potencia_con_12_facturas():
    a = analizar_potencia(serie_gc2(12, pmax=100, pc=200), dt.date(2026, 12, 8))
    assert a.habilitado
    assert a.pc_mediana == {"punta": 100, "llano": 100, "valle": 100}
    assert a.pc_conservadora == {"punta": 102, "llano": 102, "valle": 102}
    # GC2 2026: 356,2 + 300,2 + 60,1 = 716,5 $/kW; 12 meses x 100 kW de diferencia
    assert a.ahorro_mediana.valor == pytest.approx(12 * 100 * 716.5)
    assert a.ahorro_mediana.origen == "calculado" and a.ahorro_mediana.confianza == "alta"


def test_ahorro_reactiva_con_12_facturas_formula_vigente():
    # dic-2026: GC2 solo K2 = 0,62 x (0,429 - 0,329) = 6,20 % sobre 100 kW x 716,5
    rx = analizar_reactiva(serie_gc2(12), dt.date(2026, 12, 8))
    assert rx.habilitado
    assert rx.ahorro.valor == pytest.approx(12 * 4442.30)
