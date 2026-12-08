"""Caso dorado E1/E2 del motor (casos_dorados.py), con datos sintéticos: corre también en GitHub.

Los casos dorados de INOT (datos reales) están en tests/locales/ y corren solo en la PC.
"""
import pytest

from core import parametros as par
from core.financiero._motor.esco_motor import Caso, Medida, Parametros, calcular


def caso_E1(params=None):
    """Igual a caso_E1_segunda_respuesta() de casos_dorados.py: CAPEX implícito 900.318, 12 años."""
    p = params or Parametros(plazo=12)
    return Caso("E1 - 2da respuesta corregida (CAPEX implicito 900.318, 12 anios)",
                [Medida("ahorro global", "tarifaria", 200_000, capex=900_318, opex=20_000, fuente="pedido Rodrigo")],
                {"total": 1_000_000}, cliente_recupera_iva=True, pct_csi=0.80, base_reparto="neto", params=p)


@pytest.fixture(params=["motor_original", "parametros_de_config"])
def resultado_E1(request):
    """El mismo caso corrido con los valores por defecto del motor y con los de config/: tiene que dar igual."""
    if request.param == "motor_original":
        return calcular(caso_E1())
    p = par.a_motor(par.cargar(), lectura_r7="literal", plazo=12)
    return calcular(caso_E1(p))


def test_E1_flujo_csi(resultado_E1):
    assert resultado_E1["filas"][0]["flujo_csi"] == pytest.approx(124_000, abs=1)


def test_E2_al_hospital(resultado_E1):
    assert resultado_E1["filas"][0]["al_hospital"] == pytest.approx(56_000, abs=1)


def test_E2_gasto_total_hospital(resultado_E1):
    # 1.000.000 - 200.000 + 144.000
    assert resultado_E1["filas"][0]["gasto_total_hospital"] == pytest.approx(944_000, abs=1)


def test_E1_tir_12_anios(resultado_E1):
    assert resultado_E1["tir_csi"] == pytest.approx(0.0873, abs=0.0005)


def test_E1_controles_ok(resultado_E1):
    fallan = [k for k, v in resultado_E1["controles"].items() if not v]
    assert not fallan, fallan
