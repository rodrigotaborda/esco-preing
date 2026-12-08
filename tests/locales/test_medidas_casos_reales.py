"""Paquete de medidas con un caso real (solo en la PC; en GitHub se saltea, regla 15).

Rutas y valores esperados en tests/locales/esperados_medidas.yaml (no se sube).
"""
from pathlib import Path

import pytest
import yaml

from core.medidas.lector import leer_paquete
from core.medidas.paquete import calcular_paquete
from tests.conftest import RAIZ

pytestmark = pytest.mark.locales

ESPERADOS = Path(__file__).with_name("esperados_medidas.yaml")


@pytest.fixture(scope="module")
def caso():
    if not ESPERADOS.exists():
        pytest.skip("Falta tests/locales/esperados_medidas.yaml (datos reales: solo en la PC)")
    esp = yaml.safe_load(ESPERADOS.read_text(encoding="utf-8"))["caso_paquete"]
    ruta = RAIZ / esp["medidas"]
    if not ruta.exists():
        pytest.skip(f"Falta {esp['medidas']} (datos reales: solo en la PC)")
    medidas, ctx, fijos, _ = leer_paquete(ruta)
    return esp, calcular_paquete(medidas, ctx, fijos)


def test_totales(caso):
    esp, r = caso
    assert r.capex.valor == pytest.approx(esp["capex"], abs=0.5)
    assert r.opex.valor == pytest.approx(esp["opex"], abs=0.5)
    assert r.ahorro.valor == pytest.approx(esp["ahorro"], abs=1)


def test_por_medida(caso):
    esp, r = caso
    lineas = {l.resultado.ficha.id: l for l in r.lineas}
    for mid, valor in esp["ahorro_por_medida"].items():
        assert lineas[mid].ahorro_usd.valor == pytest.approx(valor, abs=1), mid
    assert sorted(m for m, l in lineas.items() if not l.cuenta) == sorted(esp["no_cuentan"])
    assert sorted(r.no_cotizables) == sorted(esp["no_cotizables"])


def test_decision(caso):
    from core.decision.evaluacion import evaluar
    esp = caso[0]
    medidas, ctx, fijos, resto = leer_paquete(RAIZ / esp["medidas"])
    dec = evaluar(medidas, ctx, fijos, resto.get("datos_presentes", []))
    e = esp["decision"]
    assert dec.nivel == e["nivel"]
    assert dec.semaforo.color == e["semaforo"]
    pot = next(r for r in dec.rangos.values() if r.tipo == "tarifaria_facturas" and r.esperado.valor > 0)
    assert pot.minimo.valor == pytest.approx(e["potencia_min"], abs=1)
    assert pot.maximo.valor == pytest.approx(e["potencia_max"], abs=1)
    assert dec.ahorro_min.falta                    # físicas sin rango definido por Ingeniería
