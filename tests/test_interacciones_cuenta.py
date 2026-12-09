"""Hallazgo 4 de la revisión de H6: con varias cuentas UTE, las interacciones (kW de la bomba de calor,
generación FV) se aplican solo a la cuenta a la que se conecta la medida. Si no se sabe la cuenta, el ahorro
tarifario afectado queda [A CONFIRMAR], el dato entra a los faltantes y el semáforo va a amarillo, nunca a rojo.
Datos sintéticos.
"""
from __future__ import annotations

import pytest

from core.medidas.base import Interacciones
from core.medidas.fisicas import FV, BombaCalor
from core.medidas.paquete import calcular_paquete
from core.medidas.tarifarias import PotenciaContratada, Reactiva
from core.decision.evaluacion import evaluar
from tests.fabrica_facturas import serie_gc2
from tests.test_medidas import ctx, d

KW = {"llano": 30.0, "valle": 30.0}


def _dos_cuentas():
    return ctx(serie_gc2(cuenta="111", pmax=100, pc=200) + serie_gc2(cuenta="222", pmax=100, pc=200))


def _bomba(cuenta=None):
    extra = {} if cuenta is None else {"cuenta": cuenta}
    return BombaCalor(id="BC", cantidad_anual=d(1000, "L/año"), precio_combustible=d(50, "$/L"), kw_adicional=KW,
                      capex=d(1, "USD"), opex=d(0, "USD/año"), **extra)


def _ahorros(medidas, c):
    r = calcular_paquete(medidas, c)
    return {l.resultado.ficha.id: l.resultado for l in r.lineas}


def test_bomba_con_cuenta_suma_kw_solo_en_su_cuenta():
    c = _dos_cuentas()
    sola = PotenciaContratada(id="x", cuenta="111").calcular(c, Interacciones()).ahorro.valor
    con_kw = PotenciaContratada(id="x", cuenta="111").calcular(c, Interacciones(kw_adicional=dict(KW))).ahorro.valor
    assert con_kw < sola
    r = _ahorros([PotenciaContratada(id="P1", cuenta="111"), PotenciaContratada(id="P2", cuenta="222"),
                  _bomba("111")], c)
    assert r["P1"].ahorro.valor == pytest.approx(con_kw)       # la bomba está en la 111
    assert r["P2"].ahorro.valor == pytest.approx(sola)         # la 222 no se toca (antes se descontaba dos veces)


def test_bomba_sin_cuenta_con_varias_cuentas_queda_a_confirmar():
    r = _ahorros([PotenciaContratada(id="P1", cuenta="111"), PotenciaContratada(id="P2", cuenta="222"), _bomba()],
                 _dos_cuentas())
    for pid in ("P1", "P2"):
        assert r[pid].ahorro.falta
        assert any("a qué cuenta UTE se conecta BC" in n for n in r[pid].notas)


def test_con_una_sola_cuenta_no_hace_falta_la_cuenta():
    c = ctx(serie_gc2(cuenta="111", pmax=100, pc=200))
    con_kw = PotenciaContratada(id="x", cuenta="111").calcular(c, Interacciones(kw_adicional=dict(KW))).ahorro.valor
    r = _ahorros([PotenciaContratada(id="P1", cuenta="111"), _bomba()], c)
    assert r["P1"].ahorro.valor == pytest.approx(con_kw)


def test_fv_sin_cuenta_deja_la_reactiva_de_cada_cuenta_a_confirmar():
    fv = FV(id="FV", generacion_kwh=d(100_000, "kWh/año"), capex=d(1, "USD"), opex=d(0, "USD/año"))
    r = _ahorros([Reactiva(id="Q1", cuenta="111"), Reactiva(id="Q2", cuenta="222"), fv], _dos_cuentas())
    assert r["Q1"].ahorro.falta and r["Q2"].ahorro.falta
    fv = FV(id="FV", generacion_kwh=d(100_000, "kWh/año"), capex=d(1, "USD"), opex=d(0, "USD/año"), cuenta="222")
    r = _ahorros([Reactiva(id="Q1", cuenta="111"), Reactiva(id="Q2", cuenta="222"), fv], _dos_cuentas())
    assert not r["Q1"].ahorro.falta and not r["Q2"].ahorro.falta
    assert not any("FV" in n for n in r["Q1"].notas) and any("FV" in n for n in r["Q2"].notas)


def test_falta_la_cuenta_entra_a_faltantes_y_el_semaforo_queda_amarillo():
    dec = evaluar([PotenciaContratada(id="P1", cuenta="111"), PotenciaContratada(id="P2", cuenta="222"), _bomba()],
                  _dos_cuentas())
    (f,) = [f for f in dec.faltantes if f.clave == "cuenta_ute:BC"]
    assert f.nombre == "Cuenta UTE a la que se conecta BC" and set(f.medidas) == {"P1", "P2"}
    (c,) = [c for c in dec.semaforo.criterios if c.nombre == "Cuenta UTE de las interacciones"]
    assert c.color == "amarillo" and "BC" in c.detalle
    assert dec.semaforo.color == "amarillo"


def test_falta_la_cuenta_nunca_deja_el_semaforo_en_rojo():
    from core.decision.config import cargar_decision
    from core.decision.semaforo import ResumenFinanciero, semaforo
    medidas = [PotenciaContratada(id="P1", cuenta="111"), PotenciaContratada(id="P2", cuenta="222"), _bomba()]
    dec = evaluar(medidas, _dos_cuentas())
    no_cierra = ResumenFinanciero(True, cierra=False, no_cierra="No cierra", pct_csi=0.7, plazo=10)
    sin_falta = semaforo("N1", dataclasses_replace_lineas(dec.paquete), dec.rangos, [], cargar_decision(), no_cierra)
    assert sin_falta.color == "rojo"                          # control: ese financiero solo da rojo
    s = semaforo("N1", dec.paquete, dec.rangos, dec.faltantes, cargar_decision(), no_cierra)
    assert s.color == "amarillo"
    assert any("Rojo bajado a amarillo: falta saber a qué cuenta UTE se conecta BC" in a for a in s.avisos)


def dataclasses_replace_lineas(p):
    """El mismo paquete, sin medidas pendientes de cuenta."""
    import dataclasses
    return dataclasses.replace(p, lineas=[l for l in p.lineas if not l.resultado.falta_cuenta_de])
