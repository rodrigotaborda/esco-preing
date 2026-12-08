"""Reconstrucción con facturas reales (solo en la PC; en GitHub se saltean, regla 15).

- Caso MC1: 8 facturas transcriptas de fotos (4 meses, 2 cuentas), en datos_locales/.
- Caso GC3: 12 facturas 2025 leídas de PDF por el script original, en ref/preing_esco/ejemplos/.
Las rutas están en tests/locales/casos_tarifa.yaml (no se sube). Los valores esperados salen de las
mismas facturas: acá no hay nombres ni cifras de clientes.
"""
import json
from pathlib import Path
from collections import defaultdict

import pytest
import yaml

from core.tarifa.ahorro import analizar_potencia, analizar_reactiva
from core.tarifa.lector_csv import leer_facturas_csv
from core.tarifa.lector_pdf import factura_desde_dict
from core.tarifa.potencia import costo_tramo
from core.tarifa.pliego import pliego_vigente, tarifa
from core.tarifa.reconstruccion import reconstruir
from tests.conftest import RAIZ

pytestmark = pytest.mark.locales

CASOS = Path(__file__).with_name("casos_tarifa.yaml")


def _ruta(clave):
    if not CASOS.exists():
        pytest.skip("Falta tests/locales/casos_tarifa.yaml (datos reales: solo en la PC)")
    return RAIZ / yaml.safe_load(CASOS.read_text(encoding="utf-8"))[clave]


def _necesita(ruta):
    if not ruta.exists():
        pytest.skip(f"Falta {ruta.relative_to(RAIZ)} (datos reales: solo en la PC)")


@pytest.fixture(scope="module")
def mc1():
    ruta = _ruta("mc1_transcripto")
    _necesita(ruta)
    return leer_facturas_csv(ruta)


@pytest.fixture(scope="module")
def gc3_carpeta():
    ruta = _ruta("gc3_pdf")
    _necesita(ruta / "facturas.json")
    return ruta


@pytest.fixture(scope="module")
def gc3(gc3_carpeta):
    return [factura_desde_dict(d) for d in json.loads((gc3_carpeta / "facturas.json").read_text(encoding="utf-8"))]


def test_mc1_cada_factura_cierra_al_centesimo(mc1):
    assert len(mc1) == 8
    no_cierran = {f.id: reconstruir(f).diferencias() for f in mc1 if not reconstruir(f).cierra}
    assert no_cierran == {}


def test_mc1_r6_ahorro_cero_por_falta_de_facturas(mc1):
    por_cuenta = defaultdict(list)
    for f in mc1:
        por_cuenta[f.cuenta].append(f)
    for fs in por_cuenta.values():
        a, rx = analizar_potencia(fs), analizar_reactiva(fs)
        assert not a.habilitado and "faltan 8" in a.motivo
        assert a.ahorro_mediana.valor == 0.0 and rx.ahorro.valor == 0.0


def test_gc3_12_facturas_cierran_contra_el_pliego_oficial(gc3):
    assert len(gc3) == 12
    no_cierran = {f.id: reconstruir(f).diferencias() for f in gc3 if not reconstruir(f).cierra}
    assert no_cierran == {}


def test_gc3_mediana_cuesta_lo_mismo_que_el_optimo_del_toolkit(gc3, gc3_carpeta):
    """El 'PC óptimo económico' del script original (búsqueda exhaustiva) y la mediana dan el mismo costo."""
    escenarios = json.loads((gc3_carpeta / "escenarios.json").read_text(encoding="utf-8"))
    pc_toolkit = next(e["pc"] for e in escenarios["escenarios"] if e["pc_escenario"] == "PC optimo economico")
    fecha = gc3[-1].periodo_fin
    a = analizar_potencia(gc3, fecha)
    assert a.habilitado
    p = pliego_vigente(fecha)
    t = tarifa(p, "GC3")
    # En valle manda la regla Punta <= Llano <= Valle (los dos suben valle a llano), no la mediana.
    for tr in ("punta", "llano"):
        args = (t["p"][tr], t["minimo_facturable_pc"], p["excedente"])
        assert costo_tramo(a.maximos[tr], a.pc_mediana[tr], *args) == pytest.approx(
            costo_tramo(a.maximos[tr], pc_toolkit[tr], *args))
    assert a.ahorro_mediana.valor > 0
    assert a.ahorro_conservadora.valor < a.ahorro_mediana.valor
