"""Origen y confianza de cada dato (R12)."""
import pytest

from core.origen import A_CONFIRMAR, Dato


def test_dato_normal_lleva_su_etiqueta():
    assert Dato(1_000_000, "kWh/año", "real", "alta").etiqueta == "[Real]"
    assert Dato(0.75, "-", "estimado", "baja").etiqueta == "[Estimado]"


def test_dato_externo_sin_fuente_da_error():
    with pytest.raises(ValueError, match="fuente"):
        Dato(31.78, "$/L", "externo", "alta")
    assert Dato(31.78, "$/L", "externo", "alta", fuente="Dto 185/2026").etiqueta == "[Externo]"


@pytest.mark.parametrize("origen,confianza", [("inventado", "alta"), ("real", "altísima")])
def test_origen_o_confianza_invalidos_dan_error(origen, confianza):
    with pytest.raises(ValueError):
        Dato(1, "u", origen, confianza)


def test_lo_que_falta_se_marca_a_confirmar():
    d = Dato.a_confirmar("m2")
    assert d.falta and d.valor is None and d.etiqueta == A_CONFIRMAR and d.confianza == "baja"
