"""Motor ESCO contra el modelo de Matho (ref/matho/) con un caso sintético. Solo en la PC (necesita
ref/ y Excel); en GitHub se saltea. Cómo se compara: ver tests/locales/comparar_matho.py."""
import pytest

from tests.locales import comparar_matho as cm

pytestmark = pytest.mark.locales


@pytest.fixture(scope="module")
def r():
    motivo = cm.disponible()
    if motivo:
        pytest.skip(motivo)
    return cm.comparar()


def test_flujo_anual_igual_al_centavo(r):
    assert len(r["matho_flujo_anual"]) == len(r["motor_flujo"])
    for m, x in zip(r["motor_flujo"], r["matho_flujo_anual"]):
        assert x == pytest.approx(m, abs=0.01)


def test_tir_y_van_iguales_sobre_flujos_anuales(r):
    assert r["matho_tir_anual"] == pytest.approx(r["motor_tir"], abs=1e-9)
    assert r["matho_van_anual"] == pytest.approx(r["motor_van"], abs=0.01)


def test_tir_mensual_de_matho_es_mayor_por_cobrar_mes_a_mes(r):
    assert r["matho_tir_mensual_anualizada"] > r["motor_tir"]
