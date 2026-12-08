"""Casos dorados con datos reales de INOT: el caso sale de ref/motor_esco/casos_dorados.py y los resultados
esperados de tests/locales/esperados_inot.yaml. Ninguno de los dos se sube a GitHub (regla 15).

Corren solo en la PC; en GitHub se saltean.
Reproducen exactamente las comprobaciones de casos_dorados.py, usando el motor copiado en core/.
"""
from pathlib import Path

import pytest
import yaml

from tests.conftest import cargar_de_ref

pytestmark = pytest.mark.locales

ESPERADOS = Path(__file__).with_name("esperados_inot.yaml")


@pytest.fixture(scope="module")
def cd():
    return cargar_de_ref("motor_esco/casos_dorados.py", "casos_dorados_ref")


@pytest.fixture(scope="module")
def esp():
    if not ESPERADOS.exists():
        pytest.skip("Falta tests/locales/esperados_inot.yaml (datos reales: solo en la PC)")
    return yaml.safe_load(ESPERADOS.read_text(encoding="utf-8"))


@pytest.mark.parametrize("base", ["bruto", "neto"])
def test_inot_capex_ahorro_opex_y_controles(cd, esp, base):
    r = cd.calcular(cd.caso_INOT(base))
    assert r["capex_total"] == pytest.approx(esp["capex_total"], abs=1)
    assert r["filas"][0]["ahorro"] == pytest.approx(esp["ahorro_anio1_con_iva"], abs=1)
    assert r["filas"][0]["opex"] == pytest.approx(esp["opex_anio1"], abs=1)
    assert all(r["controles"].values()), [k for k, v in r["controles"].items() if not v]


def test_inot_contrato_literal(cd, esp):
    r = cd.calcular(cd.caso_INOT("bruto", inc=True))
    assert r["hospital_pct_promedio"] == pytest.approx(esp["contrato_literal_hospital_pct"], abs=1e-9)
    assert r["tir_csi"] == pytest.approx(esp["contrato_literal_tir"], abs=0.0005)


@pytest.mark.parametrize("rec", [True, False])
@pytest.mark.parametrize("inc", [True, False])
def test_inot_invariantes_iva(cd, rec, inc):
    c = cd.caso_INOT("neto")
    c.cliente_recupera_iva, c.pct_iva_incluido = rec, inc
    r = cd.calcular(c)
    fallan = [k for k, v in r["controles"].items() if not v and not k.startswith(("C4", "C5"))]
    assert not fallan, fallan


def test_e1_desde_ref_igual_que_en_github(cd):
    """El E1 de ref/ da lo mismo que la copia sintética de tests/test_motor_dorados.py."""
    from tests.test_motor_dorados import caso_E1

    a, b = cd.calcular(cd.caso_E1_segunda_respuesta()), cd.calcular(caso_E1())
    assert a["flujo_csi"] == b["flujo_csi"] and a["tir_csi"] == b["tir_csi"]
