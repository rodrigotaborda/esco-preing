"""Línea base con casos reales (solo en la PC; en GitHub se saltean, regla 15).

Rutas y valores esperados en tests/locales/esperados_linea_base.yaml (no se sube).
"""
from pathlib import Path

import pytest
import yaml

from core.linea_base import calcular_linea_base
from core.linea_base.lectores import leer_sitio
from core.parametros import cargar
from tests.conftest import RAIZ

pytestmark = pytest.mark.locales

ESPERADOS = Path(__file__).with_name("esperados_linea_base.yaml")


def _caso(clave):
    if not ESPERADOS.exists():
        pytest.skip("Falta tests/locales/esperados_linea_base.yaml (datos reales: solo en la PC)")
    esp = yaml.safe_load(ESPERADOS.read_text(encoding="utf-8"))[clave]
    ruta = RAIZ / esp["sitio"]
    if not ruta.exists():
        pytest.skip(f"Falta {esp['sitio']} (datos reales: solo en la PC)")
    s, regs = leer_sitio(ruta)
    return esp, calcular_linea_base(s, regs, cargar().tipo_cambio)


def test_caso_con_12_meses_y_tres_anios_de_combustible():
    esp, lb = _caso("caso_completo")
    assert lb.energeticos["electricidad"].cantidad.valor == esp["kwh_anio"]
    assert lb.energeticos["fuel_oil"].cantidad.valor == pytest.approx(esp["fuel_oil_l_anio"], abs=1)
    assert lb.energeticos["gas_natural"].cantidad.falta          # solo hay gasto en pesos
    assert lb.indicadores["kwh_electrico_m2"].confianza == "baja"  # superficie estimada


def test_caso_con_4_meses_de_facturas():
    esp, lb = _caso("caso_parcial")
    e = lb.energeticos["electricidad"]
    assert e.cantidad.falta and f"faltan {esp['faltan_meses']}" in e.cantidad.fuente
    assert len(e.detalle) == esp["meses_reales"]
    assert sum(e.detalle.values()) == pytest.approx(esp["kwh_meses_reales"])
    assert all(d.falta for d in lb.sitio.datos.values())
    assert all(d.falta for d in lb.indicadores.values())
