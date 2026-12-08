"""Validador de textos de salida (R11)."""
import pytest

from core.textos.validador import TEXTO_CORRECTO, TextoProhibido, buscar_prohibidos, validar


@pytest.mark.parametrize("texto,esperado", [
    ("El ahorro se verifica con M&V.", "M&V"),
    ("según m & v anual", "M&V"),
    ("Protocolo IPMVP opción B", "IPMVP"),
    ("Plan de Medición y Verificación", "medición y verificación"),
    ("plan de medicion y verificacion", "medición y verificación"),
    ("MEDICIONES Y VERIFICACIONES", "medición y verificación"),
    ("cumple estándares internacionales de verificación", "estándares internacionales de verificación"),
])
def test_detecta_terminos_prohibidos(texto, esperado):
    assert esperado in buscar_prohibidos(texto)
    with pytest.raises(TextoProhibido):
        validar(texto)


@pytest.mark.parametrize("texto", [
    f"El ahorro se calcula según la {TEXTO_CORRECTO}.",
    "Medición de energía y verificación de facturas por separado.",
    "Costos de M&A y de mantenimiento",
    "",
])
def test_textos_permitidos(texto):
    assert buscar_prohibidos(texto) == []
    validar(texto)
