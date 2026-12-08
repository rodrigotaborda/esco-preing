"""Tests adversariales del motor (test_adversarial.py pasado a pytest). Datos sintéticos.

Los esperados salen de una cuenta independiente (_ref_flujos) y de numpy_financial, no del motor.
Los casos que el script original ya marcaba como FALLA esperada quedan como xfail (estricto: si algún día
pasan, el test avisa). La parte Excel del script original queda para H7 (ver test_excel_espejo.py).
"""
import math

import numpy_financial as npf
import pytest

from core.financiero._motor.esco_motor import Caso, Medida, Parametros, buscar_pct_minimo, calcular

F, T = "fisica", "tarifaria"
CAPEX_ESP = 200_000 * 5.5528   # CAPEX fijado por R7 con ahorro esperado 200k
TRAMOS_CRECIENTES = [0.5, 0.5, 0.6, 0.6, 0.7, 0.7, 0.8, 0.8, 0.9, 0.9]


# ---------------------------------------------------------------- referencia independiente (R3)
def _ref_flujos(meds, rec, inc, base, pct, plazo, opex_fijo=0.0, capex_otros=0.0):
    fcli = 1.0 if rec else 1.22
    capex = sum(m[1] for m in meds) + capex_otros
    flujo, filas = [-capex], []
    for t in range(1, plazo + 1):
        b = sum(m[0] * fcli for m in meds if m[3] <= t)
        o = sum(m[2] for m in meds if m[3] <= t) + opex_fijo
        p = pct[t - 1] if isinstance(pct, list) else pct
        bs = max(0.0, b - o) if base == "neto" else b
        monto = p * bs
        retrib = monto / 1.22 if inc else monto
        factura = monto if inc else monto * 1.22
        costo = retrib if rec else factura
        hosp = b - costo
        flujo.append(retrib - o)
        filas.append(dict(b=b, o=o, costo=costo, hosp=hosp, fcsi=retrib - o, iva_fuga=costo - retrib))
    return dict(flujo=flujo, filas=filas)


def _payback_ref(fl):
    acum = fl[0]
    for t in range(1, len(fl)):
        if acum < 0 and acum + fl[t] >= 0 and fl[t] > 0:
            return t - 1 + (-acum) / fl[t]
        acum += fl[t]
    return None


def _caso(meds, rec=True, inc=False, base="neto", pct=0.7, plazo=10, opex_fijo=0.0, capex_otros=0.0, **kp):
    M = [Medida(f"m{i}", tipo, a, capex=c, opex=o, anio_inicio=ai) for i, (a, c, o, ai, tipo) in enumerate(meds)]
    return Caso("adv", M, {"e": 1_000_000}, cliente_recupera_iva=rec, pct_csi=pct, pct_iva_incluido=inc,
                base_reparto=base, opex_fijo=opex_fijo, capex_otros=capex_otros, params=Parametros(plazo=plazo, **kp))


def _comparar(meds, **kw):
    """Corre el motor y la referencia; devuelve (resultado, comprobaciones)."""
    r = calcular(_caso(meds, **kw))
    ref = _ref_flujos([(a, cp, o, ai) for a, cp, o, ai, _ in meds], kw.get("rec", True), kw.get("inc", False),
                      kw.get("base", "neto"), kw.get("pct", 0.7), kw.get("plazo", 10),
                      kw.get("opex_fijo", 0.0), kw.get("capex_otros", 0.0))
    chk = {}
    chk["flujo"] = max(abs(a - b) for a, b in zip(r["flujo_csi"], ref["flujo"])) < 1e-6
    inv1 = max(abs(f["costo"] + f["hosp"] - f["b"]) for f in ref["filas"])
    inv2 = max(abs(f["fcsi"] + f["hosp"] + f["iva_fuga"] - (f["b"] - f["o"])) for f in ref["filas"])
    dh = max(abs(fm["al_hospital"] - fr["hosp"]) for fm, fr in zip(r["filas"], ref["filas"]))
    chk["hospital_e_invariantes"] = dh < 1e-6 and inv1 < 1e-6 and inv2 < 1e-6
    t_np, t_m = npf.irr(ref["flujo"]), r["tir_csi"]
    if t_np is None or (isinstance(t_np, float) and math.isnan(t_np)):
        chk["tir"] = t_m is None
    else:
        chk["tir"] = t_m is not None and abs(t_m - t_np) < 1e-7
    chk["van"] = abs(r["van_csi"] - npf.npv(0.11, ref["flujo"])) < 1e-4
    pb = _payback_ref(ref["flujo"])
    chk["payback"] = (pb is None and r["payback_csi"] is None) or (
        pb is not None and r["payback_csi"] is not None and abs(pb - r["payback_csi"]) < 1e-9)
    return r, chk


# ---------------------------------------------------------------- casos que tienen que coincidir con la referencia
CASOS = {
    "1a ahorro real 60% del esperado": ([(120_000, CAPEX_ESP, 20_260, 1, F)], {}),
    "1b OPEX > ahorro, base neta negativa": ([(10_000, 50_000, 30_000, 1, F)], {"base": "neto"}),
    "1c ahorro real 30%, TIR negativa": ([(60_000, CAPEX_ESP, 20_260, 1, F)], {}),
    "2 OPEX > ahorro, base bruta": ([(10_000, 50_000, 30_000, 1, F)], {"base": "bruto"}),
    "3a plazo 1": ([(200_000, 150_000, 10_000, 1, T)], {"plazo": 1}),
    "3b plazo 20": ([(200_000, 900_000, 20_000, 1, F)], {"plazo": 20}),
    "4a %CSI 0": ([(200_000, 900_000, 20_000, 1, F)], {"pct": 0.0}),
    "4b %CSI 1": ([(200_000, 900_000, 20_000, 1, F)], {"pct": 1.0}),
    "5 tramos crecientes": ([(200_000, 600_000, 20_000, 1, F)], {"pct": TRAMOS_CRECIENTES}),
    "9 CAPEX 0": ([(50_000, 0, 0, 1, T)], {}),
    "12 TIR muy alta": ([(200_000, 1_000, 0, 1, T)], {}),
}
for _rec in (True, False):
    for _inc in (True, False):
        for _base in ("neto", "bruto"):
            CASOS[f"6 IVA rec={_rec} inc={_inc} base={_base}"] = (
                [(200_000, 900_000, 20_000, 1, F), (50_000, 10_000, 0, 1, T)],
                {"rec": _rec, "inc": _inc, "base": _base, "pct": 0.65})


@pytest.mark.parametrize("nombre", list(CASOS))
def test_motor_igual_a_referencia(nombre):
    meds, kw = CASOS[nombre]
    _, chk = _comparar(meds, **kw)
    fallan = [k for k, v in chk.items() if not v]
    assert not fallan, f"{nombre}: no coincide {fallan}"


def test_1b_alerta_base_negativa_todos_los_anios():
    r, _ = _comparar(*CASOS["1b OPEX > ahorro, base neta negativa"][:1], base="neto")
    assert len(r["alertas"]) == 10


def test_4b_con_100_por_ciento_neto_el_hospital_recibe_el_opex():
    r, _ = _comparar(CASOS["4b %CSI 1"][0], pct=1.0)
    assert r["filas"][0]["al_hospital"] == pytest.approx(20_000, abs=1e-6)


def test_5_c5_falla_con_tramos_crecientes():
    r, _ = _comparar(CASOS["5 tramos crecientes"][0], pct=TRAMOS_CRECIENTES)
    assert not r["controles"]["C5 % hospital no decreciente"]


def test_4c_rechaza_pct_csi_mayor_a_100():
    # El script original aceptaba "ValueError o control FALLA": hoy el motor da ValueError.
    with pytest.raises(ValueError, match="fuera de"):
        calcular(_caso([(200_000, 900_000, 40_000, 1, F)], pct=1.05))


def test_4d_buscador_en_caso_rentable_no_se_cae():
    b = buscar_pct_minimo(_caso([(200_000, 100_000, 20_000, 1, T)]))
    assert b["existe"] and b["mensaje"]


@pytest.mark.parametrize("capex,opex", [(None, 0), (1000, None)])
def test_7_tarifaria_sin_capex_u_opex_da_error(capex, opex):
    with pytest.raises(ValueError):
        Medida("pot", "tarifaria", 50_000, capex=capex, opex=opex)


def test_8b_alerta_medida_que_arranca_despues_del_plazo():
    r = calcular(_caso([(200_000, 600_000, 20_000, 1, F), (80_000, 300_000, 8_000, 12, F)]))
    assert r["alertas"]


def test_10a_10b_r7_capex_por_defecto():
    r_rec = calcular(_caso([(150_000, None, None, 1, F)], rec=True))
    r_no = calcular(_caso([(150_000, None, None, 1, F)], rec=False))
    assert r_rec["capex_total"] == pytest.approx(150_000 * 5.5528 * 1.22, abs=1e-6)
    assert r_no["capex_total"] == pytest.approx(r_rec["capex_total"], abs=1e-6)


def test_11a_lista_pct_csi_corta_da_error():
    with pytest.raises(ValueError):
        calcular(_caso([(200_000, 600_000, 20_000, 1, F)], pct=[0.7] * 5))


def test_13_tipo_invalido_da_error():
    with pytest.raises(ValueError):
        Medida("x", "otra", 1)


def test_13b_ahorro_negativo_da_error():
    # El script original esperaba una alerta; hoy el motor directamente rechaza el dato (más estricto).
    with pytest.raises(ValueError, match="negativos"):
        Medida("m0", T, -50_000, capex=100_000, opex=0)


# ---------------------------------------------------------------- FALLAS esperadas (README del motor)
CAPEX_DIFERIDO = {
    "5b %CSI plano + medida año 3 + OPEX fijo": (
        [(100_000, 300_000, 5_000, 1, F), (100_000, 300_000, 5_000, 3, F)], {"pct": 0.7, "opex_fijo": 20_000}),
    "8a medida que arranca en año 4": ([(200_000, 600_000, 20_000, 1, F), (80_000, 300_000, 8_000, 4, F)], {}),
    "8b medida que arranca en año 12 > plazo 10": (
        [(200_000, 600_000, 20_000, 1, F), (80_000, 300_000, 8_000, 12, F)], {}),
}


@pytest.mark.parametrize("nombre", list(CAPEX_DIFERIDO))
def test_capex_diferido_hospital_coincide(nombre):
    meds, kw = CAPEX_DIFERIDO[nombre]
    _, chk = _comparar(meds, **kw)
    assert chk["hospital_e_invariantes"]


@pytest.mark.xfail(strict=True, reason="Esperado (README motor): la referencia pone todo el CAPEX en el año 0; "
                                       "el motor lo difiere al año (inicio - 1).")
@pytest.mark.parametrize("nombre", list(CAPEX_DIFERIDO))
def test_capex_diferido_flujo_igual_a_referencia(nombre):
    meds, kw = CAPEX_DIFERIDO[nombre]
    _, chk = _comparar(meds, **kw)
    assert chk["flujo"] and chk["tir"] and chk["van"] and chk["payback"]


@pytest.mark.xfail(strict=True, reason="Esperado (README motor): C5 es propiedad de R3; con OPEX fijo y una medida "
                                       "que arranca después, el % del hospital baja aunque el %CSI sea plano.")
def test_5b_c5_no_falla_con_pct_plano():
    meds, kw = CAPEX_DIFERIDO["5b %CSI plano + medida año 3 + OPEX fijo"]
    r, _ = _comparar(meds, **kw)
    assert r["controles"]["C5 % hospital no decreciente"]


@pytest.mark.xfail(strict=True, reason="Esperado (README motor): IVA sobre IVA, pendiente P1. La base de reparto "
                                       "lleva IVA si el cliente no lo recupera.")
def test_10c_tir_no_depende_de_si_el_cliente_recupera_iva():
    r_rec = calcular(_caso([(150_000, None, None, 1, F)], rec=True))
    r_no = calcular(_caso([(150_000, None, None, 1, F)], rec=False))
    assert abs((r_no["tir_csi"] or 0) - (r_rec["tir_csi"] or 0)) < 1e-6
